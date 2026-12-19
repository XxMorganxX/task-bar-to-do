"""LinearSource over Linear's GraphQL API with a personal API key (D1).

Stdlib only (urllib). The transport is injectable so tests never touch the network.
The key is sent as `Authorization: <key>` (personal keys take no "Bearer" prefix) and is
scrubbed from every error message.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Mapping, Optional, Set, Tuple

from todo_app.linear import config
from todo_app.linear.interface import LinearSource, LinearSourceError

logger = logging.getLogger(__name__)

# (url, body, headers, timeout) -> (status, response headers, response body)
Transport = Callable[[str, bytes, Dict[str, str], float], Tuple[int, Mapping[str, str], bytes]]

UPDATE_INPUT_FIELDS = ("stateId", "dueDate", "priority", "title", "assigneeId")


def urllib_transport(url: str, body: bytes, headers: Dict[str, str], timeout: float):
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read() or b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise LinearSourceError(f"Could not reach Linear: {reason}") from None


class LinearGraphQLSource(LinearSource):
    def __init__(
        self,
        api_key: str,
        *,
        transport: Optional[Transport] = None,
        clock: Callable[[], float] = time.time,
        api_url: str = config.API_URL,
    ):
        if not api_key:
            raise ValueError("A Linear API key is required.")
        self._api_key = api_key
        self._transport = transport or urllib_transport
        self._clock = clock
        self._api_url = api_url
        self._not_before = 0.0
        self.last_rate_limit: Dict[str, Optional[int]] = {}

    # -- LinearSource ---------------------------------------------------------
    def viewer(self) -> Dict[str, Any]:
        data = self._request(config.VIEWER_QUERY, {})
        return dict(data.get("viewer") or {})

    def fetch_teams(self) -> List[Dict[str, Any]]:
        data = self._request(config.TEAMS_QUERY, {"first": config.TEAMS_PAGE_SIZE})
        teams = []
        for node in (data.get("teams") or {}).get("nodes") or []:
            states = ((node.get("states") or {}).get("nodes")) or []
            teams.append({"id": node["id"], "key": node["key"], "name": node["name"], "states": list(states)})
        return teams

    def fetch_changed_issues(self, since: Optional[str]) -> List[Dict[str, Any]]:
        if since is None:
            variables: Dict[str, Any] = {"includeArchived": False}
        else:
            variables = {"filter": {"updatedAt": {"gt": since}}, "includeArchived": True}
        return self._paginate(config.ISSUES_QUERY, variables)

    def fetch_all_issue_ids(self) -> Set[str]:
        return {node["id"] for node in self._paginate(config.ISSUE_IDS_QUERY, {})}

    def fetch_inbox(self, limit: int) -> List[Dict[str, Any]]:
        data = self._request(config.INBOX_QUERY, {"first": int(limit)})
        return list((data.get("notifications") or {}).get("nodes") or [])

    def update_issue(self, issue_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
        unknown = set(fields) - set(UPDATE_INPUT_FIELDS)
        if unknown or not fields:
            raise ValueError(f"issueUpdate only takes {', '.join(UPDATE_INPUT_FIELDS)}.")
        data = self._request(config.ISSUE_UPDATE_MUTATION, {"id": issue_id, "input": dict(fields)})
        payload = data.get("issueUpdate") or {}
        if not payload.get("success") or not payload.get("issue"):
            raise LinearSourceError("Linear reported the update as unsuccessful.")
        return payload["issue"]

    # -- Transport ------------------------------------------------------------
    def _paginate(self, query: str, variables: Dict[str, Any]) -> List[Dict[str, Any]]:
        nodes: List[Dict[str, Any]] = []
        after: Optional[str] = None
        for _ in range(config.MAX_PAGES):
            data = self._request(query, {**variables, "first": config.PAGE_SIZE, "after": after})
            connection = data.get("issues") or {}
            nodes.extend(connection.get("nodes") or [])
            page_info = connection.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                return nodes
            after = page_info.get("endCursor")
            if not after:
                return nodes
        raise LinearSourceError(f"Stopped after {config.MAX_PAGES} pages; the result looks unbounded.")

    def _request(self, query: str, variables: Dict[str, Any]) -> Dict[str, Any]:
        now = self._clock()
        if now < self._not_before:
            raise LinearSourceError(config.ERROR_RATE_LIMITED, retry_after=self._not_before - now)

        body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
        headers = {"Content-Type": "application/json", "Authorization": self._api_key, "User-Agent": "todo-app-linear-sync"}
        status, response_headers, raw = self._transport(self._api_url, body, headers, config.HTTP_TIMEOUT_SECONDS)
        self._read_rate_limit(response_headers)

        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = {}
        errors = payload.get("errors") if isinstance(payload, dict) else None

        if status == 429 or self._is_rate_limited(errors):
            retry = self._seconds_until_reset() or config.RATE_LIMIT_DEFAULT_RETRY_SECONDS
            self._not_before = self._clock() + retry
            raise LinearSourceError(config.ERROR_RATE_LIMITED, retry_after=retry, status=status)
        if status in (401, 403):
            raise LinearSourceError(f"Linear refused the API key (HTTP {status}).", status=status)
        if errors:
            raise LinearSourceError(self._scrub(self._error_text(errors)), status=status)
        if status >= 400:
            raise LinearSourceError(f"Linear API returned HTTP {status}.", status=status)
        return payload.get("data") or {}

    def _read_rate_limit(self, headers: Mapping[str, str]) -> None:
        lowered = {str(key).lower(): value for key, value in (headers or {}).items()}

        def number(name: str) -> Optional[int]:
            try:
                return int(float(lowered[name]))
            except (KeyError, TypeError, ValueError):
                return None

        self.last_rate_limit = {
            "requests_remaining": number("x-ratelimit-requests-remaining"),
            "requests_reset_ms": number("x-ratelimit-requests-reset"),
            "complexity_remaining": number("x-ratelimit-complexity-remaining"),
            "complexity_reset_ms": number("x-ratelimit-complexity-reset"),
        }
        low_requests = (
            self.last_rate_limit["requests_remaining"] is not None
            and self.last_rate_limit["requests_remaining"] < config.RATE_LIMIT_MIN_REMAINING_REQUESTS
        )
        low_complexity = (
            self.last_rate_limit["complexity_remaining"] is not None
            and self.last_rate_limit["complexity_remaining"] < config.RATE_LIMIT_MIN_REMAINING_COMPLEXITY
        )
        if low_requests or low_complexity:
            wait = self._seconds_until_reset() or config.RATE_LIMIT_DEFAULT_RETRY_SECONDS
            self._not_before = self._clock() + wait
            logger.warning("Linear rate limit is low; pausing requests for %.0f s", wait)

    def _seconds_until_reset(self) -> Optional[float]:
        resets = [
            value for value in (self.last_rate_limit.get("requests_reset_ms"), self.last_rate_limit.get("complexity_reset_ms"))
            if value
        ]
        if not resets:
            return None
        wait = max(resets) / 1000.0 - self._clock()
        return wait if wait > 0 else None

    @staticmethod
    def _is_rate_limited(errors: Any) -> bool:
        for error in errors or []:
            extensions = (error or {}).get("extensions") or {}
            if str(extensions.get("code") or "").upper() == "RATELIMITED":
                return True
        return False

    @staticmethod
    def _error_text(errors: List[Dict[str, Any]]) -> str:
        messages = [str((error or {}).get("message") or "unknown error") for error in errors[:3]]
        return "Linear API error: " + "; ".join(messages)

    def _scrub(self, text: str) -> str:
        return text.replace(self._api_key, "***")
