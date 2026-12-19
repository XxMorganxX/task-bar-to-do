# Shared HTTP MCP endpoint

## Goal

Stop every Claude Code session from spawning its own copy of the todo MCP server.

Measured on 2026-11-22: each stdio server has a 115 MB memory footprint, and a session
keeps its copy for as long as it stays open. With 17 sessions open that was 2.0 GB for a
server that is idle almost all the time.

## Approach

The menu bar app is already an always-on process that serves the overlay and its API. It
now also serves the MCP tools over streamable HTTP on a second loopback port. Clients
connect to one shared endpoint instead of spawning a process each.

- `todo_app/mcp_server/http_transport.py` builds the HTTP app and runs it in a background
  thread (`McpHttpServer`).
- `todo_app/menubar/app.py` starts it at launch and stops it on quit.
- `python -m todo_app.mcp_server` is unchanged: stdio, on demand, no daemon. The same
  entry point takes `--http` to run the endpoint standalone, without the menu bar app.

## Decisions

- **Host it inside the menu bar process, not a second launchd agent.** The repo's existing
  pattern is one process serving the panel, the overlay and the API. A second agent would
  cost another 115 MB process, a second plist, a second registry manifest and more install
  script, to isolate a server that is a thin layer over the same `TodoManager` the overlay
  already uses. Cost: the endpoint is down whenever the menu bar app is not running.
  Rejected alternative recorded here so it can be revisited if that coupling hurts.
- **A second port, not a route on the overlay port.** The overlay is a stdlib
  `ThreadingHTTPServer`; the MCP transport is an ASGI app. Bridging the two would mean
  rewriting the overlay server. A second listener is the smaller change.
- **Stateless HTTP with JSON responses.** No per-client session lives on the server, so a
  menu bar restart does not strand the Claude sessions connected to it.
- **Stdio stays, and stays the default.** Other MCP clients and anyone not running the menu
  bar app keep the on-demand mode. The transport is chosen at the one entry point.
- **Loopback only, plus a Host and Origin check.** There is no auth, same as the overlay
  API. The check rejects requests whose `Host` is not the loopback address the server is
  bound to, and any request that carries a browser `Origin`, which blocks DNS-rebinding
  and cross-site requests from a web page. MCP clients send neither.
- **On by default, port 8422, `TODO_MCP_HTTP_PORT=0` turns it off.** Lives in
  `todo_app/settings.py` next to `TODO_OVERLAY_PORT`.
- **Failure to start must not take the menu bar app down.** A busy port or an import error
  is logged and the app carries on without the endpoint.
- **`logging.basicConfig` moves from import time into the stdio `main()`.** Importing the
  server module from the menu bar process must not reconfigure that process's logging.

## Progress log

- 2026-11-22: Investigated. FastMCP 2.14.3 supports `http_app(stateless_http=True,
  json_response=True)`; uvicorn 0.54 is already in the venv as a FastMCP dependency.
  FastMCP's `http_app` does not expose the MCP SDK's DNS-rebinding settings, so the Host
  and Origin check is a small ASGI middleware of our own.

- 2026-11-22: Tests first (`tests/test_todo_mcp_http.py`), failing because the transport
  module did not exist; then the implementation. 10 new tests, 149 in the full suite, all
  passing.
- 2026-11-22: Found while implementing: the `category` choices in `create_todo`'s schema
  were a snapshot taken once at server start. That was fine for stdio, where a server
  lives exactly as long as its session, but a shared server would have handed every new
  session the list from when the menu bar app last started. The choices are now filled in
  per tool listing by a FastMCP middleware (`_OfferCurrentCategories`), which also removes
  the old reach into FastMCP's private tool manager. Covered by
  `test_a_category_added_after_startup_is_offered_to_the_next_client`.
- 2026-11-22: Dropped the restart test that reused one live client across two server
  instances: it tested the client library's reconnect behaviour as much as ours. Replaced
  with a request from a client the server has never seen `initialize` from, which is what
  statelessness actually promises.
- 2026-11-22: Verified live. Restarted the launchd agent: it listens on 8421 and 8422, a
  real MCP client lists and calls the tools on 8422, a foreign `Host` gets 403, and the
  overlay is unaffected. Menu bar process footprint 143 MB (148 MB before, without the
  endpoint). stdio still works through the real entry point.
- 2026-11-22: Claude Code switched to the endpoint at user scope
  (`claude mcp add --transport http -s user homeassist-todos http://127.0.0.1:8422/mcp`).
  A fresh Claude process connects and spawns no todo server process.

## Changed files

- `todo_app/mcp_server/http_transport.py` (new): `LoopbackOnly`, `McpHttpServer`.
- `todo_app/mcp_server/server.py`: categories per listing; `logging.basicConfig` into `main()`.
- `todo_app/mcp_server/__main__.py`: `--http`.
- `todo_app/mcp_server/config.py`, `todo_app/settings.py`: path, port, messages.
- `todo_app/menubar/app.py`: start and stop the endpoint with the app.
- `tests/test_todo_mcp_http.py` (new).
- Docs: both READMEs, `.env.example`, `launchd/` templates, and the installed registry manifest.

## Open questions

None.

## Out of scope

- Auth on the endpoint.
- Trimming the server's import weight (supabase pulls in modules this server never uses).
- Moving the overlay server to ASGI.
