"""Local browser overlay for viewing and editing todos."""

from __future__ import annotations

import argparse
import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

from todo_app import settings
from todo_app.linear import config as linear_config
from todo_app.linear import runtime as linear_runtime
from todo_app.overlay.access_key import ACCESS_KEY_HEADER, load_or_create_access_key
from todo_app.todo_categories import TodoCategoryRegistry
from todo_app.todo_manager import TodoManager
from todo_app.reminders.summary import build_reminder_summary
from todo_app.user_config import get_calendar_users, get_default_calendar_user


logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"
CALENDAR_CACHE_PATH = settings.CALENDAR_TODO_CACHE_PATH
TODO_CALENDAR_WINDOW_DAYS = 7
DEFAULT_HOST = settings.OVERLAY_HOST
DEFAULT_PORT = settings.OVERLAY_PORT
DEFAULT_URL = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"
LOOPBACK_HOSTNAMES = ("127.0.0.1", "localhost")
# The menu bar panel loads from file://, so its requests carry this Origin. A sandboxed
# iframe on any website can send it too, which is why the access key is always required.
PANEL_ORIGIN = "null"
ERROR_FOREIGN_REQUEST = "This request did not come from the to-do app."
ERROR_KEY_REQUIRED = "Access key missing or wrong. Open this page from the menu bar app or with `./todo open`."
ERROR_NOT_LOOPBACK = "The overlay only listens on this machine (127.0.0.1 or localhost), not on {host}."
_UNSET = object()


class TodoOverlayServer(ThreadingHTTPServer):
    """Threaded HTTP server with a shared TodoManager instance."""

    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], request_handler, linear_service: Any = _UNSET):
        if server_address[0] not in LOOPBACK_HOSTNAMES:
            raise ValueError(ERROR_NOT_LOOPBACK.format(host=server_address[0] or "every address"))
        self.access_key = load_or_create_access_key()
        super().__init__(server_address, request_handler)
        # None when Linear sync is off: no cards, no worker, status says enabled=false.
        self.linear = linear_runtime.get_service() if linear_service is _UNSET else linear_service
        self.todo_manager = TodoManager()
        self.category_registry = TodoCategoryRegistry()
        self.default_user = self.todo_manager.normalize_user(None)
        self.calendar_users = get_calendar_users()
        self.default_calendar_user = get_default_calendar_user()


def _is_calendar_todo(todo: Dict[str, Any]) -> bool:
    return str(todo.get("source_type") or "").lower() == "calendar"


def _is_external_readonly(todo: Dict[str, Any]) -> bool:
    """Todos owned by another system (calendar events, Linear issues): no local writes."""
    return str(todo.get("source_type") or "").lower() in {"calendar", "linear"}


def _is_linear_id(todo_id: str) -> bool:
    return unquote(str(todo_id or "")).lower().startswith(linear_config.CARD_ID_PREFIX)


def _reserved_category_error(name: Any, linear_team_names: List[str]) -> Optional[str]:
    """Category names Linear's reserved groups own (D6), or None when the name is free."""
    normalized = _normalize_group_name(name)
    if not normalized:
        return None
    lowered = normalized.lower()
    if lowered.startswith(linear_config.GROUP_PREFIX.rstrip(":")) or lowered in {
        team.lower() for team in linear_team_names
    }:
        return linear_config.ERROR_RESERVED_CATEGORY.format(name=normalized)
    return None


def _source_metadata_dict(todo: Dict[str, Any]) -> Dict[str, Any]:
    metadata = todo.get("source_metadata") or {}
    if isinstance(metadata, str):
        try:
            parsed = json.loads(metadata)
        except (json.JSONDecodeError, TypeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return dict(metadata) if isinstance(metadata, dict) else {}


def _linked_calendar_event_id(todo: Dict[str, Any]) -> Optional[str]:
    linked_events = _linked_calendar_events(todo)
    if linked_events:
        event_id = str(linked_events[0].get("id") or "").strip()
        return event_id or None
    return None


def _linked_calendar_events(todo: Dict[str, Any]) -> List[Dict[str, Any]]:
    metadata = _source_metadata_dict(todo)
    raw_events = metadata.get("linked_calendar_events")
    normalized: List[Dict[str, Any]] = []

    if isinstance(raw_events, list):
        for item in raw_events:
            if not isinstance(item, dict):
                continue
            event_id = str(item.get("id") or item.get("event_id") or "").strip()
            calendar_user = str(item.get("calendar_user") or "").strip()
            if not event_id or not calendar_user:
                continue
            normalized.append(
                {
                    "id": event_id,
                    "calendar_user": calendar_user,
                    "htmlLink": item.get("htmlLink") or item.get("linked_calendar_url"),
                }
            )

    if normalized:
        return normalized

    legacy_event_id = str(metadata.get("linked_calendar_event_id") or metadata.get("calendar_event_id") or "").strip()
    legacy_calendar_user = str(metadata.get("linked_calendar_user") or "").strip()
    if legacy_event_id:
        return [
            {
                "id": legacy_event_id,
                "calendar_user": legacy_calendar_user,
                "htmlLink": metadata.get("linked_calendar_url"),
            }
        ]

    return []


def _chain_info(todo: Dict[str, Any]) -> Dict[str, Any]:
    metadata = _source_metadata_dict(todo)
    chain_id = metadata.get("chain_id")
    chain_parent_id = metadata.get("chain_parent_id")
    chain_position = metadata.get("chain_position")
    advanced_to = metadata.get("advanced_to")
    is_chain = bool(chain_id or chain_parent_id or advanced_to)
    return {
        "chain_id": chain_id,
        "chain_parent_id": chain_parent_id,
        "chain_position": int(chain_position) if chain_position else (1 if is_chain else None),
        "chain_advanced_to": advanced_to,
        "is_chain": is_chain,
    }


def _normalize_group_name(value: Any) -> Optional[str]:
    normalized = re.sub(r"\s+", " ", str(value or "")).strip()
    return normalized or None


def _todo_group_name(todo: Dict[str, Any]) -> Optional[str]:
    direct = _normalize_group_name(todo.get("group"))
    if direct:
        return direct
    metadata = _source_metadata_dict(todo)
    return _normalize_group_name(metadata.get("todo_group"))


def _collect_user_groups(todos: List[Dict[str, Any]]) -> List[str]:
    seen: Dict[str, str] = {}
    for todo in todos:
        if _is_calendar_todo(todo):
            continue
        group_name = _todo_group_name(todo)
        if not group_name:
            continue
        key = group_name.lower()
        if key not in seen:
            seen[key] = group_name
    return sorted(seen.values(), key=lambda value: value.lower())


def _decorate_todo(todo: Dict[str, Any], *, calendar_users: Optional[List[str]] = None) -> Dict[str, Any]:
    row = dict(todo)
    is_calendar = _is_calendar_todo(row)
    linked_calendar_events = _linked_calendar_events(row)
    linked_calendar_event_id = _linked_calendar_event_id(row)
    linked_calendar_users = [
        str(item.get("calendar_user") or "").strip()
        for item in linked_calendar_events
        if str(item.get("calendar_user") or "").strip()
    ]
    available_calendar_users = [str(item).strip() for item in (calendar_users or []) if str(item).strip()]
    missing_calendar_users = [
        calendar_user for calendar_user in available_calendar_users
        if calendar_user not in linked_calendar_users
    ]
    has_due_time = bool(row.get("due_at"))
    is_completed = bool(row.get("completed"))
    chain = _chain_info(row)

    row["calendar_linked"] = bool(linked_calendar_event_id)
    row["calendar_link_url"] = (
        linked_calendar_events[0].get("htmlLink")
        if linked_calendar_events
        else _source_metadata_dict(row).get("linked_calendar_url")
    )
    row["linked_calendar_events"] = linked_calendar_events
    row["linked_calendar_users"] = linked_calendar_users
    row["missing_calendar_users"] = missing_calendar_users
    row["readonly"] = is_calendar
    row["can_edit"] = not is_calendar
    row["can_toggle_complete"] = not is_calendar
    row["can_delete"] = not is_calendar
    row["can_send_email"] = (not is_calendar) and (not is_completed)
    row["can_add_to_calendar"] = (
        (not is_calendar)
        and (not is_completed)
        and has_due_time
        and (bool(missing_calendar_users) if available_calendar_users else (not linked_calendar_event_id))
    )
    row["can_create_invite"] = row["can_add_to_calendar"]
    row["can_advance"] = (not is_calendar) and (not is_completed)
    row["group"] = _todo_group_name(row)
    row.update(chain)

    try:
        row["reminder_info"] = build_reminder_summary(row, datetime.now(timezone.utc))
    except Exception:  # never let reminder summarization break the todo list
        row["reminder_info"] = None

    return row


def _is_calendar_todo_in_window(todo_manager: TodoManager, todo: Dict[str, Any], *, days: int) -> bool:
    if not _is_calendar_todo(todo):
        return False

    due_dt = todo_manager._parse_due_from_row(todo)
    if due_dt is None:
        return False

    due_local = due_dt.astimezone(todo_manager._tz)
    now_local = datetime.now(todo_manager._tz)
    latest_local = now_local + timedelta(days=days)
    return now_local <= due_local <= latest_local


def _sort_todos_for_ui(todo_manager: TodoManager, todos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(todos, key=todo_manager._todo_sort_key)


def _load_cached_calendar_todos(todo_manager: TodoManager, *, user: str) -> List[Dict[str, Any]]:
    if not CALENDAR_CACHE_PATH.exists():
        return []

    try:
        payload = json.loads(CALENDAR_CACHE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # pragma: no cover - defensive logging
        logger.warning("Failed to read calendar todo cache: %s", exc)
        return []

    cached_todos = payload.get("calendar_todos", [])
    if not isinstance(cached_todos, list):
        return []

    merged: List[Dict[str, Any]] = []
    for todo in cached_todos:
        if not isinstance(todo, dict):
            continue
        if str(todo.get("user_id") or "").lower() != user.lower():
            continue
        if bool(todo.get("completed")):
            continue
        formatted = todo_manager._format_todo(todo)
        if _is_calendar_todo_in_window(todo_manager, formatted, days=TODO_CALENDAR_WINDOW_DAYS):
            merged.append(formatted)
    return _sort_todos_for_ui(todo_manager, merged)


def _get_todos_for_mode(todo_manager: TodoManager, *, user: str, mode: str, limit: int) -> List[Dict[str, Any]]:
    cached_calendar_todos = _load_cached_calendar_todos(todo_manager, user=user)

    if mode == "due":
        regular_due = [
            todo
            for todo in todo_manager.list_todos(
                user=user,
                include_completed=False,
                limit=limit,
                only_due_today=True,
            )
            if not _is_calendar_todo(todo)
        ]
        today = datetime.now(todo_manager._tz).date()
        due_cached = [
            todo
            for todo in cached_calendar_todos
            if (todo_manager._parse_due_from_row(todo) and todo_manager._parse_due_from_row(todo).astimezone(todo_manager._tz).date() == today)
        ]
        return _sort_todos_for_ui(todo_manager, regular_due + due_cached)[:limit]

    if mode == "completed":
        completed = [
            todo
            for todo in todo_manager.list_todos(
                user=user,
                include_completed=True,
                limit=limit,
            )
            if todo.get("completed")
        ]
        return _sort_todos_for_ui(todo_manager, completed)[:limit]

    if mode == "all":
        regular_all = [
            todo
            for todo in todo_manager.list_todos(
                user=user,
                include_completed=True,
                limit=limit,
            )
            if not _is_calendar_todo(todo)
        ]
        return _sort_todos_for_ui(todo_manager, regular_all + cached_calendar_todos)[:limit]

    regular_open = [
        todo
        for todo in todo_manager.list_todos(
            user=user,
            include_completed=False,
            limit=limit,
        )
        if not _is_calendar_todo(todo)
    ]
    return _sort_todos_for_ui(todo_manager, regular_open + cached_calendar_todos)[:limit]


def _json_bytes(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=True).encode("utf-8")


def _parse_json_body(handler: BaseHTTPRequestHandler) -> Dict[str, Any]:
    content_length = int(handler.headers.get("Content-Length", "0") or "0")
    if content_length <= 0:
        return {}

    raw = handler.rfile.read(content_length)
    if not raw:
        return {}

    try:
        decoded = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON body: {exc.msg}") from exc

    if not isinstance(decoded, dict):
        raise ValueError("JSON body must be an object.")
    return decoded


def make_handler() -> type[BaseHTTPRequestHandler]:
    class TodoOverlayHandler(BaseHTTPRequestHandler):
        server: TodoOverlayServer

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if self._refuse_unauthorized(parsed.path):
                return
            if parsed.path == "/api/health":
                self._send_json(
                    {
                        "success": True,
                        "available": self.server.todo_manager.is_available(),
                        "default_user": self.server.default_user,
                    }
                )
                return

            if parsed.path == "/api/config":
                self._send_json(
                    {
                        "success": True,
                        "default_user": self.server.default_user,
                        "calendar_users": self.server.calendar_users,
                        "default_calendar_user": self.server.default_calendar_user,
                        "refresh_interval_seconds": 30,
                    }
                )
                return

            if parsed.path == "/api/todos/summary":
                self._handle_summary(parsed.query)
                return

            if parsed.path in ("/api/todos/groups", "/api/todos/categories"):
                self._handle_groups(parsed.query)
                return

            if parsed.path == "/api/todos":
                self._handle_list(parsed.query)
                return

            if parsed.path == "/api/linear/status":
                self._handle_linear_status()
                return

            if parsed.path == "/api/linear/notifications":
                self._handle_linear_notifications()
                return

            route = self._todo_route(parsed.path)
            if route and route["action"] == "chain":
                self._handle_chain(route["todo_id"], parsed.query)
                return

            self._serve_static(parsed.path)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if self._refuse_unauthorized(parsed.path):
                return
            if parsed.path == "/api/todos":
                self._handle_create()
                return

            if parsed.path == "/api/todos/categories":
                self._handle_register_category()
                return

            if parsed.path == "/api/linear/notifications/seen":
                self._handle_linear_seen()
                return

            route = self._todo_route(parsed.path)
            if self._refuse_linear_todo_route(route):
                return
            if route and route["action"] == "complete":
                self._handle_toggle(route["todo_id"], completed=True)
                return
            if route and route["action"] == "reopen":
                self._handle_toggle(route["todo_id"], completed=False)
                return
            if route and route["action"] == "calendar":
                self._handle_add_to_calendar(route["todo_id"])
                return
            if route and route["action"] == "invite":
                self._handle_create_invite(route["todo_id"])
                return
            if route and route["action"] == "advance":
                self._handle_advance(route["todo_id"])
                return

            self._send_json({"success": False, "error": "Not found."}, status=HTTPStatus.NOT_FOUND)

        def do_PATCH(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if self._refuse_unauthorized(parsed.path):
                return
            if parsed.path.startswith("/api/linear/issues/"):
                self._handle_linear_issue_update(parsed.path[len("/api/linear/issues/"):])
                return

            route = self._todo_route(parsed.path)
            if self._refuse_linear_todo_route(route):
                return
            if route and route["action"] == "update":
                self._handle_update(route["todo_id"])
                return

            self._send_json({"success": False, "error": "Not found."}, status=HTTPStatus.NOT_FOUND)

        def do_DELETE(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if self._refuse_unauthorized(parsed.path):
                return
            if parsed.path == "/api/todos/categories":
                self._handle_delete_category(parsed.query)
                return

            route = self._todo_route(parsed.path)
            if self._refuse_linear_todo_route(route):
                return
            if route and route["action"] == "delete":
                self._handle_delete(route["todo_id"])
                return

            self._send_json({"success": False, "error": "Not found."}, status=HTTPStatus.NOT_FOUND)

        def log_message(self, fmt: str, *args: Any) -> None:
            logger.info("%s - %s", self.address_string(), fmt % args)

        def _serve_static(self, path: str) -> None:
            normalized = path or "/"
            if normalized == "/":
                normalized = "/index.html"

            requested = (STATIC_DIR / normalized.lstrip("/")).resolve()
            # Generated files (the menu bar's _menubar_index.html holds the access key).
            if requested.name.startswith("_") or (STATIC_DIR not in requested.parents and requested != STATIC_DIR):
                self._send_json({"success": False, "error": "Forbidden."}, status=HTTPStatus.FORBIDDEN)
                return

            if not requested.is_file():
                self._send_json({"success": False, "error": "Not found."}, status=HTTPStatus.NOT_FOUND)
                return

            content_type = "text/plain; charset=utf-8"
            if requested.suffix == ".html":
                content_type = "text/html; charset=utf-8"
            elif requested.suffix == ".css":
                content_type = "text/css; charset=utf-8"
            elif requested.suffix == ".js":
                content_type = "application/javascript; charset=utf-8"

            payload = requested.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _handle_summary(self, query: str) -> None:
            manager = self.server.todo_manager
            user = self._query_value(query, "user") or self.server.default_user
            cached_calendar_todos = _load_cached_calendar_todos(manager, user=user)
            include_backlog = self._query_value(query, "linear_backlog") == "1"
            linear_counts = {
                mode: len(self._linear_cards(mode, include_backlog=include_backlog))
                for mode in ("open", "due", "completed")
            }

            if not manager.is_available() and not cached_calendar_todos and not self.server.linear:
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            if manager.is_available():
                open_todos = _get_todos_for_mode(manager, user=user, mode="open", limit=200)
                due_today = _get_todos_for_mode(manager, user=user, mode="due", limit=200)
                completed = _get_todos_for_mode(manager, user=user, mode="completed", limit=200)
            else:
                today = datetime.now(manager._tz).date()
                open_todos = cached_calendar_todos
                due_today = [
                    todo
                    for todo in cached_calendar_todos
                    if (manager._parse_due_from_row(todo) and manager._parse_due_from_row(todo).astimezone(manager._tz).date() == today)
                ]
                completed = []
            self._send_json(
                {
                    "success": True,
                    "counts": {
                        "open": len(open_todos) + linear_counts["open"],
                        "due": len(due_today) + linear_counts["due"],
                        "completed": len(completed) + linear_counts["completed"],
                    },
                }
            )

        def _handle_list(self, query: str) -> None:
            manager = self.server.todo_manager
            user = self._query_value(query, "user") or self.server.default_user
            mode = (self._query_value(query, "mode") or "open").lower()
            limit = self._query_int(query, "limit", default=100, minimum=1, maximum=500)
            cached_calendar_todos = _load_cached_calendar_todos(manager, user=user)
            linear_cards = self._linear_cards(mode, include_backlog=self._query_value(query, "linear_backlog") == "1")

            if not manager.is_available() and not cached_calendar_todos and not self.server.linear:
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            if manager.is_available():
                todos = _get_todos_for_mode(manager, user=user, mode=mode, limit=limit)
            else:
                if mode not in {"open", "due", "all"}:
                    todos = []
                elif mode == "due":
                    today = datetime.now(manager._tz).date()
                    todos = [
                        todo
                        for todo in cached_calendar_todos
                        if (manager._parse_due_from_row(todo) and manager._parse_due_from_row(todo).astimezone(manager._tz).date() == today)
                    ][:limit]
                else:
                    todos = cached_calendar_todos[:limit]

            self._send_json(
                {
                    "success": True,
                    "mode": mode,
                    "user": user,
                    "count": len(todos) + len(linear_cards),
                    # Linear cards come pre-shaped from the mirror (linear/mapping.py).
                    "todos": [
                        _decorate_todo(todo, calendar_users=self.server.calendar_users)
                        for todo in todos
                    ] + linear_cards,
                }
            )

        def _categories_for(self, user: str) -> List[str]:
            """Registered categories unioned with groups already in use on todos."""
            manager = self.server.todo_manager
            if manager.is_available():
                todos = manager.list_todos(user=user, include_completed=True, limit=500)
            else:
                todos = _load_cached_calendar_todos(manager, user=user)

            return self.server.category_registry.list_categories(
                user,
                groups_in_use=_collect_user_groups(todos),
            )

        def _handle_groups(self, query: str) -> None:
            user = self._query_value(query, "user") or self.server.default_user
            categories = self._categories_for(user)

            self._send_json(
                {
                    "success": True,
                    "user": user,
                    # "groups" is the historical key; "categories" is the current name.
                    "groups": categories,
                    "categories": categories,
                    # Removed from the pickers, but still carried by past todos, which is
                    # why the client needs them: it must not re-derive them from todos.
                    "hidden": self.server.category_registry.list_hidden(user),
                }
            )

        def _handle_register_category(self) -> None:
            try:
                payload = _parse_json_body(self)
                user = str(payload.get("user") or self.server.default_user)
                name = payload.get("name") or payload.get("category") or payload.get("group")
                self._ensure_category_not_reserved(name)
                category = self.server.category_registry.register(user, str(name or ""))
                self._send_json(
                    {
                        "success": True,
                        "user": user,
                        "category": category,
                        "categories": self._categories_for(user),
                        "hidden": self.server.category_registry.list_hidden(user),
                    },
                    status=HTTPStatus.CREATED,
                )
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json(
                    {"success": False, "error": str(exc)},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )

        def _handle_delete_category(self, query: str) -> None:
            """Remove a category from the pickers. Todos keep their group untouched."""
            try:
                user = self._query_value(query, "user") or self.server.default_user
                name = self._query_value(query, "name") or self._query_value(query, "category")
                if not name:
                    self._send_json(
                        {"success": False, "error": "A category name is required."},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return

                removed_name = self.server.category_registry.hide(user, name)
                self._send_json(
                    {
                        "success": True,
                        "user": user,
                        "category": removed_name,
                        "removed": True,
                        "categories": self._categories_for(user),
                        "hidden": self.server.category_registry.list_hidden(user),
                    }
                )
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json(
                    {"success": False, "error": str(exc)},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )

        def _handle_create(self) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                payload = _parse_json_body(self)
                title = str(payload.get("title") or "").strip()
                if not title:
                    raise ValueError("Title is required.")

                user = str(payload.get("user") or self.server.default_user)
                self._ensure_category_not_reserved(payload.get("group"))
                todo = manager.create_todo(
                    user=user,
                    title=title,
                    details=self._optional_string(payload, "details"),
                    due_at=self._optional_string(payload, "due_at"),
                    group=self._optional_string(payload, "group"),
                    source_type="manual",
                    source_id=self._optional_string(payload, "source_id"),
                    source_metadata={"created_via": "todo_overlay"},
                )
                self._send_json(
                    {
                        "success": True,
                        "action": "create",
                        "briefing_refreshed": True,
                        "todo": _decorate_todo(todo, calendar_users=self.server.calendar_users),
                    },
                    status=HTTPStatus.CREATED,
                )
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_update(self, todo_id: str) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                payload = _parse_json_body(self)
                user = str(payload.get("user") or self.server.default_user)
                current = manager.resolve_todo(user=user, todo_id=todo_id, include_completed=True)
                self._ensure_mutable(current)

                title_supplied = "title" in payload
                details_supplied = "details" in payload
                due_supplied = "due_at" in payload
                group_supplied = "group" in payload
                clear_due_at = bool(payload.get("clear_due_at"))
                clear_group = bool(payload.get("clear_group"))
                if due_supplied and not str(payload.get("due_at") or "").strip():
                    clear_due_at = True
                if group_supplied and not str(payload.get("group") or "").strip():
                    clear_group = True

                if not any(key in payload for key in ("title", "details", "due_at", "clear_due_at", "group", "clear_group")):
                    raise ValueError("Update requires at least one field change.")

                title = None
                if title_supplied:
                    title = str(payload.get("title") or "").strip()
                    if not title:
                        raise ValueError("Title cannot be empty.")

                details = None
                if details_supplied:
                    details = "" if payload.get("details") is None else str(payload.get("details"))

                due_at = None
                if due_supplied and not clear_due_at:
                    due_at = str(payload.get("due_at") or "").strip()

                group = None
                if group_supplied and not clear_group:
                    group = str(payload.get("group") or "").strip()
                    self._ensure_category_not_reserved(group)

                todo = manager.update_todo(
                    user=user,
                    todo_id=todo_id,
                    title=title,
                    details=details,
                    due_at=due_at,
                    clear_due_at=clear_due_at,
                    group=group,
                    clear_group=clear_group,
                )
                self._send_json(
                    {
                        "success": True,
                        "action": "update",
                        "briefing_refreshed": True,
                        "todo": _decorate_todo(todo, calendar_users=self.server.calendar_users),
                    }
                )
            except PermissionError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.CONFLICT)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_toggle(self, todo_id: str, *, completed: bool) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                payload = _parse_json_body(self)
                user = str(payload.get("user") or self.server.default_user)
                current = manager.resolve_todo(user=user, todo_id=todo_id, include_completed=True)
                self._ensure_mutable(current)

                if completed:
                    todo = manager.complete_todo(user=user, todo_id=todo_id)
                    action = "complete"
                else:
                    todo = manager.reopen_todo(user=user, todo_id=todo_id)
                    action = "reopen"

                self._send_json(
                    {
                        "success": True,
                        "action": action,
                        "briefing_refreshed": True,
                        "todo": _decorate_todo(todo, calendar_users=self.server.calendar_users),
                    }
                )
            except PermissionError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.CONFLICT)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_delete(self, todo_id: str) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                payload = _parse_json_body(self)
                user = str(payload.get("user") or self.server.default_user)
                current = manager.resolve_todo(user=user, todo_id=todo_id, include_completed=True)
                self._ensure_mutable(current)
                todo = manager.delete_todo(user=user, todo_id=todo_id)
                self._send_json(
                    {
                        "success": True,
                        "action": "delete",
                        "briefing_refreshed": True,
                        "todo": _decorate_todo(todo, calendar_users=self.server.calendar_users),
                    }
                )
            except PermissionError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.CONFLICT)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_add_to_calendar(self, todo_id: str) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                payload = _parse_json_body(self)
                user = str(payload.get("user") or self.server.default_user)
                raw_calendar_users = payload.get("calendar_users") or []
                if raw_calendar_users and not isinstance(raw_calendar_users, list):
                    raise ValueError("calendar_users must be an array.")
                calendar_users = [str(value).strip() for value in raw_calendar_users if str(value).strip()]
                result = manager.add_todo_to_calendar(
                    user=user,
                    todo_id=todo_id,
                    calendar_user=self._optional_string(payload, "calendar_user"),
                    calendar_users=calendar_users,
                )
                self._send_json(
                    {
                        "success": True,
                        "action": "calendar",
                        "todo": _decorate_todo(result["todo"], calendar_users=self.server.calendar_users),
                        "calendar_event": result["calendar_event"],
                        "calendar_events": result.get("calendar_events", []),
                    }
                )
            except PermissionError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.CONFLICT)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_create_invite(self, todo_id: str) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                payload = _parse_json_body(self)
                user = str(payload.get("user") or self.server.default_user)
                raw_attendees = payload.get("attendees") or []
                if not isinstance(raw_attendees, list):
                    raise ValueError("Attendees must be an array of email addresses.")
                attendees = [str(value).strip() for value in raw_attendees if str(value).strip()]
                if not attendees:
                    raise ValueError("At least one attendee email is required.")

                result = manager.add_todo_to_calendar(
                    user=user,
                    todo_id=todo_id,
                    calendar_user=self._optional_string(payload, "calendar_user"),
                    attendees=attendees,
                )
                self._send_json(
                    {
                        "success": True,
                        "action": "invite",
                        "todo": _decorate_todo(result["todo"], calendar_users=self.server.calendar_users),
                        "calendar_event": result["calendar_event"],
                    }
                )
            except PermissionError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.CONFLICT)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_advance(self, todo_id: str) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                payload = _parse_json_body(self)
                user = str(payload.get("user") or self.server.default_user)
                current = manager.resolve_todo(user=user, todo_id=todo_id, include_completed=True)
                self._ensure_mutable(current)
                if current.get("completed"):
                    raise ValueError("Cannot advance a completed todo. Reopen it first.")

                title = str(payload.get("title") or "").strip()
                if not title:
                    raise ValueError("Title is required for the next step.")

                result = manager.advance_todo(
                    user=user,
                    todo_id=todo_id,
                    title=title,
                    details=self._optional_string(payload, "details"),
                    due_at=self._optional_string(payload, "due_at"),
                )
                self._send_json(
                    {
                        "success": True,
                        "action": "advance",
                        "briefing_refreshed": True,
                        "previous_todo": _decorate_todo(result["previous"], calendar_users=self.server.calendar_users),
                        "todo": _decorate_todo(result["current"], calendar_users=self.server.calendar_users),
                        "chain_id": result["chain_id"],
                        "chain_position": result["chain_position"],
                    },
                    status=HTTPStatus.CREATED,
                )
            except PermissionError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.CONFLICT)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_chain(self, todo_id: str, query: str) -> None:
            manager = self.server.todo_manager
            if not manager.is_available():
                self._send_json(
                    {"success": False, "error": "Supabase is not available for todos."},
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return

            try:
                user = self._query_value(query, "user") or self.server.default_user
                chain = manager.get_chain(user=user, todo_id=todo_id)
                self._send_json(
                    {
                        "success": True,
                        "count": len(chain),
                        "chain": [
                            _decorate_todo(todo, calendar_users=self.server.calendar_users)
                            for todo in chain
                        ],
                    }
                )
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def _todo_route(self, path: str) -> Optional[Dict[str, str]]:
            parts = [segment for segment in path.split("/") if segment]
            if len(parts) < 3 or parts[0] != "api" or parts[1] != "todos":
                return None

            todo_id = parts[2]
            if len(parts) == 3:
                return {"todo_id": todo_id, "action": "delete" if self.command == "DELETE" else "update"}
            if len(parts) == 4 and parts[3] in {"complete", "reopen", "calendar", "invite", "advance", "chain"}:
                return {"todo_id": todo_id, "action": parts[3]}
            return None

        def _ensure_mutable(self, todo: Dict[str, Any]) -> None:
            if _is_external_readonly(todo):
                raise PermissionError("Calendar and Linear items are read-only in the overlay.")

        def _ensure_category_not_reserved(self, name: Any) -> None:
            linear = self.server.linear
            error = _reserved_category_error(name, linear.reserved_team_names() if linear else [])
            if error:
                raise ValueError(error)

        def _refuse_linear_todo_route(self, route: Optional[Dict[str, str]]) -> bool:
            """Local-todo write routes never touch a linear: id (403)."""
            if route and _is_linear_id(route["todo_id"]):
                self._send_json({"success": False, "error": linear_config.ERROR_LOCAL_WRITE}, status=HTTPStatus.FORBIDDEN)
                return True
            return False

        # -- Access ---------------------------------------------------------------
        def _refuse_unauthorized(self, path: str) -> bool:
            """Gate for every API route. True when the request was answered with a refusal."""
            # Split like _todo_route does, so "//api/todos/1" can't reach a route unchecked.
            if [segment for segment in path.split("/") if segment][:1] != ["api"]:
                return False
            if not self._is_from_this_app():
                self._send_json({"success": False, "error": ERROR_FOREIGN_REQUEST}, status=HTTPStatus.FORBIDDEN)
                return True
            supplied_key = self.headers.get(ACCESS_KEY_HEADER) or ""
            if not secrets.compare_digest(supplied_key.encode("utf-8"), self.server.access_key.encode("utf-8")):
                self._send_json({"success": False, "error": ERROR_KEY_REQUIRED}, status=HTTPStatus.UNAUTHORIZED)
                return True
            return False

        def _is_from_this_app(self) -> bool:
            """Host and Origin check: stops DNS rebinding and requests from other websites.

            Host must be loopback (with this server's port when a port is given). Origin,
            when present, must be the overlay's own page or the menu bar panel.
            """
            host = (self.headers.get("Host") or "").strip().lower()
            hostname, _, host_port = host.partition(":")
            if hostname not in LOOPBACK_HOSTNAMES or (host_port and host_port != str(self.server.server_address[1])):
                return False
            origin = self.headers.get("Origin")
            return origin is None or self._is_own_origin(origin)

        def _is_own_origin(self, origin: str) -> bool:
            port = self.server.server_address[1]
            own_origins = {PANEL_ORIGIN, *(f"http://{name}:{port}" for name in LOOPBACK_HOSTNAMES)}
            return origin.strip().lower() in own_origins

        # -- Linear ---------------------------------------------------------------
        def _linear_cards(self, mode: str, *, include_backlog: bool) -> List[Dict[str, Any]]:
            linear = self.server.linear
            if linear is None:
                return []
            try:
                return linear.cards(mode, include_backlog=include_backlog)
            except Exception:  # Linear must never break the todo list
                logger.exception("Failed to build Linear cards")
                return []

        def _linear_service_or_refuse(self, *, write: bool = False):
            linear = self.server.linear
            if linear is None:
                if write:
                    self._send_json({"success": False, "error": linear_config.ERROR_DISABLED}, status=HTTPStatus.FORBIDDEN)
                else:
                    self._send_json({"success": True, "enabled": False})
                return None
            return linear

        def _handle_linear_status(self) -> None:
            linear = self._linear_service_or_refuse()
            if linear is not None:
                self._send_json(linear.status_payload())

        def _handle_linear_notifications(self) -> None:
            linear = self._linear_service_or_refuse()
            if linear is None:
                return
            if linear.notifications is None:
                self._send_json({"success": True, "unseen_count": 0, "notifications": []})
                return
            self._send_json({"success": True, **linear.notifications.inbox_payload()})

        def _handle_linear_seen(self) -> None:
            linear = self._linear_service_or_refuse(write=True)
            if linear is None:
                return
            try:
                payload = _parse_json_body(self)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            ids = payload.get("ids")
            if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
                self._send_json({"success": False, "error": "ids must be a list of strings."}, status=HTTPStatus.BAD_REQUEST)
                return
            linear.mark_seen(ids)
            self._send_json({"success": True})

        def _handle_linear_issue_update(self, raw_issue_id: str) -> None:
            linear = self._linear_service_or_refuse(write=True)
            if linear is None:
                return
            try:
                payload = _parse_json_body(self)
            except ValueError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            issue_id = unquote(raw_issue_id)
            if issue_id.startswith(linear_config.CARD_ID_PREFIX):
                issue_id = issue_id[len(linear_config.CARD_ID_PREFIX):]
            try:
                card = linear.update_issue(issue_id, payload)
            except linear_runtime.LinearEditError as exc:
                self._send_json({"success": False, "error": str(exc)}, status=HTTPStatus(exc.status))
                return
            self._send_json({"success": True, "todo": card})

        def _query_value(self, query: str, key: str) -> Optional[str]:
            values = parse_qs(query).get(key, [])
            if not values:
                return None
            return values[0]

        def _query_int(
            self,
            query: str,
            key: str,
            *,
            default: int,
            minimum: int,
            maximum: int,
        ) -> int:
            raw = self._query_value(query, key)
            if raw is None:
                return default

            try:
                value = int(raw)
            except ValueError:
                return default
            return max(minimum, min(maximum, value))

        def _optional_string(self, payload: Dict[str, Any], key: str) -> Optional[str]:
            if key not in payload:
                return None
            value = payload.get(key)
            if value is None:
                return None
            text = str(value).strip()
            return text or None

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(HTTPStatus.NO_CONTENT)
            self._cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _cors_headers(self) -> None:
            # Only the overlay's own page and the panel may read answers. Any other site gets
            # no CORS headers at all.
            origin = (self.headers.get("Origin") or "").strip().lower()
            self.send_header("Vary", "Origin")
            if not self._is_own_origin(origin):
                return
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", f"Content-Type, {ACCESS_KEY_HEADER}")

        def _send_json(self, payload: Dict[str, Any], *, status: HTTPStatus = HTTPStatus.OK) -> None:
            body = _json_bytes(payload)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self._cors_headers()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return TodoOverlayHandler


def create_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, linear_service: Any = _UNSET) -> TodoOverlayServer:
    """Create a configured overlay server instance without starting it."""
    return TodoOverlayServer((host, port), make_handler(), linear_service=linear_service)


def run_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    server = create_server(host=host, port=port)
    # Standalone runs sync Linear themselves; inside the menu bar app, the app does.
    if server.linear is not None:
        server.linear.start()
    logger.info("Starting todo overlay on http://%s:%s", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:  # pragma: no cover - interactive shutdown
        logger.info("Stopping todo overlay")
    finally:
        if server.linear is not None:
            server.linear.stop()
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Local todo overlay")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Host to bind to.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Port to bind to.")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
