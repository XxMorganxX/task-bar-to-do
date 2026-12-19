"""The provider boundary for Linear (D1). Callers never see GraphQL.

Data crosses this boundary as plain dicts in Linear's own domain shape (the fields named in
`config.ISSUE_FIELDS`), so a webhook-fed, MCP-backed or fake source can produce them too.

Issue dict: id, identifier, title, description, url, dueDate ("YYYY-MM-DD" or None),
priority (0-4), priorityLabel, createdAt, updatedAt, archivedAt, trashed, completedAt,
canceledAt, state {id, name, type}, team {id, key, name}, project {name} | None,
parent {identifier} | None, assignee {id, name} | None.

Team dict: id, key, name, states [{id, name, type, position}].

Notification dict: id, type, createdAt, readAt, archivedAt, actor {name} | None,
issue {id, identifier, title, url} | None.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Set


class LinearSourceError(Exception):
    """A Linear call failed. The message is safe to show and log (never holds the key).

    `retry_after` (seconds) is set when Linear asked us to wait, e.g. a rate limit.
    """

    def __init__(self, message: str, *, retry_after: Optional[float] = None, status: Optional[int] = None):
        super().__init__(message)
        self.retry_after = retry_after
        self.status = status


class LinearSource(ABC):
    """Read the issues, teams and inbox a key can see; apply the one allowed mutation."""

    @abstractmethod
    def viewer(self) -> Dict[str, Any]:
        """The key's user: {"id", "name"}."""

    @abstractmethod
    def fetch_teams(self) -> List[Dict[str, Any]]:
        """Every visible team with its workflow states."""

    @abstractmethod
    def fetch_changed_issues(self, since: Optional[str]) -> List[Dict[str, Any]]:
        """Issues updated after `since` (ISO time), archived and trashed ones included.

        `since=None` means a full fetch: every non-archived issue.
        """

    @abstractmethod
    def fetch_all_issue_ids(self) -> Set[str]:
        """Ids of every non-archived issue in scope (for the reconcile sweep)."""

    @abstractmethod
    def fetch_inbox(self, limit: int) -> List[Dict[str, Any]]:
        """The most recent inbox notifications, newest first."""

    @abstractmethod
    def update_issue(self, issue_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
        """Apply `issueUpdate` and return Linear's updated issue.

        `fields` uses Linear's input names and only these: stateId, dueDate, priority,
        title, assigneeId. Raises LinearSourceError when Linear refuses.
        """
