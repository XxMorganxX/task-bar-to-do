"""The shared HTTP endpoint: one server process that every MCP client connects to."""

import asyncio
import socket
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastmcp import Client  # noqa: E402
from fastmcp.client.transports import StreamableHttpTransport  # noqa: E402

from test_todo_mcp_service import FakeTodoManager  # noqa: E402
from todo_app.mcp_server import config, http_transport  # noqa: E402
from todo_app.mcp_server.http_transport import McpHttpServer  # noqa: E402
from todo_app.mcp_server.server import TodoService  # noqa: E402
from todo_app.overlay.access_key import ACCESS_KEY_HEADER  # noqa: E402
from todo_app.todo_categories import TodoCategoryRegistry  # noqa: E402

READY_TIMEOUT_SECONDS = 15

INITIALIZE_REQUEST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
ACCESS_KEY = "test-access-key"
HEADERS_WITHOUT_KEY = {"Accept": "application/json, text/event-stream"}
MCP_HEADERS = {**HEADERS_WITHOUT_KEY, ACCESS_KEY_HEADER: ACCESS_KEY}


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(http_transport, "load_or_create_access_key", lambda: ACCESS_KEY)
    manager = FakeTodoManager()
    registry = TodoCategoryRegistry(state_root=tmp_path)
    service = TodoService(todo_manager=manager, category_registry=registry)
    server = McpHttpServer(port=_free_port(), service=service)
    server.start()
    assert server.wait_until_ready(timeout=READY_TIMEOUT_SECONDS)
    yield server, manager, registry
    server.stop()


def _valid_todo():
    return {
        "title": "Ship it",
        "description": "Enough detail to make this actionable a week from now.",
    }


def _client(url):
    return Client(StreamableHttpTransport(url, headers={ACCESS_KEY_HEADER: ACCESS_KEY}))


async def _tool_names(url):
    async with _client(url) as client:
        return {tool.name for tool in await client.list_tools()}


async def _offered_categories(url):
    async with _client(url) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        return tools["create_todo"].inputSchema["properties"]["category"].get("enum", [])


async def _call(url, name, arguments=None):
    async with _client(url) as client:
        return (await client.call_tool(name, arguments or {})).data


# --- serving -------------------------------------------------------------------------


def test_serves_the_todo_tools_over_http(endpoint):
    server, _, _ = endpoint

    assert asyncio.run(_tool_names(server.url)) == {"create_todo", "list_todos", "list_categories"}


def test_a_todo_created_over_http_is_attributed_to_claude_code(endpoint):
    server, manager, _ = endpoint

    result = asyncio.run(_call(server.url, "create_todo", _valid_todo()))

    assert result["success"] is True
    assert manager.created[0]["title"] == "Ship it"
    assert manager.created[0]["source_type"] == config.SOURCE_TYPE


def test_separate_clients_share_one_server(endpoint):
    server, manager, _ = endpoint

    async def two_clients():
        return await asyncio.gather(
            _call(server.url, "create_todo", {**_valid_todo(), "title": "From one session"}),
            _call(server.url, "create_todo", {**_valid_todo(), "title": "From another session"}),
        )

    results = asyncio.run(two_clients())

    assert [result["success"] for result in results] == [True, True]
    assert {todo["title"] for todo in manager.created} == {"From one session", "From another session"}


def test_serves_a_client_it_has_never_seen_initialize(endpoint):
    """No per-client session lives on the server. After a restart, the sessions that were
    connected to the old process send their next request to a server that has never heard
    of them, and it must simply answer."""
    server, _, _ = endpoint

    response = httpx.post(
        server.url, json={"jsonrpc": "2.0", "id": 7, "method": "tools/list"}, headers=MCP_HEADERS
    )

    assert response.status_code == 200
    assert "create_todo" in {tool["name"] for tool in response.json()["result"]["tools"]}


# --- categories stay current on a long-lived server -----------------------------------


def test_a_category_added_after_startup_is_offered_to_the_next_client(endpoint):
    server, _, registry = endpoint
    assert "Defined Later" not in asyncio.run(_offered_categories(server.url))

    registry.register("Alice", "Defined Later")

    assert "Defined Later" in asyncio.run(_offered_categories(server.url))


# --- only loopback MCP clients may talk to it ------------------------------------------


def test_refuses_a_request_addressed_to_another_host(endpoint):
    """A web page that rebinds its own hostname to 127.0.0.1 still sends its own Host."""
    server, _, _ = endpoint

    response = httpx.post(
        server.url, json=INITIALIZE_REQUEST, headers={**MCP_HEADERS, "Host": "evil.example"}
    )

    assert response.status_code == 403


def test_refuses_a_request_made_by_a_web_page(endpoint):
    server, _, _ = endpoint

    response = httpx.post(
        server.url, json=INITIALIZE_REQUEST, headers={**MCP_HEADERS, "Origin": "https://evil.example"}
    )

    assert response.status_code == 403


def test_accepts_the_same_request_from_a_local_client(endpoint):
    server, _, _ = endpoint

    response = httpx.post(server.url, json=INITIALIZE_REQUEST, headers=MCP_HEADERS)

    assert response.status_code == 200


# --- and only with the access key ------------------------------------------------------


@pytest.mark.parametrize("key", [None, "", "wrong"])
@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_refuses_a_local_client_without_the_right_key(endpoint, method, key):
    server, _, _ = endpoint
    headers = HEADERS_WITHOUT_KEY if key is None else {**HEADERS_WITHOUT_KEY, ACCESS_KEY_HEADER: key}

    response = httpx.request(method, server.url, json=INITIALIZE_REQUEST, headers=headers)

    assert response.status_code == 401
    assert response.text == config.ERROR_HTTP_KEY_REQUIRED


def test_a_tool_call_without_the_key_creates_nothing(endpoint):
    server, manager, _ = endpoint
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "create_todo", "arguments": _valid_todo()}}

    response = httpx.post(server.url, json=call, headers=HEADERS_WITHOUT_KEY)

    assert response.status_code == 401
    assert manager.created == []


def test_an_unusable_key_file_leaves_the_endpoint_off(tmp_path, monkeypatch):
    def unusable():
        raise RuntimeError("empty key file")

    monkeypatch.setattr(http_transport, "load_or_create_access_key", unusable)
    service = TodoService(todo_manager=FakeTodoManager(), category_registry=TodoCategoryRegistry(state_root=tmp_path))
    server = McpHttpServer(port=_free_port(), service=service)

    server.start()

    assert server.wait_until_ready(timeout=READY_TIMEOUT_SECONDS) is False
    server.stop()


# --- failing to start never takes the host process down --------------------------------


def test_a_busy_port_leaves_the_endpoint_off_without_raising(tmp_path):
    service = TodoService(
        todo_manager=FakeTodoManager(),
        category_registry=TodoCategoryRegistry(state_root=tmp_path),
    )
    with socket.socket() as occupant:
        occupant.bind(("127.0.0.1", 0))
        occupant.listen()
        server = McpHttpServer(port=occupant.getsockname()[1], service=service)

        server.start()

        assert server.wait_until_ready(timeout=3) is False
        server.stop()


def test_port_zero_turns_the_endpoint_off():
    server = McpHttpServer(port=0)

    server.start()

    assert server.wait_until_ready(timeout=0.2) is False
