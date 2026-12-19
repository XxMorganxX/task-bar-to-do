"""One shared Linear service per process: the mirror, the source and the sync worker.

The overlay routes and the menu bar both reach Linear through `get_service()`. It returns
None when the feature is off (LINEAR_SYNC_ENABLED false, or no key and no dev fake), so
callers have a single "is Linear on?" check and nothing starts.
"""

from __future__ import annotations

import logging
import re
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from todo_app import settings
from todo_app.linear import config
from todo_app.linear.interface import LinearSource, LinearSourceError
from todo_app.linear.mapping import issue_to_card, select_issues, team_states_for_menu
from todo_app.linear.mirror import LinearMirror
from todo_app.linear.notifications import build_notification_center
from todo_app.linear.sync import LinearSyncWorker

logger = logging.getLogger(__name__)
audit_logger = logging.getLogger(config.AUDIT_LOGGER_NAME)

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class LinearEditError(Exception):
    """A quick edit was refused. `status` is the HTTP status the route should answer with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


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

    # -- the one write path (D5) ----------------------------------------------
    def update_issue(self, issue_id: str, changes: Any) -> Dict[str, Any]:
        """Validate a quick edit, send it to Linear, apply Linear's answer. Returns the card."""
        if not isinstance(changes, dict) or not changes or set(changes) - set(config.EDITABLE_FIELDS):
            raise LinearEditError(400, config.ERROR_FIELDS)
        current = self.mirror.issue(issue_id)
        if current is None:
            raise LinearEditError(404, config.ERROR_NOT_FOUND)

        linear_input = self._linear_input(current, changes)
        try:
            updated = self.source.update_issue(issue_id, linear_input)
        except LinearSourceError as exc:
            logger.warning("Linear edit of %s failed: %s", current.get("identifier"), exc)
            raise LinearEditError(502, config.ERROR_LINEAR_REJECTED.format(reason=exc)) from None
        except Exception as exc:
            logger.exception("Linear edit of %s crashed", current.get("identifier"))
            raise LinearEditError(502, config.ERROR_LINEAR_REJECTED.format(reason=type(exc).__name__)) from None

        edited_keys = {
            "stateId": ["state", "completedAt", "canceledAt"],
            "dueDate": ["dueDate"],
            "priority": ["priority", "priorityLabel"],
            "title": ["title"],
            "assigneeId": ["assignee"],
        }
        self.mirror.apply_edit_result(updated, [key for field in linear_input for key in edited_keys[field]])
        self._audit(current, updated, changes)
        self.sync_now()
        return issue_to_card(self.mirror.issue(issue_id) or updated, self.viewer_id())

    def _linear_input(self, current: Dict[str, Any], changes: Dict[str, Any]) -> Dict[str, Any]:
        linear_input: Dict[str, Any] = {}
        if "state" in changes:
            team = self.mirror.team((current.get("team") or {}).get("id"))
            valid_ids = {state["id"] for state in team_states_for_menu(team)} if team else set()
            if not isinstance(changes["state"], str) or changes["state"] not in valid_ids:
                raise LinearEditError(400, config.ERROR_STATE_TEAM)
            linear_input["stateId"] = changes["state"]
        if "due_date" in changes:
            value = changes["due_date"]
            if value is not None:
                if not isinstance(value, str) or not _DATE.fullmatch(value):
                    raise LinearEditError(400, config.ERROR_DUE_DATE)
                try:
                    date.fromisoformat(value)
                except ValueError:
                    raise LinearEditError(400, config.ERROR_DUE_DATE) from None
            linear_input["dueDate"] = value
        if "priority" in changes:
            value = changes["priority"]
            if isinstance(value, bool) or not isinstance(value, int) or value not in config.PRIORITY_LABELS:
                raise LinearEditError(400, config.ERROR_PRIORITY)
            linear_input["priority"] = value
        if "title" in changes:
            title = " ".join(str(changes["title"] or "").split()) if isinstance(changes["title"], str) else ""
            if not title or len(title) > config.TITLE_MAX_CHARS:
                raise LinearEditError(400, config.ERROR_TITLE)
            linear_input["title"] = title
        if "assignee" in changes:
            if changes["assignee"] not in ("me", None):
                raise LinearEditError(400, config.ERROR_ASSIGNEE)
            if changes["assignee"] == "me":
                viewer_id = self.viewer_id()
                if not viewer_id:
                    raise LinearEditError(409, config.ERROR_NO_VIEWER)
                linear_input["assigneeId"] = viewer_id
            else:
                linear_input["assigneeId"] = None
        return linear_input

    @staticmethod
    def _audit(before: Dict[str, Any], after: Dict[str, Any], changes: Dict[str, Any]) -> None:
        readers = {
            "state": lambda issue: (issue.get("state") or {}).get("name"),
            "due_date": lambda issue: issue.get("dueDate"),
            "priority": lambda issue: issue.get("priority"),
            "title": lambda issue: issue.get("title"),
            "assignee": lambda issue: (issue.get("assignee") or {}).get("name"),
        }
        for field in changes:
            audit_logger.info(
                "Linear edit %s %s: %r -> %r", before.get("identifier"), field, readers[field](before), readers[field](after)
            )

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
    return LinearService(build_source(), mirror, notifications=build_notification_center(mirror))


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
