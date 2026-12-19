"""One shared Linear service per process: the mirror, the source and the sync worker.

The overlay routes and the menu bar both reach Linear through `get_service()`. It returns
None when the feature is off (LINEAR_SYNC_ENABLED false, or no key and no dev fake), so
callers have a single "is Linear on?" check and nothing starts.
"""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from todo_app import settings
from todo_app.linear import config
from todo_app.linear.interface import LinearSource, LinearSourceError
from todo_app.linear.mapping import issue_to_card, select_issues, team_states_for_menu
from todo_app.linear.mirror import LinearMirror
from todo_app.linear.sync import LinearSyncWorker

logger = logging.getLogger(__name__)

class LinearService:
    def __init__(self, source: LinearSource, mirror: LinearMirror, *, notifications: Any = None):
        self.source = source
        self.mirror = mirror
        self.notifications = notifications
        on_inbox = notifications.process_inbox if notifications is not None else None
        self.worker = LinearSyncWorker(source, mirror, on_inbox=on_inbox)
        self._started = False

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        if not self._started:
            self._started = True
            self.worker.start()

    def stop(self) -> None:
        if self._started:
            self._started = False
            self.worker.stop()

    def sync_now(self) -> bool:
        try:
            return self.worker.sync_now()
        except Exception:  # pragma: no cover - defensive
            logger.exception("Linear sync_now failed")
            return False

    # -- reads ----------------------------------------------------------------
    def viewer_id(self) -> Optional[str]:
        return (self.mirror.viewer() or {}).get("id")

    def reserved_team_names(self) -> List[str]:
        return [team.get("name", "") for team in self.mirror.teams() if team.get("name")]

    def cards(self, mode: str, *, include_backlog: bool = False, today: Optional[date] = None) -> List[Dict[str, Any]]:
        if mode not in ("open", "due", "completed", "all"):
            return []
        today = today or date.today()
        now = datetime.now(timezone.utc)
        viewer_id = self.viewer_id()
        modes = ("open", "completed") if mode == "all" else (mode,)
        issues: List[Dict[str, Any]] = []
        for one_mode in modes:
            issues.extend(
                select_issues(self.mirror.issues(), viewer_id=viewer_id, mode=one_mode, include_backlog=include_backlog, today=today, now=now)
            )
        return [issue_to_card(issue, viewer_id) for issue in issues]

    def status_payload(self) -> Dict[str, Any]:
        status = self.worker.status()
        return {
            "success": True,
            "enabled": True,
            "state": status["state"],
            "last_synced_at": status["last_synced_at"],
            "last_error": status["last_error"],
            "can_edit": True,
            "teams": [
                {"id": team["id"], "key": team["key"], "name": team["name"], "states": team_states_for_menu(team)}
                for team in self.mirror.teams()
            ],
        }

    def mark_seen(self, ids: Iterable[str]) -> None:
        self.mirror.mark_seen(ids)


# -- process-wide instance -----------------------------------------------------
_service_lock = threading.Lock()
_service: Optional[LinearService] = None
_service_built = False


def is_enabled() -> bool:
    return settings.LINEAR_SYNC_ENABLED and bool(settings.LINEAR_API_KEY or settings.LINEAR_DEV_FAKE_SOURCE)


def build_source() -> LinearSource:
    if settings.LINEAR_DEV_FAKE_SOURCE:
        from todo_app.linear.fake_source import FakeLinearSource

        logger.warning("LINEAR_DEV_FAKE_SOURCE is on: showing synthetic Linear data (dev/test only)")
        return FakeLinearSource()
    from todo_app.linear.graphql_source import LinearGraphQLSource

    return LinearGraphQLSource(settings.LINEAR_API_KEY)


def build_service(mirror_path: Optional[Path] = None) -> LinearService:
    mirror = LinearMirror(mirror_path or settings.LINEAR_MIRROR_PATH)
    notifications = None
    try:
        from todo_app.linear.notifications import build_notification_center
    except ImportError:  # pragma: no cover - notifications land in a later change
        build_notification_center = None
    if build_notification_center is not None:
        notifications = build_notification_center(mirror)
    return LinearService(build_source(), mirror, notifications=notifications)


def get_service() -> Optional[LinearService]:
    """The shared service, or None when Linear is off. Built once per process."""
    global _service, _service_built
    with _service_lock:
        if not _service_built:
            _service_built = True
            if is_enabled():
                try:
                    _service = build_service()
                except Exception:
                    logger.exception("Linear service failed to build; Linear stays off")
                    _service = None
        return _service
