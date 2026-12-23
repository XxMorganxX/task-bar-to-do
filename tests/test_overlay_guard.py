"""Every overlay API route needs the access key and refuses other websites."""

import http.client

import pytest

from linear_overlay_helpers import ACCESS_KEY, running_overlay
from todo_app.overlay import server as overlay_server
from todo_app.overlay.access_key import ACCESS_KEY_HEADER

FOREIGN = [{"Origin": "https://evil.example"}, {"Host": "rebind.example:8421"}]
ROUTES = [
    ("GET", "/api/health"), ("GET", "/api/config"), ("GET", "/api/todos"),
    ("GET", "/api/todos/summary"), ("GET", "/api/todos/categories"), ("GET", "/api/todos/todo-1/chain"),
    ("GET", "/api/linear/status"), ("GET", "/api/linear/notifications"),
    ("POST", "/api/todos"), ("POST", "/api/todos/categories"), ("POST", "/api/todos/todo-1/complete"),
    ("POST", "/api/todos/todo-1/reopen"), ("POST", "/api/todos/todo-1/calendar"),
    ("POST", "/api/todos/todo-1/invite"), ("POST", "/api/todos/todo-1/advance"),
    ("POST", "/api/linear/notifications/seen"),
    ("PATCH", "/api/todos/todo-1"), ("PATCH", "/api/linear/issues/issue-1"),
    ("DELETE", "/api/todos/todo-1"), ("DELETE", "/api/todos/categories?name=x"),
]


@pytest.mark.parametrize("key", [None, "", "wrong", "wröng"])
@pytest.mark.parametrize("method, path", ROUTES)
def test_requests_without_the_right_key_are_refused(tmp_path, method, path, key):
    with running_overlay(tmp_path, None) as (client, manager):
        status, body = client.request(method, path, body={"title": "planted"}, key=key)
    assert status == 401 and body == {"success": False, "error": overlay_server.ERROR_KEY_REQUIRED}
    assert manager.created == []


@pytest.mark.parametrize("headers", FOREIGN)
@pytest.mark.parametrize("method, path", ROUTES)
def test_foreign_requests_are_refused_even_with_the_key(tmp_path, method, path, headers):
    with running_overlay(tmp_path, None) as (client, manager):
        status, body = client.request(method, path, body={"title": "planted"}, headers=headers)
    assert status == 403 and body == {"success": False, "error": overlay_server.ERROR_FOREIGN_REQUEST}
    assert manager.created == []


def test_simple_cross_site_post_creates_nothing(tmp_path):
    """text/plain needs no preflight, so CORS alone would not stop this one."""
    headers = {"Origin": "https://evil.example", "Content-Type": "text/plain"}
    with running_overlay(tmp_path, None) as (client, manager):
        status, _ = client.request("POST", "/api/todos", body={"title": "planted"}, headers=headers, key=None)
    assert status == 403 and manager.created == []


@pytest.mark.parametrize("prefix", ["//", "/api//", "http://127.0.0.1//", "http://127.0.0.1////"])
def test_extra_slashes_do_not_skip_the_key(tmp_path, prefix):
    path = prefix + ("todos/todo-1/chain" if prefix.startswith("/api") else "api/todos/todo-1/chain")
    with running_overlay(tmp_path, None) as (client, _):
        status, _ = client.get(path, key=None)
    assert status == 401


@pytest.mark.parametrize("origin", [None, "null", "http://127.0.0.1:{port}", "http://localhost:{port}"])
def test_own_callers_with_the_key_can_create(tmp_path, origin):
    with running_overlay(tmp_path, None) as (client, manager):
        headers = {"Origin": origin.format(port=client.port)} if origin else {}
        status, _ = client.request("POST", "/api/todos", body={"title": "Note"}, headers=headers)
    assert status == 201 and len(manager.created) == 1


@pytest.mark.parametrize("origin, allowed", [("https://evil.example", None), ("null", "null")])
def test_preflight_names_only_allowed_origins(tmp_path, origin, allowed):
    with running_overlay(tmp_path, None) as (client, _):
        connection = http.client.HTTPConnection("127.0.0.1", client.port, timeout=5)
        connection.request("OPTIONS", "/api/todos/todo-1", headers={"Origin": origin})
        response = connection.getresponse()
        response.read()
    assert response.getheader("Access-Control-Allow-Origin") == allowed
    assert (response.getheader("Access-Control-Allow-Methods") is None) == (allowed is None)


@pytest.mark.parametrize("path", ["/", "/app.js"])
def test_page_files_load_without_the_key_and_do_not_contain_it(tmp_path, path):
    with running_overlay(tmp_path, None) as (client, _):
        connection = http.client.HTTPConnection("127.0.0.1", client.port, timeout=5)
        connection.request("GET", path)
        response = connection.getresponse()
        page = response.read().decode()
    assert response.status == 200 and ACCESS_KEY not in page


@pytest.mark.parametrize("host", ["0.0.0.0", "", "192.168.1.20"])
def test_server_refuses_to_listen_beyond_this_machine(host):
    with pytest.raises(ValueError, match="only listens on this machine"):
        overlay_server.create_server(host=host, port=0, linear_service=None)


def test_page_script_sends_the_header_the_server_checks():
    assert f'"{ACCESS_KEY_HEADER}": accessKey' in (overlay_server.STATIC_DIR / "app.js").read_text(encoding="utf-8")
