"""An in-memory LinearSource with synthetic data, for tests and the dev-only fake mode.

Every name, title and id here is invented. Due dates are relative to `today`, so every
time section (overdue, today, 3/7/30 days, later, no date) always has a card.
"""

from __future__ import annotations

import copy
import threading
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from todo_app.linear import config
from todo_app.linear.interface import LinearSource, LinearSourceError

VIEWER = {"id": "user-me", "name": "Sam Example"}
OTHER_USER = {"id": "user-alex", "name": "Alex Example"}

STATE_TEMPLATES = (
    ("Triage", "triage"),
    ("Backlog", "backlog"),
    ("Todo", "unstarted"),
    ("In Progress", "started"),
    ("Done", "completed"),
    ("Canceled", "canceled"),
    ("Duplicate", "duplicate"),
)


def _team(key: str, name: str) -> Dict[str, Any]:
    slug = key.lower()
    return {
        "id": f"team-{slug}",
        "key": key,
        "name": name,
        "states": [
            {"id": f"state-{slug}-{state_type}", "name": state_name, "type": state_type, "position": position}
            for position, (state_name, state_type) in enumerate(STATE_TEMPLATES)
        ],
    }


TEAMS = [_team("PER", "Personal"), _team("WRK", "Work")]

# (number, team, title, state type, due offset in days or None, extras)
ISSUE_PLAN = (
    (1, "PER", "Renew the passport before the spring trip", "unstarted", -3, {"priority": 2}),
    (2, "PER", "Book the dentist appointment", "unstarted", 0, {}),
    (3, "WRK", "Draft the quarterly planning doc", "started", 0, {"priority": 1, "project": "Planning"}),
    (4, "WRK", "Review the onboarding checklist", "triage", 2, {"assignee": None}),
    (5, "PER", "Sort the photo archive into albums", "started", 5, {}),
    (6, "WRK", "Write release notes for the sync feature", "unstarted", 12, {"parent": 3, "project": "Planning"}),
    (7, "WRK", "Plan the team offsite agenda", "unstarted", 45, {"priority": 3}),
    (8, "PER", "Try the new bread recipe", "unstarted", None, {"priority": 4}),
    (9, "WRK", "Update the shared roadmap slides", "started", None, {"assignee": OTHER_USER}),
    (10, "PER", "Someday: learn to juggle", "backlog", None, {}),
    (11, "WRK", "Explore a dark mode for the dashboard", "backlog", 20, {}),
    (12, "PER", "Return the library books", "completed", None, {"closed_days_ago": 1}),
    (13, "WRK", "Cancel the unused design tool seat", "canceled", None, {"closed_days_ago": 3}),
    (14, "WRK", "Migrate the old wiki pages", "completed", None, {"closed_days_ago": 40}),
)

DESCRIPTIONS = {
    1: "Check the **expiry date** first.\n\n- [ ] Photos\n- [ ] Form\n\nSee <issue id=\"issue-per-2\" identifier=\"PER-2\" label=\"PER-2\" /> too.",
    3: "## Goals\nOutline the plan for next quarter. Link: [the template](https://example.com/template).\n\n" + ("Long context sentence. " * 40),
    6: "Summarise what changed for `users` in plain words.",
}


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class FakeLinearSource(LinearSource):
    def __init__(self, today: Optional[date] = None, now: Optional[datetime] = None):
        self.today = today or date.today()
        self.now = now or datetime.now(timezone.utc)
        self._lock = threading.Lock()
        self.teams = copy.deepcopy(TEAMS)
        self.issues: Dict[str, Dict[str, Any]] = {}
        self.inbox: List[Dict[str, Any]] = []
        self.calls: List[str] = []
        self.fail_with: Optional[LinearSourceError] = None
        self.fail_updates_with: Optional[LinearSourceError] = None
        self._tick = 0
        for plan in ISSUE_PLAN:
            self._add_planned_issue(*plan)
        self._seed_inbox()

    # -- fixtures -------------------------------------------------------------
    def _state(self, team_key: str, state_type: str) -> Dict[str, Any]:
        team = next(team for team in self.teams if team["key"] == team_key)
        state = next(state for state in team["states"] if state["type"] == state_type)
        return {"id": state["id"], "name": state["name"], "type": state["type"]}

    def _add_planned_issue(self, number, team_key, title, state_type, due_offset, extras) -> None:
        team = next(team for team in self.teams if team["key"] == team_key)
        issue_id = f"issue-{team_key.lower()}-{number}"
        identifier = f"{team_key}-{number}"
        updated = self.now - timedelta(hours=number)
        closed_days = extras.get("closed_days_ago")
        closed_at = _iso(self.now - timedelta(days=closed_days)) if closed_days is not None else None
        parent_number = extras.get("parent")
        parent_team = next((plan[1] for plan in ISSUE_PLAN if plan[0] == parent_number), None)
        priority = extras.get("priority", 0)
        self.issues[issue_id] = {
            "id": issue_id,
            "identifier": identifier,
            "title": title,
            "description": DESCRIPTIONS.get(number),
            "url": f"https://linear.app/example/issue/{identifier}",
            "dueDate": (self.today + timedelta(days=due_offset)).isoformat() if due_offset is not None else None,
            "priority": priority,
            "priorityLabel": config.PRIORITY_LABELS[priority],
            "createdAt": _iso(self.now - timedelta(days=30)),
            "updatedAt": _iso(self.now - timedelta(days=closed_days) if closed_days is not None else updated),
            "archivedAt": None,
            "trashed": False,
            "completedAt": closed_at if state_type == "completed" else None,
            "canceledAt": closed_at if state_type == "canceled" else None,
            "state": self._state(team_key, state_type),
            "team": {"id": team["id"], "key": team["key"], "name": team["name"]},
            "project": {"name": extras["project"]} if extras.get("project") else None,
            "parent": {"identifier": f"{parent_team}-{parent_number}"} if parent_number else None,
            "assignee": extras.get("assignee", VIEWER),
        }

    def _seed_inbox(self) -> None:
        entries = (
            ("notif-1", "issueAssignedToYou", "issue-per-2", None, 2),
            ("notif-2", "issueNewComment", "issue-wrk-3", None, 5),
            ("notif-3", "issueMention", "issue-wrk-6", None, 26),
            ("notif-4", "issueDue", "issue-per-1", _iso(self.now - timedelta(hours=20)), 30),
        )
        for notification_id, kind, issue_id, read_at, hours_ago in entries:
            self.inbox.append(self._notification(notification_id, kind, issue_id, read_at, self.now - timedelta(hours=hours_ago)))

    def _notification(self, notification_id, kind, issue_id, read_at, created) -> Dict[str, Any]:
        issue = self.issues[issue_id]
        return {
            "id": notification_id,
            "type": kind,
            "createdAt": _iso(created),
            "readAt": read_at,
            "archivedAt": None,
            "actor": {"name": OTHER_USER["name"]},
            "issue": {"id": issue["id"], "identifier": issue["identifier"], "title": issue["title"], "url": issue["url"]},
        }

    # -- test helpers ---------------------------------------------------------
    def next_updated_at(self) -> str:
        """A strictly increasing updatedAt, like Linear's."""
        self._tick += 1
        return _iso(datetime.now(timezone.utc) + timedelta(milliseconds=self._tick))

    def touch(self, issue_id: str, **changes: Any) -> Dict[str, Any]:
        with self._lock:
            issue = self.issues[issue_id]
            issue.update(changes)
            issue["updatedAt"] = self.next_updated_at()
            return copy.deepcopy(issue)

    def add_notification(self, notification_id: str, kind: str, issue_id: str) -> None:
        with self._lock:
            self.inbox.insert(0, self._notification(notification_id, kind, issue_id, None, datetime.now(timezone.utc)))

    def _check(self, call: str) -> None:
        self.calls.append(call)
        if self.fail_with is not None:
            raise self.fail_with

    # -- LinearSource ---------------------------------------------------------
    def viewer(self) -> Dict[str, Any]:
        self._check("viewer")
        return dict(VIEWER)

    def fetch_teams(self) -> List[Dict[str, Any]]:
        self._check("fetch_teams")
        return copy.deepcopy(self.teams)

    def fetch_changed_issues(self, since: Optional[str]) -> List[Dict[str, Any]]:
        self._check(f"fetch_changed_issues:{'full' if since is None else 'since'}")
        with self._lock:
            issues = list(self.issues.values())
            if since is None:
                return [copy.deepcopy(issue) for issue in issues if not issue["archivedAt"] and not issue["trashed"]]
            cutoff = datetime.fromisoformat(since.replace("Z", "+00:00"))
            return [
                copy.deepcopy(issue)
                for issue in issues
                if datetime.fromisoformat(issue["updatedAt"].replace("Z", "+00:00")) > cutoff
            ]

    def fetch_all_issue_ids(self) -> Set[str]:
        self._check("fetch_all_issue_ids")
        with self._lock:
            return {issue_id for issue_id, issue in self.issues.items() if not issue["archivedAt"] and not issue["trashed"]}

    def fetch_inbox(self, limit: int) -> List[Dict[str, Any]]:
        self._check("fetch_inbox")
        with self._lock:
            return copy.deepcopy(self.inbox[:limit])

    def update_issue(self, issue_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
        self._check("update_issue")
        if self.fail_updates_with is not None:
            raise self.fail_updates_with
        with self._lock:
            issue = self.issues.get(issue_id)
            if issue is None:
                raise LinearSourceError("Entity not found: Issue")
            if "stateId" in fields:
                team = next(team for team in self.teams if team["id"] == issue["team"]["id"])
                state = next((state for state in team["states"] if state["id"] == fields["stateId"]), None)
                if state is None:
                    raise LinearSourceError("Invalid state for this team")
                issue["state"] = {"id": state["id"], "name": state["name"], "type": state["type"]}
                now = _iso(datetime.now(timezone.utc))
                issue["completedAt"] = now if state["type"] == "completed" else None
                issue["canceledAt"] = now if state["type"] == "canceled" else None
            if "dueDate" in fields:
                issue["dueDate"] = fields["dueDate"]
            if "priority" in fields:
                issue["priority"] = fields["priority"]
                issue["priorityLabel"] = config.PRIORITY_LABELS[fields["priority"]]
            if "title" in fields:
                issue["title"] = fields["title"]
            if "assigneeId" in fields:
                issue["assignee"] = dict(VIEWER) if fields["assigneeId"] == VIEWER["id"] else None
            issue["updatedAt"] = self.next_updated_at()
            return copy.deepcopy(issue)
