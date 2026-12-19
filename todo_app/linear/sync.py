"""LinearSyncWorker: keeps the mirror equal to Linear (D1, D8).

- First tick (no cursor yet): full fetch, which also reconciles.
- Every tick: issues updated after (cursor - overlap), archived included, plus the inbox.
- Every FULL_RECONCILE_INTERVAL_SECONDS: fetch all live ids and drop the rest.
- On error: exponential backoff (or Linear's own retry-after), status shows the error.
A failure here never propagates: the worker logs, records it and tries again later.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from todo_app.linear import config
from todo_app.linear.interface import LinearSource, LinearSourceError
from todo_app.linear.mirror import LinearMirror

logger = logging.getLogger(__name__)

InboxHandler = Callable[[List[Dict[str, Any]]], None]


def utc_iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def cursor_with_overlap(cursor: str, overlap_seconds: float = config.CURSOR_OVERLAP_SECONDS) -> str:
    parsed = datetime.fromisoformat(cursor.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return utc_iso(parsed - timedelta(seconds=overlap_seconds))


class LinearSyncWorker:
    def __init__(
        self,
        source: LinearSource,
        mirror: LinearMirror,
        *,
        on_inbox: Optional[InboxHandler] = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.source = source
        self.mirror = mirror
        self.on_inbox = on_inbox
        self._clock = clock
        self._wall_clock = wall_clock
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state = "never_synced" if mirror.last_synced_at is None else "ok"
        self._last_error: Optional[str] = None
        self._failures = 0
        self._next_run_at = 0.0
        self._last_full_at: Optional[float] = None
        self._last_sync_request_at: Optional[float] = None

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="linear-sync", daemon=True)
        self._thread.start()
        logger.info("Linear sync worker started")

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        self._thread = None

    def sync_now(self) -> bool:
        """Ask for an incremental sync soon. Calls within the debounce window collapse."""
        now = self._clock()
        with self._lock:
            if self._last_sync_request_at is not None and now - self._last_sync_request_at < config.SYNC_NOW_DEBOUNCE_SECONDS:
                return False
            self._last_sync_request_at = now
            if self._failures == 0:
                self._next_run_at = now
        self._wake.set()
        return True

    def _run(self) -> None:
        while not self._stop.is_set():
            wait = max(0.0, self._next_run_at - self._clock())
            if wait > 0:
                self._wake.wait(timeout=wait)
                self._wake.clear()
                if self._stop.is_set():
                    return
                if self._clock() < self._next_run_at:
                    continue
            self.run_once()

    # -- one sync -------------------------------------------------------------
    def run_once(self, *, full: Optional[bool] = None) -> bool:
        """One sync pass. Returns True on success. Never raises."""
        started = self._clock()
        needs_full = self.mirror.cursor is None if full is None else full
        reconcile_due = self._last_full_at is None or started - self._last_full_at >= config.FULL_RECONCILE_INTERVAL_SECONDS
        with self._lock:
            self._state = "syncing"
        try:
            if needs_full or not self.mirror.viewer() or reconcile_due:
                self.mirror.set_viewer(self.source.viewer())
                self.mirror.set_teams(self.source.fetch_teams())
            if needs_full:
                self.mirror.replace_all(self.source.fetch_changed_issues(None))
            else:
                self.mirror.apply_changed_issues(self.source.fetch_changed_issues(cursor_with_overlap(self.mirror.cursor)))
                if reconcile_due:
                    removed = self.mirror.reconcile(self.source.fetch_all_issue_ids())
                    if removed:
                        logger.info("Linear reconcile removed %d issue(s)", len(removed))
            if needs_full or reconcile_due:
                self._last_full_at = started
            inbox = self.source.fetch_inbox(config.INBOX_FETCH_LIMIT)
            if self.on_inbox is not None:
                self.on_inbox(inbox)
            self.mirror.mark_synced(utc_iso(self._wall_clock()), full=needs_full or reconcile_due)
        except Exception as exc:  # the worker must never take the app down
            self._record_failure(exc)
            return False
        with self._lock:
            self._state = "ok"
            self._last_error = None
            self._failures = 0
            self._next_run_at = self._clock() + config.POLL_INTERVAL_SECONDS
        return True

    def _record_failure(self, exc: Exception) -> None:
        message = str(exc) if isinstance(exc, LinearSourceError) else f"Linear sync failed ({type(exc).__name__})"
        retry_after = getattr(exc, "retry_after", None)
        with self._lock:
            self._failures += 1
            backoff = min(config.BACKOFF_MAX_SECONDS, config.BACKOFF_INITIAL_SECONDS * 2 ** (self._failures - 1))
            delay = max(backoff, retry_after or 0)
            self._state = "error"
            self._last_error = message
            self._next_run_at = self._clock() + delay
        if isinstance(exc, LinearSourceError):
            logger.warning("Linear sync failed: %s (retry in %.0f s)", message, delay)
        else:
            logger.exception("Linear sync crashed; retry in %.0f s", delay)

    # -- status ---------------------------------------------------------------
    @property
    def next_run_in(self) -> float:
        with self._lock:
            return max(0.0, self._next_run_at - self._clock())

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "last_synced_at": self.mirror.last_synced_at,
                "last_error": self._last_error,
                "consecutive_failures": self._failures,
            }
