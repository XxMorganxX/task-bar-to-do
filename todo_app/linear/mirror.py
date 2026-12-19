"""The local 1:1 copy of Linear (D2, D8): issues by id, teams, viewer, cursor, inbox, seen-state.

One JSON file (state/linear/mirror.json), written atomically (temp file + fsync + rename)
after every change, so a crash mid-write leaves the previous file intact. Thread-safe: the
sync worker writes while overlay request threads read.

Two rules keep the mirror from going backwards:
- An incoming issue older than the stored copy (by updatedAt) is ignored, so a slow poll
  that started before a quick edit can't revert it.
- A quick edit leaves a pending-edit record (D5) that overlays the issue until Linear
  returns a version at least as new as the edit.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from todo_app.linear.mapping import is_removed

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _is_older(candidate: Optional[str], reference: Optional[str]) -> bool:
    left, right = _parse_time(candidate), _parse_time(reference)
    return left is not None and right is not None and left < right


def _empty_state() -> Dict[str, Any]:
    return {
        "version": SCHEMA_VERSION,
        "viewer": None,
        "teams": [],
        "issues": {},
        "cursor": None,
        "last_synced_at": None,
        "last_full_sync_at": None,
        "pending_edits": {},
        "inbox": {},
        "inbox_initialized": False,
        "seen_ids": [],
        "notified_ids": [],
        "held_banner_ids": [],
    }


def write_json_atomically(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False)
    try:
        with handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name, path)
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


class LinearMirror:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._state = self._load()

    # -- persistence ----------------------------------------------------------
    def _load(self) -> Dict[str, Any]:
        state = _empty_state()
        if not self.path.exists():
            return state
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("Linear mirror unreadable (%s); starting empty and resyncing", type(exc).__name__)
            return state
        if isinstance(loaded, dict) and loaded.get("version") == SCHEMA_VERSION:
            state.update(loaded)
        return state

    def _save(self) -> None:
        write_json_atomically(self.path, self._state)

    # -- issues ---------------------------------------------------------------
    def apply_changed_issues(self, issues: Iterable[Dict[str, Any]]) -> int:
        """Upsert by Linear id; archived or trashed issues are removed. Returns changes made."""
        with self._lock:
            changes = 0
            stored = self._state["issues"]
            for issue in issues:
                issue_id = issue.get("id")
                if not issue_id:
                    continue
                self._advance_cursor(issue.get("updatedAt"))
                current = stored.get(issue_id)
                if current is not None and _is_older(issue.get("updatedAt"), current.get("updatedAt")):
                    continue  # stale copy from a poll that started before a newer write
                self._clear_pending_if_caught_up(issue_id, issue.get("updatedAt"))
                if is_removed(issue):
                    if stored.pop(issue_id, None) is not None:
                        changes += 1
                    self._state["pending_edits"].pop(issue_id, None)
                    continue
                if current != issue:
                    stored[issue_id] = copy.deepcopy(issue)
                    changes += 1
            self._save()
            return changes

    def reconcile(self, live_ids: Set[str]) -> List[str]:
        """Drop every mirrored issue Linear no longer returns. Returns the removed ids."""
        with self._lock:
            removed = [issue_id for issue_id in self._state["issues"] if issue_id not in live_ids]
            for issue_id in removed:
                del self._state["issues"][issue_id]
                self._state["pending_edits"].pop(issue_id, None)
            self._save()
            return removed

    def replace_all(self, issues: List[Dict[str, Any]]) -> None:
        """A full fetch: upsert everything returned and drop what wasn't."""
        with self._lock:
            self.apply_changed_issues(issues)
            self.reconcile({issue["id"] for issue in issues if issue.get("id") and not is_removed(issue)})

    def apply_edit_result(self, issue: Dict[str, Any], edited_keys: Iterable[str]) -> None:
        """Store Linear's answer to a quick edit and keep it as a pending overlay."""
        with self._lock:
            self._state["issues"][issue["id"]] = copy.deepcopy(issue)
            self._state["pending_edits"][issue["id"]] = {
                "fields": {key: copy.deepcopy(issue.get(key)) for key in edited_keys},
                "updated_at": issue.get("updatedAt"),
            }
            self._save()

    def _clear_pending_if_caught_up(self, issue_id: str, updated_at: Optional[str]) -> None:
        pending = self._state["pending_edits"].get(issue_id)
        if pending and not _is_older(updated_at, pending.get("updated_at")):
            del self._state["pending_edits"][issue_id]

    def _with_pending(self, issue: Dict[str, Any]) -> Dict[str, Any]:
        result = copy.deepcopy(issue)
        pending = self._state["pending_edits"].get(issue["id"])
        if pending:
            result.update(copy.deepcopy(pending["fields"]))
        return result

    def issue(self, issue_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            stored = self._state["issues"].get(issue_id)
            return self._with_pending(stored) if stored else None

    def issues(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [self._with_pending(issue) for issue in self._state["issues"].values()]

    def issue_ids(self) -> Set[str]:
        with self._lock:
            return set(self._state["issues"])

    def has_pending_edit(self, issue_id: str) -> bool:
        with self._lock:
            return issue_id in self._state["pending_edits"]

    # -- cursor and sync times ------------------------------------------------
    def _advance_cursor(self, updated_at: Optional[str]) -> None:
        if updated_at and (self._state["cursor"] is None or _is_older(self._state["cursor"], updated_at)):
            self._state["cursor"] = updated_at

    @property
    def cursor(self) -> Optional[str]:
        with self._lock:
            return self._state["cursor"]

    def mark_synced(self, at: str, *, full: bool) -> None:
        with self._lock:
            self._state["last_synced_at"] = at
            if full:
                self._state["last_full_sync_at"] = at
            self._save()

    @property
    def last_synced_at(self) -> Optional[str]:
        with self._lock:
            return self._state["last_synced_at"]

    # -- teams and viewer -----------------------------------------------------
    def set_teams(self, teams: List[Dict[str, Any]]) -> None:
        with self._lock:
            self._state["teams"] = copy.deepcopy(teams)
            self._save()

    def teams(self) -> List[Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._state["teams"])

    def team(self, team_id: Optional[str]) -> Optional[Dict[str, Any]]:
        return next((team for team in self.teams() if team.get("id") == team_id), None)

    def set_viewer(self, viewer: Dict[str, Any]) -> None:
        with self._lock:
            self._state["viewer"] = {"id": viewer.get("id"), "name": viewer.get("name")}
            self._save()

    def viewer(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._state["viewer"])

    # -- inbox and local seen-state (D4) --------------------------------------
    def merge_inbox(self, notifications: List[Dict[str, Any]]) -> List[str]:
        """Store the latest inbox. Returns ids not seen in any earlier fetch.

        Archived notifications are dropped. Entries that age out of the fetch window
        stay until the inbox has moved on by twice the window.
        """
        with self._lock:
            inbox = self._state["inbox"]
            new_ids = []
            for notification in notifications:
                notification_id = notification.get("id")
                if not notification_id:
                    continue
                if notification.get("archivedAt"):
                    inbox.pop(notification_id, None)
                    continue
                if notification_id not in inbox:
                    new_ids.append(notification_id)
                inbox[notification_id] = copy.deepcopy(notification)
            keep = sorted(inbox.values(), key=lambda item: item.get("createdAt") or "", reverse=True)
            limit = max(2 * len(notifications), 100)
            self._state["inbox"] = {item["id"]: item for item in keep[:limit]}
            self._save()
            return new_ids

    def inbox(self) -> List[Dict[str, Any]]:
        with self._lock:
            return sorted(
                copy.deepcopy(list(self._state["inbox"].values())),
                key=lambda item: item.get("createdAt") or "",
                reverse=True,
            )

    @property
    def inbox_initialized(self) -> bool:
        with self._lock:
            return bool(self._state["inbox_initialized"])

    def mark_inbox_initialized(self) -> None:
        with self._lock:
            self._state["inbox_initialized"] = True
            self._save()

    def _add_ids(self, key: str, ids: Iterable[str]) -> None:
        current = self._state[key]
        known = set(current)
        current.extend(item for item in ids if item not in known and not known.add(item))
        # Bounded: ids older than the stored inbox can't come back from the fetch window.
        if len(current) > 1000:
            del current[: len(current) - 1000]

    def mark_seen(self, ids: Iterable[str]) -> None:
        with self._lock:
            self._add_ids("seen_ids", [str(item) for item in ids])
            self._save()

    def seen_ids(self) -> Set[str]:
        with self._lock:
            return set(self._state["seen_ids"])

    def mark_notified(self, ids: Iterable[str]) -> None:
        with self._lock:
            self._add_ids("notified_ids", ids)
            self._save()

    def notified_ids(self) -> Set[str]:
        with self._lock:
            return set(self._state["notified_ids"])

    def hold_banners(self, ids: Iterable[str]) -> None:
        with self._lock:
            self._add_ids("held_banner_ids", ids)
            self._save()

    def take_held_banners(self) -> List[str]:
        with self._lock:
            held = list(self._state["held_banner_ids"])
            self._state["held_banner_ids"] = []
            self._save()
            return held
