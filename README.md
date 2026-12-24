# task-bar-to-do

A macOS todo app with three front ends over one Supabase table:

- **Menu bar app**: a native status-bar icon that toggles a floating todo panel.
- **Browser overlay**: the same UI and a JSON API on `http://127.0.0.1:8421`, served by the menu bar app.
- **MCP server**: an [MCP](https://modelcontextprotocol.io) server so Claude Code (or any MCP client) can list todos and file new ones. The menu bar app serves it on `http://127.0.0.1:8422/mcp`; it also runs standalone over stdio.

Optional extras: mirror todos into an Obsidian vault as notes, enrich those notes with
AI-extracted people/projects and related-todo links, and link a todo to a Google Calendar event.

It started life inside a private home-assistant project and was split out on its own; see
[tasks/](tasks/) for how that went.

## Requirements

- macOS (the menu bar app uses AppKit/WebKit via PyObjC; the overlay and MCP server are plain Python)
- Python 3.13
- A [Supabase](https://supabase.com) project

## Setup

```bash
git clone https://github.com/XxMorganxX/task-bar-to-do.git && cd task-bar-to-do
python3.13 -m venv venv
./venv/bin/pip install -r requirements.txt -e .
cp .env.example .env          # fill in SUPABASE_URL, SUPABASE_KEY, TODO_USER
./todo test                   # run the test suite
```

Create the tables: open the Supabase SQL Editor and run [`supabase/schema.sql`](supabase/schema.sql).

> `SUPABASE_KEY` grants read/write access to every row in `todos`. Keep `.env` local; it is gitignored.

Keep the clone out of iCloud-synced folders (Desktop, Documents): iCloud can evict files from
them, which breaks a venv in confusing ways.

## Run

```bash
./todo install     # install + start a per-user launchd agent (starts at login, restarts on crash)
./todo show        # toggle the floating panel
./todo open        # open the browser overlay
./todo status | logs | restart | stop | uninstall
```

`install` renders [`launchd/todo-app.plist.template`](launchd/) into
`~/Library/LaunchAgents/<label>.plist` (label: `TODO_LAUNCHD_LABEL`, default `local.todo-app`).
Logs go to `~/Library/Logs/todo-app/menubar.log`.

To run without launchd: `./venv/bin/python -m todo_app.menubar --show`, or just the web
server: `./venv/bin/python -m todo_app.overlay`.

### Access key

The API (port 8421) and the MCP endpoint (port 8422) listen only on this Mac, refuse requests
from other websites, and require a private key on every request. The key is generated on first run and kept in
`state/overlay_access_key`, readable only by your macOS user and gitignored.

- The menu bar panel gets the key automatically.
- In a browser, open the page once with `./todo open` or from the menu bar. That browser then
  remembers the key; the plain address in a new browser shows an "access key" message instead.
- Claude Code gets it from the `headersHelper` command [below](#claude-code-mcp). For another MCP
  client, set the `X-Todo-Key` header in its config.
- Scripts can send the header themselves:

  ```bash
  curl -H @<(./venv/bin/python -m todo_app.overlay.access_key) http://127.0.0.1:8421/api/health
  ```

To replace the key, delete the file, run `./todo restart`, then `./todo open`.

### Claude Code (MCP)

With the menu bar app running, point Claude Code at the endpoint it serves. Every session
shares that one process. The endpoint needs the same [access key](#access-key) as the API;
the `headersHelper` command fetches it each time Claude Code connects:

```bash
claude mcp add-json -s user todos "{\"type\":\"http\",\"url\":\"http://127.0.0.1:8422/mcp\",\"headersHelper\":\"$PWD/venv/bin/python -m todo_app.overlay.access_key --json\"}"
```

Without the menu bar app, use stdio instead. Claude Code then starts a server process of its
own for each open session (about 115 MB each) and keeps it until the session closes:

```bash
claude mcp add todos -s user -- "$PWD/venv/bin/python" -m todo_app.mcp_server
```

Tools: `create_todo`, `list_todos`, `list_categories`. The server can read and create but never
complete or delete. Details: [todo_app/mcp_server/README.md](todo_app/mcp_server/README.md).

## Configuration

Everything is in `.env` (see [`.env.example`](.env.example)) and read in one place,
[`todo_app/settings.py`](todo_app/settings.py).

| Feature | How to enable |
|---|---|
| Obsidian export | `OBSIDIAN_EXPORT_ENABLED=true`, `OBSIDIAN_VAULT_PATH=/path/to/vault` |
| AI note enrichment | `TODO_GRAPH_ENRICHMENT_ENABLED=true` + `OPENAI_API_KEY` |
| Google Calendar linking | `cp calendars.example.json calendars.json`, list your calendars, and put a service-account JSON at `creds/google-service-account.json` (share each calendar with the service account). Inviting attendees needs user OAuth: `creds/google_creds_<user>.json`. |
| Linear mirror | `LINEAR_SYNC_ENABLED=true` + `LINEAR_API_KEY`. Off by default. See [Linear](#linear) below. |

`calendars.json`, `creds/` and `state/` are gitignored. They hold personal data.

### Linear

The panel can mirror your Linear issues as cards, next to your own todos, and show your
Linear inbox behind a bell. It is **off by default**. With the switch off or no key set,
nothing starts: no sync thread, no Linear strip, no bell, and the panel looks as it always did.

To turn it on:

1. In Linear, open Settings → Security & access → Personal API keys and create a key.
   Give it **read and write** access, no admin. Write access is only needed for the quick
   edits below; the app sends exactly one mutation (`issueUpdate`), so a broader key still
   can't do more through it.
2. In `.env`, set `LINEAR_SYNC_ENABLED=true` and `LINEAR_API_KEY=<the key>`.
3. Restart the app (`./todo restart`), then run `./todo linear-check`. It fetches everything
   from Linear, compares it with the local mirror and prints any drift (exit 0 = in sync).

How it works: the menu bar process polls Linear every 30 s for issues changed since the
last sync (archived and trashed issues included, so they disappear), and runs a full
reconcile every 10 minutes. It also syncs on wake and when the panel opens. Issues are
kept in a local file under `state/linear/` (gitignored), never in Supabase, so the MCP
tools, the Obsidian export and the briefing digests don't see them. New inbox items show
in the bell, as a count on the menu bar item, and as a macOS banner (outside the
briefing quiet hours). Marking them seen is local and doesn't touch Linear.

By default the panel shows issues assigned to you or unassigned, in Triage, Todo or In
Progress, grouped by due date (a Time | Team switch groups them by team). A Backlog toggle
adds backlog issues; closed ones stay in the Completed view for 14 days. Tunables live in
[`todo_app/linear/config.py`](todo_app/linear/config.py).

**Edits from the panel.** Only these, all through Linear's `issueUpdate`: complete (with
Undo), change state (that team's own states, which covers moving in or out of backlog),
set or clear the due date, set priority, rename, and assign to yourself or unassign.
Descriptions, comments, labels, creating and deleting stay in Linear ("Open ↗"). The
overlay server checks every edit against that allowlist and against the issue's team,
only accepts it with the app's [access key](#access-key), and writes an audit line to the app log. Quick-add todos never go to
Linear.

### The `briefing_announcements` table

After every change, the app queues "todo digest" rows (what's due, what's overdue) into
`briefing_announcements` for a voice assistant or chat bot to deliver. Nothing in this repo
reads them; the table only has to exist.

## Layout

| Path | What |
|---|---|
| `todo_app/settings.py` | All paths, ports, identity, calendars; loads `.env` |
| `todo_app/todo_manager.py` | Supabase-backed todo core: CRUD, date parsing, caches, briefing digests |
| `todo_app/todo_categories.py` | User-defined categories (`state/todos/categories/`) |
| `todo_app/overlay/` | HTTP server, JSON API and web UI |
| `todo_app/menubar/` | Menu bar app; embeds the overlay server and the MCP HTTP endpoint |
| `todo_app/mcp_server/` | MCP server: the tools, plus the stdio and HTTP transports |
| `todo_app/linear/` | Linear mirror: API source (behind an interface), mapping to cards, local mirror, sync worker, inbox notifications, `linear-check` |
| `todo_app/reminders/` | Read-only reminder-schedule summary shown in the UI |
| `todo_app/obsidian/`, `todo_app/todo_graph/` | Obsidian export and AI enrichment |
| `todo_app/calendar_client.py` | Google Calendar client |
| `supabase/schema.sql` | Database schema |
| `launchd/` | launchd plist and registry-manifest templates used by `./todo install` |

## Development

```bash
./todo test        # or: ./venv/bin/python -m pytest -q
```

Tests don't touch the network or Supabase.

## License

[MIT](LICENSE)
