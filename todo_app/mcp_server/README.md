# todo_app.mcp_server

Local MCP server that lets Claude Code (or any MCP client) file and read todos.

Todos created here land in the same Supabase table the overlay and menu bar app use.

This server:

- exposes **only** todo tools
- is **read + create only** — it cannot complete or delete todos
- serves the same tools over two transports (below)

## Transports

| | Shared HTTP | stdio |
|---|---|---|
| Who runs the server | The menu bar app, in a background thread | The client, on demand |
| Processes | One, shared by every client | One per client session, kept until the session closes |
| Needs the menu bar app | Yes | No |
| Address | `http://127.0.0.1:8422/mcp` | `python -m todo_app.mcp_server` |

**Why HTTP exists.** A stdio server costs about 115 MB of memory, and a client keeps its copy
for as long as the session stays open. With many Claude Code sessions open at once that adds
up to gigabytes for a server that is idle almost all the time. The HTTP endpoint is one
process, and it lives inside one that is already running.

**The HTTP endpoint** (`http_transport.py`):

- Starts with the menu bar app. `TODO_MCP_HTTP_PORT` sets the port (default 8422); `0` turns
  it off. To run it without the menu bar app: `python -m todo_app.mcp_server --http`.
- Is stateless: it keeps no per-client session, so restarting the menu bar app does not
  strand the sessions connected to it.
- Requires the same access key as the overlay API, in the `X-Todo-Key` header. It also binds to
  loopback and refuses any request whose `Host` is not its own loopback address or that carries
  a foreign `Origin`, so a web page in your browser cannot reach it.
- Is best-effort for its host. If the port is taken or the server fails to start, the menu
  bar app logs it and carries on without the endpoint.

## Tools

| Tool | Purpose |
|---|---|
| `create_todo` | File a todo. Requires a concise `title` and a detailed `description`. |
| `list_todos` | Read existing todos — check for duplicates, see what's due or overdue. |
| `list_categories` | The live list of categories available for filing. |

### Required shape of a todo

- **`title`** — concise, scannable label. Max 80 characters (`MAX_TITLE_LENGTH`).
- **`description`** — the detail that makes the todo actionable later, with no memory of the
  session that created it. Minimum 30 characters (`MIN_DESCRIPTION_LENGTH`).
- **`category`** — optional, and must already exist. Agents cannot invent categories: an
  unknown value is rejected with an error naming the valid choices. Omitting it produces an
  uncategorized todo, exactly like the overlay's default.
- **`due_at`** — optional. ISO 8601 or natural language ("tomorrow 5pm").

## Categories

Categories are owned by the app, not by this server. The list is the union of:

1. categories registered via the overlay (`POST /api/todos/categories`), including ones with
   no todos yet, and
2. groups already in use on existing todos.

Both are surfaced by `todo_app/todo_categories.py`, the single source of
truth, which persists to `state/todos/categories/<user>.json`.

To add a category, create it in the todo overlay UI. This server deliberately has no tool
for creating one.

**Removed categories.** Removing a folder in the overlay is visual only — it stops being
offered for new todos here and in the UI, but todos already filed under it keep their group
untouched and keep displaying it. Removed names are stored in the `hidden` list of the state
file and are excluded from `list_categories`, so `create_todo` refuses them. Re-creating a
category with the same name in the UI restores it.

**Schema caching caveat:** MCP clients cache tool schemas, so `create_todo`'s `category`
enum is a snapshot from when the client listed the tools, at session start. The server
builds it fresh for each listing, not once at its own start, so a long-lived HTTP server
still gives every new session the current list. Validation at call time runs against the
*live* registry, so a category added mid-session is still accepted; it joins the enum next
session. `list_categories` always returns the current truth.

## Attribution

Todos are stamped `source_type: "claude_code"` with `source_metadata.created_via:
"claude_code_mcp"`, which:

- distinguishes them from overlay-created (`manual`) todos everywhere
- gives them their own cache file, `state/todos/<user>/claude_code_todos.json`
- includes them in the queued briefing digests via `TodoManager.TODO_BRIEFING_SOURCE_TYPES`

## Installation

Registered at user scope, so every Claude Code session on this machine can file todos
(the server name is up to you; tools appear as `mcp__<name>__create_todo` etc.).

Shared HTTP, with the menu bar app running (run from the repo root). Claude Code runs the
`headersHelper` command on each connection to get the access key, so replacing the key needs no
re-registration:

```bash
claude mcp add-json -s user todos "{\"type\":\"http\",\"url\":\"http://127.0.0.1:8422/mcp\",\"headersHelper\":\"$PWD/venv/bin/python -m todo_app.overlay.access_key --json\"}"
```

stdio, with no menu bar app needed:

```bash
claude mcp add todos -s user \
  -- /path/to/to-do_app/venv/bin/python -m todo_app.mcp_server
```

No `PYTHONPATH` needed for stdio: `todo_app` is installed into the venv (`pip install -e .`),
so it imports from whatever working directory Claude Code starts the session in.

Verify with `claude mcp get todos`; remove with `claude mcp remove todos -s user`.

## Configuration

`config.py` holds every tuneable value and every model-facing string (tool descriptions,
parameter descriptions, error messages). Nothing in `server.py` defines them inline, so the
server's behavior is auditable from one file.

## A note on stdout

On stdio transport, stdout **is** the JSON-RPC stream. A stray print from any
dependency would corrupt it, so `server.py` redirects stdout to
stderr around imports and every tool call, handing the transport the real stdout only when
it starts. Any new code path here must not print to stdout.

Over HTTP, stdout is not the protocol stream, so the redirect is harmless there and nothing
depends on it.

## Tests

```bash
./venv/bin/python -m pytest tests/test_todo_mcp_service.py tests/test_todo_mcp_http.py \
  tests/test_todo_categories.py -q
```

`test_todo_mcp_http.py` starts the real HTTP server on a free loopback port with a fake
todo store behind it, and talks to it with a real MCP client.
