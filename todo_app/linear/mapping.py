"""Linear issue -> todo card, and the display filter (D3, D7, D9, mapping table). Pure: no I/O."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from todo_app.linear import config

_ISSUE_TAG = re.compile(r"<issue\b([^>]*?)(?:/>|>(.*?)</issue>)", re.S)
_ATTR = re.compile(r'(\w[\w-]*)="([^"]*)"')
_DATE_TAG = re.compile(r"<linear-date\b[^>]*?(?:/>|>(.*?)</linear-date>)", re.S)


def _issue_tag_text(match: "re.Match[str]") -> str:
    attrs = dict(_ATTR.findall(match.group(1) or ""))
    inner = (match.group(2) or "").strip()
    return attrs.get("label") or attrs.get("identifier") or inner or attrs.get("id", "")


def markdown_to_plain(raw: Optional[str], max_chars: int = config.DESCRIPTION_MAX_CHARS) -> Tuple[str, bool]:
    """Linear markdown -> plain text for display. Returns (text, was_truncated).

    The UI renders this as text, never HTML; stripping markup only stops asterisks and
    backticks showing up as noise. Linear's inline tags keep their human label.
    """
    text = raw or ""
    text = _ISSUE_TAG.sub(_issue_tag_text, text)
    text = _DATE_TAG.sub(lambda m: (m.group(1) or "").strip(), text)
    text = re.sub(r"<[^>\n]+>", "", text)
    text = re.sub(r"^\s*```.*$", "", text, flags=re.M)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)
    text = re.sub(r"^\s{0,3}>\s?", "", text, flags=re.M)
    text = re.sub(r"^(\s*)[-*+]\s+(?:\[[ xX]\]\s+)?", r"\1• ", text, flags=re.M)
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text, flags=re.S)
    text = re.sub(r"(?<![\w*])[*_](?!\s)(.+?)(?<!\s)[*_](?![\w*])", r"\1", text)
    text = re.sub(r"~~(.+?)~~", r"\1", text)
    text = text.replace("`", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if len(text) <= max_chars:
        return text, False
    cut = text[:max_chars]
    if " " in cut[max_chars // 2:]:
        cut = cut.rsplit(None, 1)[0]
    return cut.rstrip(" ,;:([-•\n") + "…", True


def is_completed_type(state_type: Optional[str]) -> bool:
    return (state_type or "") in config.COMPLETED_STATE_TYPES


def is_removed(issue: Dict[str, Any]) -> bool:
    """Archived or trashed issues leave the mirror (D8)."""
    return bool(issue.get("archivedAt")) or bool(issue.get("trashed"))


def safe_url(url: Optional[str]) -> Optional[str]:
    return url if isinstance(url, str) and url.startswith(config.ALLOWED_URL_PREFIX) else None


def issue_to_card(issue: Dict[str, Any], viewer_id: Optional[str]) -> Dict[str, Any]:
    state = issue.get("state") or {}
    team = issue.get("team") or {}
    assignee = issue.get("assignee") or None
    project = issue.get("project") or None
    parent = issue.get("parent") or None
    details, truncated = markdown_to_plain(issue.get("description"))
    due = issue.get("dueDate") or None
    priority = int(issue.get("priority") or 0)
    assignee_is_me = bool(assignee and viewer_id and assignee.get("id") == viewer_id)

    return {
        "id": f"{config.CARD_ID_PREFIX}{issue['id']}",
        "title": issue.get("title") or "",
        "details": details or None,
        "details_truncated": truncated,
        "due_at": due,
        "all_day": bool(due),
        "due_display": due,
        "completed": is_completed_type(state.get("type")),
        "source_type": "linear",
        "group": f"{config.GROUP_PREFIX}{team.get('key', '')}",
        "url": safe_url(issue.get("url")),
        "readonly": True,
        "can_edit": False,
        "can_toggle_complete": False,
        "can_delete": False,
        "can_send_email": False,
        "can_add_to_calendar": False,
        "can_create_invite": False,
        "can_advance": False,
        "is_chain": False,
        "reminder_info": None,
        "linear_edits": list(config.EDITABLE_FIELDS),
        "linear": {
            "issue_id": issue["id"],
            "identifier": issue.get("identifier"),
            "team_id": team.get("id"),
            "team_key": team.get("key"),
            "team_name": team.get("name"),
            "state_id": state.get("id"),
            "state_name": state.get("name"),
            "state_type": state.get("type"),
            "priority": priority,
            "priority_label": config.PRIORITY_LABELS.get(priority, issue.get("priorityLabel") or "No priority"),
            "project_name": (project or {}).get("name"),
            "assignee_is_me": assignee_is_me,
            "assignee_name": None if (assignee is None or assignee_is_me) else assignee.get("name"),
            "parent_identifier": (parent or {}).get("identifier"),
            "updated_at": issue.get("updatedAt"),
        },
    }


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _shown_assignee(issue: Dict[str, Any], viewer_id: Optional[str]) -> bool:
    if config.SHOWN_ASSIGNEES == "everyone":
        return True
    assignee = issue.get("assignee") or None
    return assignee is None or (viewer_id is not None and assignee.get("id") == viewer_id)


def _closed_recently(issue: Dict[str, Any], now: datetime) -> bool:
    closed = _parse_iso(issue.get("completedAt")) or _parse_iso(issue.get("canceledAt")) or _parse_iso(issue.get("updatedAt"))
    return closed is not None and now - closed <= timedelta(days=config.COMPLETED_RETENTION_DAYS)


def _sort_key(issue: Dict[str, Any]) -> tuple:
    state_type = (issue.get("state") or {}).get("type")
    priority = int(issue.get("priority") or 0) or 5
    return (
        issue.get("dueDate") is None,
        issue.get("dueDate") or "",
        config.STATE_TYPE_SORT_RANK.get(state_type, 9),
        priority,
        issue.get("identifier") or "",
    )


def select_issues(
    issues: Iterable[Dict[str, Any]],
    *,
    viewer_id: Optional[str],
    mode: str,
    include_backlog: bool,
    today: date,
    now: datetime,
) -> List[Dict[str, Any]]:
    """The display filter (D3): which mirrored issues become cards for a list mode."""
    selected = []
    for issue in issues:
        if is_removed(issue) or not _shown_assignee(issue, viewer_id):
            continue
        state_type = (issue.get("state") or {}).get("type")
        if mode == "completed":
            if is_completed_type(state_type) and _closed_recently(issue, now):
                selected.append(issue)
            continue
        shown_types = set(config.OPEN_STATE_TYPES) | (set(config.BACKLOG_STATE_TYPES) if include_backlog else set())
        if state_type not in shown_types:
            continue
        if mode == "due" and issue.get("dueDate") != today.isoformat():
            continue
        selected.append(issue)
    return sorted(selected, key=_sort_key)


def team_states_for_menu(team: Dict[str, Any]) -> List[Dict[str, Any]]:
    states = [
        {"id": state["id"], "name": state["name"], "type": state["type"], "position": state.get("position", 0)}
        for state in team.get("states") or []
        if state.get("type") not in config.HIDDEN_MENU_STATE_TYPES
    ]
    return sorted(states, key=lambda state: (state["position"], state["name"]))


def notification_to_item(notification: Dict[str, Any], *, seen: bool) -> Dict[str, Any]:
    issue = notification.get("issue") or {}
    actor = (notification.get("actor") or {}).get("name")
    label = config.NOTIFICATION_TYPE_LABELS.get(notification.get("type") or "", config.NOTIFICATION_FALLBACK_LABEL)
    return {
        "id": notification["id"],
        "type": notification.get("type") or "",
        "title": issue.get("title") or label,
        "subtitle": " · ".join(part for part in (label, actor) if part) or None,
        "identifier": issue.get("identifier"),
        "url": safe_url(issue.get("url")),
        "created_at": notification.get("createdAt"),
        "seen": seen,
    }
