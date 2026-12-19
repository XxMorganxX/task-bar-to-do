"""Linear inbox -> in-app inbox, menu bar badge and macOS banners (D4, R1).

Linear decides what is worth notifying; this copies its inbox. Each inbox item is
announced at most once, ever: announced ids live in the mirror file, so a restart never
repeats a banner. "Seen" is local state only and never marks anything read in Linear.

The very first inbox fetch only records what is already there: no banner storm for an
inbox that predates the app.
"""

from __future__ import annotations

import logging
import subprocess
from abc import ABC, abstractmethod
from datetime import datetime, time
from typing import Any, Callable, Dict, List, Optional, Sequence

from todo_app.linear import config
from todo_app.linear.mapping import notification_to_item
from todo_app.linear.mirror import LinearMirror

logger = logging.getLogger(__name__)


class NotificationSink(ABC):
    """Somewhere a new Linear notification is announced."""

    @abstractmethod
    def deliver(self, title: str, subtitle: str, body: str) -> None:
        ...


class InAppSink(NotificationSink):
    """Always on: tells in-process listeners (e.g. the menu bar badge) something arrived."""

    def __init__(self):
        self.listeners: List[Callable[[], None]] = []

    def deliver(self, title: str, subtitle: str, body: str) -> None:
        for listener in list(self.listeners):
            try:
                listener()
            except Exception:
                logger.exception("In-app notification listener failed")


class OsascriptBannerSink(NotificationSink):
    """macOS banner via osascript (works without an app bundle; see R1).

    Text goes in as argv, never spliced into the AppleScript source, so issue titles
    written by other people can't inject script.
    """

    SCRIPT = (
        "on run argv\n"
        "display notification (item 3 of argv) with title (item 1 of argv) subtitle (item 2 of argv)\n"
        "end run"
    )

    def __init__(self, runner: Callable[..., Any] = subprocess.run):
        self._runner = runner

    def deliver(self, title: str, subtitle: str, body: str) -> None:
        try:
            self._runner(
                ["osascript", "-e", self.SCRIPT, title, subtitle or "", body or ""],
                check=False,
                timeout=5,
                capture_output=True,
            )
        except Exception as exc:
            logger.warning("macOS banner failed: %s", type(exc).__name__)


def _parse_clock(value: str) -> time:
    hours, minutes = value.strip().split(":", 1)
    return time(int(hours), int(minutes))


def in_quiet_hours(moment: datetime, start: str = config.QUIET_HOURS_START, end: str = config.QUIET_HOURS_END) -> bool:
    start_time, end_time, now = _parse_clock(start), _parse_clock(end), moment.time()
    if start_time <= end_time:
        return start_time <= now < end_time
    return now >= start_time or now < end_time


class NotificationCenter:
    def __init__(
        self,
        mirror: LinearMirror,
        sinks: Sequence[NotificationSink],
        *,
        local_now: Callable[[], datetime] = datetime.now,
    ):
        self.mirror = mirror
        self.sinks = list(sinks)
        self._local_now = local_now

    # -- called by the sync worker after each inbox fetch ---------------------
    def process_inbox(self, notifications: List[Dict[str, Any]]) -> None:
        self.mirror.merge_inbox(notifications)
        current = [item for item in notifications if item.get("id") and not item.get("archivedAt")]
        if not self.mirror.inbox_initialized:
            self.mirror.mark_notified(item["id"] for item in current)
            self.mirror.mark_inbox_initialized()
            return

        already = self.mirror.notified_ids()
        fresh = [item for item in current if item["id"] not in already]
        # Record before delivering: a banner that fails is not retried forever.
        self.mirror.mark_notified(item["id"] for item in fresh)
        if fresh:
            self._deliver_in_app(fresh)

        bannerable = [item for item in fresh if self._should_banner(item)]
        if in_quiet_hours(self._local_now()):
            self.mirror.hold_banners(item["id"] for item in bannerable)
            return
        held_ids = self.mirror.take_held_banners()
        self._flush_held(held_ids)
        for item in bannerable:
            self._banner(item)

    def _should_banner(self, notification: Dict[str, Any]) -> bool:
        if notification.get("readAt"):
            return False
        kind = notification.get("type") or ""
        if kind not in config.BANNER_NOTIFICATION_TYPES:
            return False
        if kind in config.BANNER_ONLY_WHEN_ASSIGNED_TO_ME_TYPES:
            issue = self.mirror.issue(((notification.get("issue") or {}).get("id")) or "")
            viewer_id = (self.mirror.viewer() or {}).get("id")
            return bool(issue and viewer_id and (issue.get("assignee") or {}).get("id") == viewer_id)
        return True

    def _flush_held(self, held_ids: List[str]) -> None:
        if not held_ids:
            return
        inbox = {item["id"]: item for item in self.mirror.inbox()}
        held = [inbox[item_id] for item_id in held_ids if item_id in inbox and not inbox[item_id].get("readAt")]
        if len(held) > config.HELD_BANNER_SUMMARY_THRESHOLD:
            self._send(config.BANNER_TITLE, "", config.HELD_BANNER_SUMMARY.format(count=len(held)), banner_only=True)
            return
        for item in held:
            self._banner(item)

    def _banner(self, notification: Dict[str, Any]) -> None:
        item = notification_to_item(notification, seen=False)
        identifier = item["identifier"] or ""
        self._send(config.BANNER_TITLE, " ".join(part for part in (identifier, item["subtitle"] or "") if part), item["title"], banner_only=True)

    def _deliver_in_app(self, fresh: List[Dict[str, Any]]) -> None:
        for sink in self.sinks:
            if isinstance(sink, InAppSink):
                sink.deliver(config.BANNER_TITLE, "", f"{len(fresh)} new")

    def _send(self, title: str, subtitle: str, body: str, *, banner_only: bool) -> None:
        for sink in self.sinks:
            if banner_only and isinstance(sink, InAppSink):
                continue
            try:
                sink.deliver(title, subtitle, body)
            except Exception:
                logger.exception("Notification sink failed")

    # -- read side (panel and badge) ------------------------------------------
    def _is_seen(self, notification: Dict[str, Any], seen_ids: set) -> bool:
        return notification["id"] in seen_ids or bool(notification.get("readAt"))

    def unseen_count(self) -> int:
        seen_ids = self.mirror.seen_ids()
        return sum(1 for item in self.mirror.inbox() if not self._is_seen(item, seen_ids))

    def inbox_payload(self) -> Dict[str, Any]:
        seen_ids = self.mirror.seen_ids()
        items = [notification_to_item(item, seen=self._is_seen(item, seen_ids)) for item in self.mirror.inbox()]
        return {"unseen_count": sum(1 for item in items if not item["seen"]), "notifications": items}


def badge_title(unseen: int) -> str:
    return config.BADGE_TITLE_TEMPLATE.format(count=unseen) if unseen > 0 else config.BADGE_TITLE_PLAIN


def build_notification_center(mirror: LinearMirror) -> NotificationCenter:
    return NotificationCenter(mirror, [InAppSink(), OsascriptBannerSink()])
