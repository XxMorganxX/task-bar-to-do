"""Shared harness for overlay tests with Linear: a real HTTP server, fake todos and fake Linear."""

from __future__ import annotations

import http.client
import json
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from todo_app.linear.fake_source import FakeLinearSource
from todo_app.linear.mirror import LinearMirror
from todo_app.linear.runtime import LinearService
from todo_app.overlay.access_key import ACCESS_KEY_HEADER


ACCESS_KEY = "test-access-key"


class FakeTodoManager:
    """Just enough of TodoManager for the overlay's list routes, with one local todo."""

    _tz = ZoneInfo("UTC")

    def __init__(self):
        self.created = []
        self.todos = [
            {"id": "todo-1", "user_id": "TestUser", "title": "Buy milk", "completed": False, "due_at": None, "source_type": "manual"}
        ]

    def normalize_user(self, user):
        return user or "TestUser"

    def is_available(self):
        return True

    def list_todos(self, user, include_completed=False, limit=100, only_due_today=False):
        if only_due_today:
            return []  # the local todo has no due date
        return [todo for todo in self.todos if include_completed or not todo["completed"]][:limit]

    def _todo_sort_key(self, todo):
        return (1 if todo.get("completed") else 0, todo.get("title", ""))

    def _parse_due_from_row(self, todo):
        return None

    def create_todo(self, **kwargs):
        todo = {"id": "todo-new", "completed": False, "due_at": None, "source_type": "manual", **kwargs}
        self.created.append(todo)
        return todo


def make_service(tmp_path, source=None):
    source = source or FakeLinearSource()
    service = LinearService(source, LinearMirror(tmp_path / "mirror.json"))
    assert service.worker.run_once() is True
    return service


@contextmanager
def running_overlay(tmp_path, linear_service):
    from todo_app.overlay import server as overlay_server
    from todo_app.todo_categories import TodoCategoryRegistry

    manager = FakeTodoManager()
    with patch.object(overlay_server, "TodoManager", lambda: manager), \
         patch.object(overlay_server, "load_or_create_access_key", lambda: ACCESS_KEY), \
         patch.object(overlay_server, "TodoCategoryRegistry", lambda: TodoCategoryRegistry(state_root=tmp_path)), \
         patch.object(overlay_server, "get_calendar_users", lambda: []), \
         patch.object(overlay_server, "get_default_calendar_user", lambda: None), \
         patch.object(overlay_server, "CALENDAR_CACHE_PATH", tmp_path / "no-calendar.json"), \
         patch.object(overlay_server, "build_reminder_summary", lambda *_: None):
        server = overlay_server.create_server(host="127.0.0.1", port=0, linear_service=linear_service)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield Client(server.server_address[1]), manager
        finally:
            server.shutdown()
            server.server_close()


class Client:
    def __init__(self, port):
        self.port = port

    def request(self, method, path, body=None, headers=None, key=ACCESS_KEY):
        """Send the access key like the app does; pass key=None to leave it out."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        payload = json.dumps(body).encode() if body is not None else None
        all_headers = {"Content-Type": "application/json"} if payload is not None else {}
        if key is not None:
            all_headers[ACCESS_KEY_HEADER] = key
        all_headers.update(headers or {})
        connection.request(method, path, body=payload, headers=all_headers)
        response = connection.getresponse()
        data = json.loads(response.read() or b"{}")
        connection.close()
        return response.status, data

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)


def linear_cards(todos):
    return [todo for todo in todos if todo.get("source_type") == "linear"]


def utc_now():
    return datetime.now(timezone.utc)
