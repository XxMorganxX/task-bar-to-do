# Linear in the todo app (mirror, quick edits, notifications)

Status: **built, off by default; waiting on a Linear API key for Phase 0** (2026-12-19)

## Goal

Every Linear issue in scope shows up in the todo app as one card, and the card always
matches Linear. When something happens in Linear that I'd want to know about (assigned,
mentioned, commented, due, status change), the todo app tells me.

Two hard constraints:

1. **Mostly read, a few quick edits.** The app mirrors Linear and adds only the handful of
   edits worth doing from a sticky-note panel: complete, change state (incl. in/out of
   backlog), set or clear the due date, set priority, rename, assign to me. No
   descriptions, comments, deletes or new issues. Anything else is "Open in Linear".
   (Changed 2026-12-19 at my request; was fully read-only. See D5.)
2. **Sticky notes stay sticky notes.** The quick-add flow (title, maybe a date, maybe a
   category, enter) doesn't change at all. No team picker, no required fields, no Linear
   round-trip on create. Local todos and Linear cards live side by side.

## What's there today (the precedent)

The app already shows one external, read-only source: **Google Calendar events**.

- Calendar todos carry `source_type = "calendar"`. The overlay merges them in from a cache
  file (`_load_cached_calendar_todos` in `todo_app/overlay/server.py`).
- `_decorate_todo` marks them `readonly` and switches off edit, complete, delete and the
  rest. `_ensure_mutable` refuses writes to them on the API side.
- The UI puts them in a reserved group (`__calendar__`) that user categories can't take.

Linear follows the same pattern: an external source that's **merged at read time, in its
own reserved groups, and shut off from the local-todo actions**. Most of that plumbing
exists already. It just needs generalising from "is calendar" to "is external". The one
addition is a narrow write path for the D5 quick edits.

## Linear workspace, as of 2026-12-19

Checked through the Linear MCP:

- One workspace, 4 teams: a private personal team, a work team shared with
  collaborators, an agent-managed team with custom states (mostly agent-proposed
  candidates), and a club team.
- One formal project (in the work team). So "projects" in practice means **teams**, with the project
  shown as a chip where an issue has one.
- 250+ issues. About 30 are active (Todo / In Progress), 17 of them assigned to me or
  unassigned. About 100 are backlog, mostly the agent team's "Candidate" / "Proposed". About 100
  are done or canceled. 78 are sub-issues. 49 have due dates (Linear due dates are dates,
  not times).
- The inbox is busy: mostly comment notifications on work-team issues, plus "issue due".

That size settles it: mirror everything, but **show** only a filtered slice by default,
or the sticky-note list drowns.

## Approach

One new feature package, `todo_app/linear/`, running inside the menu bar process (same
pattern as the shared MCP endpoint):

```
Linear GraphQL API
      │  (poll every 30 s: issues changed since cursor + inbox; full reconcile every 10 min)
      ▼
LinearSource (interface) ── LinearGraphQLSource (API key)
      │
      ▼
LinearSyncWorker (background thread in the menu bar app)
      │ writes
      ▼
LinearMirror (local file: state/linear/mirror.json)   ← exact 1:1 copy of in-scope issues
      │ reads                              │ diffs inbox
      ▼                                    ▼
overlay /api/todos merges cards      NotificationCenter → in-app inbox + menu bar badge
(reserved groups, D5 quick edits ──► PATCH route ──► LinearSource.update_issue)
                                     + macOS banner (NotificationSink)
```

### Components

| Component | Responsibility | Notes |
|---|---|---|
| `linear/config.py` | All tunables and display scope | Single source of truth (poll interval, reconcile interval, which states, which assignees, which notification types, completed-retention days). |
| `linear/interface.py` | `LinearSource` contract: `fetch_changed_issues(since)`, `fetch_all_issue_ids()`, `fetch_inbox(since)`, `viewer()` | The provider boundary. Callers never see GraphQL. |
| `linear/graphql_source.py` | API-key implementation over HTTPS | One GraphQL request per tick (issues + inbox as two root fields). Reads rate-limit headers and backs off. Uses stdlib or the `httpx` that `supabase` already pulls in, so no new dependency. |
| `linear/mapping.py` | Linear issue → todo-card dict | Pure function, no I/O. Most of the tests live here. |
| `linear/mirror.py` | Local store: issues by Linear id, sync cursor, last reconcile, inbox, seen-state | JSON with atomic write (temp file + rename). Thread-safe reads. |
| `linear/sync.py` | `LinearSyncWorker`: start, stop, `sync_now()`, status | Incremental tick, periodic full reconcile, backoff, health status for the UI. |
| `linear/notifications.py` | Inbox diff → new notifications; `NotificationSink` contract plus implementations | Sinks: in-app (always on), macOS banner (see risk below). |
| `overlay/server.py` | Merge Linear cards into `/api/todos`; new `/api/linear/*` routes | Read routes, plus one route that updates **local** seen-state only. |
| `overlay/static/app.js` | Linear groups, card chips, inbox bell, freshness line | Render Linear text as text, never as HTML. |
| `menubar/app.py` | Start/stop the worker; badge on the status item; sync on wake and on panel open | Worker failure must never take the app down. |

### Why it's split this way

- **Provider boundary at `LinearSource`.** Linear is an external service, so it gets a
  contract. A webhook-fed source, an MCP-backed source, or a fake for tests all slot in
  without touching the mirror, overlay or UI.
- **The mirror is local, not in Supabase.** See decision D2. The `todos` table, the MCP
  server, the Obsidian export, AI enrichment and the briefing digests don't see Linear at
  all. Linear stays out of them by construction, not by filters in five places.
- **Mapping is a pure function.** It's where the subtle rules live (state → completed,
  date-only due dates, sub-issues, groups). Pure means cheap, exhaustive tests.

## Decisions

**D1. Poll the Linear API with an API key, not webhooks, not MCP.**
- An incremental poll every 30 s is near real time for a panel that already refreshes
  every 30 s (`refresh_interval_seconds` in `/api/config`). It costs about 120 requests an
  hour, a small fraction of Linear's hourly API budget.
- *Rejected: webhooks.* They need a public HTTPS endpoint. The app is loopback-only on the
  laptop. A Hub endpoint behind the Cloudflare tunnel would need an Access bypass for
  Linear plus HMAC checks. And webhooks still need a reconcile sweep, because deliveries
  get missed while the receiver is down. More moving parts for seconds of latency. It
  stays the upgrade path (Phase 5).
- *Rejected: the Linear MCP.* It's built for agents in a session (OAuth, tool calls), not
  for a daemon running a tight sync loop. Claude keeps using the Linear MCP. The app uses
  the API.
- Key: a **personal API key with read + write (no admin)**, the narrowest scope that
  allows `issueUpdate` (confirmed in the Phase 0 spike). Write scope came in with the
  quick edits (D5). Stored as `LINEAR_API_KEY` in `.env` (gitignored), read in
  `settings.py`, never logged.

**D2. Mirror into a local file, not into the Supabase `todos` table.**
- Gains: nothing else that reads `todos` needs to learn about Linear. Without this, the MCP
  `list_todos`, Obsidian export (which writes into the KB `Todos/` tree), graph enrichment
  and briefing digests would each need a "skip Linear" filter, and one missed filter
  leaks Linear issues into the vault or the voice briefings. It also stops Supabase from
  holding a second copy of collaborators' issue text.
- Costs: only this machine's menu bar app sees Linear cards. That's the only front end
  today. If a phone or voice front end wants them later, swap the mirror for a separate
  Supabase table (`linear_issues`, **not** `todos`) behind the same mirror interface.
- *Rejected: a `source_type="linear"` row per issue in `todos`.* Same as calendar's
  approach, but calendar sync is exactly the thing that forced the
  `if not _is_calendar_todo` checks scattered through the overlay and manager.

**D3. Mirror everything that's in scope. Show a filtered slice.**
- The mirror holds every non-archived issue in every team the key can see. That's what
  "one-to-one" means, and it's what the checker in D8 checks against.
- What's **shown** is a config filter (`linear/config.py`), default:
  - states: Triage, Todo (unstarted), In Progress (started). Backlog hidden, with a toggle
    to show it.
  - assignee: me or unassigned (17 cards today; "everyone" would be 30).
  - completed / canceled: shown in the "Completed" view for 14 days after they close.
  - sub-issues: their own cards, with a "↳ PARENT-ID" chip.
- Changing the filter never needs a resync, because the mirror already has everything.

**D4. Notifications mirror Linear's inbox, not a home-made diff.**
- Linear already decides what's worth notifying (assignments, mentions, comments on
  subscribed issues, due dates, status changes) and respects my Linear notification
  settings. Copying the inbox one-to-one beats reinventing those rules.
- Delivery, in order of reliability:
  1. **In-app inbox** in the panel: a bell with an unread count, a list, each item links
     to the issue.
  2. **Menu bar badge**: the status item title becomes `Todos · 3` while there are
     unseen notifications.
  3. **macOS banner** through a `NotificationSink`. See risk R1.
- "Seen" is **local state only** (D5). Opening a notification in the app doesn't mark it
  read in Linear.
- Configurable: which notification types banner (default: assigned, mentioned, due,
  comment on an issue assigned to me) and a quiet-hours window that reuses the existing
  briefing quiet hours (21:00–07:30).

**D5. A small, fixed set of writes to Linear.** *(Revised 2026-12-19. The first version
was "no writes at all". I asked for simple buttons, dropdowns and toggles to complete
and quick-edit tickets.)*
- Allowed, and nothing else: **complete** (state icon, with a 5 s Undo), **state**
  (dropdown of that team's real workflow states, which covers backlog in or out),
  **due date** (popover: Today, Tomorrow, In 3 days, Next week, In 30 days, pick, Clear),
  **priority** (dropdown), **title** (inline, expanded card only), **assign to me /
  unassign** (expanded card only). All of them go through one Linear mutation,
  `issueUpdate`.
- Still out: descriptions, comments, labels, delete, create, mark-inbox-read.
- The triggers are the card's own elements (icon, state word, date, priority), with a
  hover affordance, so a card at rest looks no busier than a read-only one.
- **The server enforces the allowlist.** One route,
  `PATCH /api/linear/issues/<id>`, takes only `{state, due_date, priority, title,
  assignee}`. It checks that the target state belongs to the issue's own team and that
  the issue is in the mirror. It calls `LinearSource.update_issue()`, so the UI never
  talks to Linear and the GraphQL stays behind the provider boundary.
- **Optimistic UI, then truth from Linear.** The card changes at once. On error it rolls
  back with a toast. On success the mirror applies Linear's returned issue straight away,
  and the worker runs `sync_now()`. A poll that lands mid-edit must not revert a pending
  edit: the mirror keeps pending edits as an overlay until Linear's `updatedAt` passes
  the edit.
- Conflicts are last-write-wins per field. That's acceptable for these six fields, and it
  matches Linear's own behaviour.

**D6. Linear groups are reserved, one per team.** Group keys `__linear__:<TEAM_KEY>`,
labelled by team name ("Personal", "Work", ...), tinted differently from user
categories. Users can't create a category with those names, same as "Calendar" today.
Ordering and collapsing reuse the existing group-order storage.

**D7. Date-only due dates map to all-day.** `dueDate: 2026-12-27` becomes an all-day due
date on the 27th in the local zone. It counts for "Due today" on that date, sorts with
timed items at start of day, and renders without a time. Follow the calendar all-day
rendering in `app.js` rather than adding a second one.

**D8. "One-to-one at all times" is checked, not assumed.**
- Incremental ticks fetch issues with `updatedAt > cursor − 2 min` (an overlap window
  against clock skew), **including archived**, so archives and trashes arrive as updates
  and remove the card. Upserts are keyed by Linear id, so replays are harmless.
- A full reconcile every 10 min fetches all ids in scope and drops anything the mirror
  has that Linear doesn't (permanent deletes, lost team access, team moves).
- Triggers beyond the timer: app start (full sync), wake from sleep
  (`NSWorkspaceDidWakeNotification`, incremental), panel opened (incremental, debounced
  to one per 10 s).
- The panel shows freshness: "Linear · synced 12 s ago", or the error and last good sync.
  A card is never silently stale.
- `./todo linear-check` does a fresh full fetch, diffs it against the mirror and prints
  any drift. It's both the test of the sync logic in real life and a debugging tool.

**D9. Card design: "state rail"** (preview round 2, variant C, the working default). Line
1: a Linear-style state icon (dashed ring = backlog, ring = todo, half = in progress,
check = done), then the full title, then the relative due date on the right ("Today",
"Tue", "in 8 days", "3 weeks overdue"; the absolute date in a tooltip). Lines 2–3: a
plain-text description excerpt, clamped to 2 lines. Line 4, muted: state · ID · team ·
priority (Urgent/High) · parent · assignee (only if someone else) · Open ↗. Backlog gets a
dashed outline and a BACKLOG tag. Clicking the card expands it in place to show the full
excerpt and every field. *Rejected:* a compact list row (cuts long titles; most titles
are long) and a chip-footer card (chips wrap to two rows, and the date moves around).

**D10. Linear groups by time by default, by team on a switch.** Sections: Overdue (d < 0)
· Today (0) · Next 3 days (1–3) · Next 7 days (4–7) · Next 30 days (8–30) · Later (> 30) ·
No date. `d` is whole local days from today to the due date. Empty sections are hidden.
Inside a section: In Progress, then Todo/Triage, then Backlog; then priority; then date.
Sections and relative text are computed **in the browser**, so they roll over at
midnight without a sync. "Due Today" in the summary uses the same d = 0 rule. A
"Time | Team" switch in the Linear strip brings back team groups (D6). Only 5 of the 17
default cards have a due date today, so "No date" is split by state inside.

## Card mapping (Linear issue → card)

| Card field | From Linear | Rule |
|---|---|---|
| `id` | `issue.id` | Prefixed `linear:` so it can never collide with a todo id. The API refuses writes to any `linear:` id. |
| `title` | `identifier`, `title` | Shown as the title, with the identifier (`PER-19`) as a chip, not baked into the text. |
| `details` | `description` | Markdown → plain text, including Linear's inline tags (`<issue …>`, `<linear-date>`). Cut to 600 chars, with a `details_truncated` flag for the "continues in Linear" line. Rendered as text only. |
| `due_at` | `dueDate` | All-day, D7. The browser derives the relative text and the time section (D10). |
| `state` | `state.id`, `state.name`, `state.type` | The **type** drives the icon, sort, backlog styling and completed. The name is display only (a team with custom states: "Proposed"/"Candidate" = backlog, "Approved" = unstarted). |
| `completed` | `state.type` | `completed` or `canceled` → completed. |
| `group` | `team` | `__linear__:<key>`, D6. |
| `source_type` | — | `"linear"` |
| `readonly` + `can_*` | — | The local-todo actions (edit modal, move, delete, calendar, email, next step) stay off. A `linear_edits` field lists the D5 edits allowed. |
| `team_states` | team workflow | Sent once per team in `/api/linear/status`, not per card. Feeds the state dropdown. Duplicate is left out. |
| chips | `state.name`, `priority`, `project.name`, `assignee`, `parent.identifier` | Status always shown. Priority shown for Urgent/High only. Assignee shown only when not me. |
| `url` | `url` | Opens via the existing open-in-browser path. Only `https://linear.app/` URLs are allowed. |

## Security notes

- Linear text comes from other people (collaborators in shared teams, agents in agent-managed teams). Render
  every Linear string with `textContent` / `escapeHtml`, never `innerHTML`. No markdown
  rendering in v1.
- Only open links whose host is `linear.app`.
- The API key never leaves `.env` → `settings.py` → the source. It's left out of logs,
  `/api/config`, error messages and the mirror file.
- The mirror file lives under `state/` (gitignored already). It holds collaborators'
  issue text, so it doesn't go to the Obsidian vault or anywhere else.
- The new routes sit on the existing loopback-only overlay server. No new listener, no
  new exposure.
- The write route is the one place the app can change Linear. It accepts only the D5
  field allowlist and only for issues in the mirror, validates state ids against the
  issue's team, caps title length, and logs every write (issue id, field, old → new) to
  the app log for auditing. It never logs the key. The overlay has no auth, so anything
  that can reach 127.0.0.1:8421 can make these edits. That's the same trust model as the
  local todos, plus the existing Host/Origin guard, which this route must have too.

## Risks and unknowns

- **R1. macOS banners from a non-bundled Python process.** `UNUserNotificationCenter`
  needs an app bundle with a bundle identifier. The menu bar app runs as a plain Python
  process under launchd, so it may refuse. Plan: the sink is an interface. v1 uses
  `osascript -e 'display notification ...'`, which works with no bundle (cost: the banner
  is attributed to Script Editor and clicking it doesn't deep-link). The in-app inbox and
  badge are the reliable path either way. A bundled build (py2app) with
  `UNUserNotificationCenter` and click-through is a later swap, behind the same sink.
- **R2. API key scope.** Confirm in the spike which personal-key scope allows
  `issueUpdate` without admin, and that it can see the private Personal team. The code
  calls exactly one mutation (`issueUpdate`), so a broader key still can't do more
  through the app. Worth a line in the README.
- **R3. Rate limits and query complexity.** Linear limits both requests and query
  complexity. The spike records the real numbers from the response headers and sizes the
  page (`first: 100`) and fields to stay well clear.
- **R4. Volume growth.** A shared work team generates a lot of issues. Mirror size is fine at thousands
  (JSON, a few MB). If it isn't, the mirror moves to SQLite behind the same interface.

## Phases

Each phase is TDD (Red → Green → Refactor) with no network in tests (a `FakeLinearSource`
replays recorded GraphQL fixtures). The full suite runs before each phase closes.

**Phase 0: Spike (half a day, throwaway).**
- Create the key, run the two GraphQL queries by hand against the real workspace, record
  sanitised fixtures for tests (strip collaborators' names and text).
- Confirm R2 and R3. Try an `osascript` banner from the launchd-run process (R1).
- Exit: the fixtures, and answers to R1–R3 written into this file.

**Phase 1: Source, mapping, mirror (headless).**
- `linear/config.py`, `interface.py`, `graphql_source.py`, `mapping.py`, `mirror.py`,
  `sync.py`; `LINEAR_API_KEY` and `LINEAR_SYNC_ENABLED` in `settings.py` and
  `.env.example`.
- Tests: mapping (every state type, date-only due, sub-issue, no project, archived);
  mirror (upsert, archive removes, reconcile removes missing, cursor overlap replays
  harmlessly, atomic write survives a crash mid-write); worker (backoff on error, status
  reflects last error, `sync_now` debounces).
- `./todo linear-check` (D8).
- Exit: `./todo linear-check` reports zero drift against the real workspace.

**Phase 2: Cards in the panel.**
- Overlay: merge Linear cards in `_get_todos_for_mode` for each mode; generalise
  `_is_calendar_todo` into `_is_external_readonly`; refuse every local-todo write route for
  `linear:` ids; `/api/linear/status`; display-scope filter from config.
- UI: reserved per-team groups, chips, an Open-in-Linear action, a freshness line, a
  backlog toggle.
- Menu bar: start/stop the worker; sync on wake and on panel open.
- Tests: each mode includes the right Linear cards; writes to a `linear:` id return 403;
  a user category named like a Linear team is refused; group ordering survives a resync.
- Exit, verified live: change an issue's status, title, due date and assignee in Linear,
  and archive one. Each shows in the panel within one poll interval. `linear-check`
  stays at zero drift.

**Phase 3: Notifications.**
- Inbox in the mirror, `notifications.py` diff, `NotificationSink` with in-app and
  `osascript` implementations, quiet hours, type filter.
- `/api/linear/notifications` and `/api/linear/notifications/seen` (local state).
- UI bell, list and unread count. Menu bar badge.
- Tests: a new inbox item notifies once, across restarts too; one seen stays seen; quiet
  hours hold banners but still count them in the badge; filtered types don't banner.
- Exit, verified live: get mentioned on a test issue, see a banner, the badge and the
  inbox entry; restart the app and get no duplicate.

**Phase 3b: Quick edits (D5).**
- `LinearSource.update_issue(id, fields)` → GraphQL `issueUpdate` (`stateId`, `dueDate`,
  `priority`, `title`, `assigneeId`). The mirror applies the returned issue, with a
  pending-edit overlay so a poll can't revert an in-flight edit. `PATCH
  /api/linear/issues/<id>` with the allowlist and team-state check.
- UI: complete via the state icon with Undo; state, due-date and priority menus on the
  card's own elements; title edit and assign toggle in the expanded card; optimistic
  update with rollback toast. Base the work on the preview's round-3 code.
- Tests: the allowlist rejects other fields; a state from another team is refused; an
  unknown issue is refused; on failure nothing in the mirror changes; a poll during a
  pending edit keeps the edit; Undo restores the previous state id; a write needs the
  Host/Origin guard.
- Exit, verified live: on a throwaway issue in Personal, run each of the six edits from
  the panel, check that Linear shows it, and check `linear-check` stays at zero drift.

**Phase 4: Docs and accounting.**
- README (setup, the key and its scope, which edits are allowed and why), `.env.example`, the registry
  manifest description (the menu bar agent now also syncs Linear, so the
  background-systems registry entry says so; it's not a new background system).
- Exit: a fresh clone can turn it on from the README alone.

**Phase 5 (optional, later): lower latency.** If 30 s isn't fast enough: Linear webhook →
Supabase Edge Function or a Hub endpoint behind the tunnel → a nudge that triggers
`sync_now()`. The webhook only says "something changed". The poll still does the work, so
correctness never depends on webhook delivery.

## Open questions (defaults chosen, so they don't block)

1. **Which assignees show?** Default: me + unassigned. Alternative: everyone in a team
   (shows collaborators' work, about 30 cards instead of 17). Config, per team.
2. **Should the agent-managed team show at all?** It's mostly agent-proposed candidates in Backlog,
   hidden by the state filter anyway. Default: included, so its two active items show.
3. **Quick-file to Linear?** Sticky notes stay local and lightweight. Editing existing
   tickets is now in (D5), but creating them isn't. If wanted later: a `⇧↵` in the add
   box that creates the issue in Personal, which then syncs back as a card. The write key
   from D5 already covers it.
4. ~~Which fix for "Linear starts below the fold"?~~ **Decided 2026-12-19:** the
   pinned Linear strip is clickable and jumps to the Linear section, and group collapse
   state persists across reloads (localStorage).

## Out of scope

- Any write to Linear beyond the six D5 edits (descriptions, comments, labels, delete,
  create, mark inbox read). See D5 and Q3.
- Putting Linear issues in Supabase `todos`, the MCP `list_todos`, Obsidian or briefings.
- Linear projects, cycles, milestones and documents as their own objects (issues only;
  project shows as a chip).
- Rendering Linear markdown or images.

## Progress log

- 2026-12-19: Plan written. Read the calendar-sync path (the read-only precedent) in
  `todo_manager.py` and `overlay/server.py`, the menu bar process layout and the shared
  MCP endpoint log. Looked at the live Linear workspace through the MCP (teams, issue
  volume by state and assignee, inbox shape) to size the default display filter.
- 2026-12-19: Preview round 1 (in the scratchpad, built from copies of the real static
  files with my real Linear data, kept out of the repo). Found: Linear starts below the fold (Q4); the panel
  has no open-URL bridge (it needs an `open_url` message, allowing `linear.app` only); a
  fifth header button collides with the native drag region (`HEADER_DRAG_RIGHT_INSET`);
  there's no all-day `due_display` to reuse (D7 needs its own date-only formatting);
  `setStatus` is hidden in the panel, hence the Linear strip.
- 2026-12-19: Preview round 2: three card variants. Chose "state rail" (D9) and time
  grouping (D10). The mapping needs descriptions as plain text and `state.type`.
- 2026-12-19: I asked for simple controls to complete and quick-edit tickets. D5
  revised from read-only to six allowlisted edits; the key needs write scope; Phase 3b
  added.
- 2026-12-19: Preview round 3 built: the six edits on card C, with the "Unassigned" label
  dropped and the backlog meta line kept to one row. Clicked through in headless Chrome
  over CDP (a throwaway CDP script against the mock): 24/24 checks pass —
  Complete + Undo, arrow keys/Enter/Esc in menus, the popover flipping up at the bottom
  edge and staying inside 460 px, title save and cancel, the assign toggle, a refresh
  during a held PATCH keeping the edit, and no console errors. Known nit: on hover, the
  due-date caret sits past the "Open ↗" right edge. Duplicate stays out of the state menu
  (it needs a target issue).
- 2026-12-19: Build started on a branch off `main` (after the shared HTTP MCP endpoint).
  Personal workspace details in this file replaced with neutral descriptions, since the
  repo is public. The work splits along the API contract between the overlay server and
  the panel: the Python side (`todo_app/linear/`, overlay routes, menu bar wiring) and
  the panel port (round-3 preview into `overlay/static/`, minus the preview scaffolding).
  No Linear API key exists yet, so everything is built against a synthetic
  `FakeLinearSource` and the GraphQL is written from Linear's public schema; the parts
  that need a live key are listed under "Phase 0 checklist" below.
- 2026-12-19: Python side built and committed in four steps (source, mapping and mirror;
  worker, overlay API and menu bar wiring; inbox notifications; the quick-edit route).
  `todo_app/linear/` holds config (every tunable, string and GraphQL document), the
  `LinearSource` interface, the GraphQL source, the pure mapping, the mirror with its
  pending-edit overlay, the worker, notifications, a synthetic `FakeLinearSource`,
  `runtime.py` (one worker and mirror per process; `None` when off) and `check.py`
  (`./todo linear-check`: exit 0 in sync, 1 drift, 2 off or unreadable). Suite 149 → 259.
- 2026-12-19: Panel ported from the round-3 preview, minus the preview scaffolding. The
  preview's flaws, fixed: open-URL bridge (`{action: "open_url"}` message, `linear.app`
  only, checked on both sides); drag-region inset widened to 196 px for the fifth (bell)
  button; date-only dues parsed as local dates (never `new Date("YYYY-MM-DD")`); sync
  state and errors in the strip, edit errors in a toast (the status line stays hidden);
  Linear team groups keep their place in the stored group order but sit below local
  folders and have no Remove; collapse state persists in localStorage; folder names
  starting with `__linear__` or matching a Linear team are refused in the UI and the API.
  The due-date caret now takes the calendar icon's slot on hover, so it stays inside the
  "Open ↗" edge.
- 2026-12-19: Collapsed-card excerpts flattened headings and list items into one run-on
  sentence ("Goals Outline the plan"). Lines without closing punctuation are now joined
  with " · ".
- 2026-12-19: Verified against the real overlay server with `LINEAR_DEV_FAKE_SOURCE`:
  with sync off the panel has no Linear UI and `/api/linear/status` says `enabled: false`;
  with the fake source the cards, strip, state menu, inbox, and Complete → Undo through
  the real PATCH route all work in headless Chrome, a cross-origin PATCH gets 403, a
  local-todo write to a `linear:` id gets 403, and each edit leaves an audit line.

### Deviations from the plan above

- **Panel token instead of an Origin check alone.** The menu bar panel loads from
  `file://`, so its requests carry `Origin: null`. Allowing `null` would let any site's
  sandboxed iframe through, and there was no existing Host/Origin guard to reuse. The
  menu bar injects a per-process `PANEL_TOKEN` next to `API_BASE`, and the panel sends it
  as `X-Todo-Panel-Token`. Linear routes (and the Linear cards inside `/api/todos` and the
  summary) need a loopback Host plus either the overlay's own origin, no Origin at all
  (curl), or the token. Files starting with `_` (the generated `_menubar_index.html` that
  holds the token) are no longer served. If an overlay from another process already owns
  the port, the tokens won't match and the panel shows no Linear cards.
  *Superseded 2026-12-23:* one access key now covers every API route; see
  [require-overlay-access-key.md](require-overlay-access-key.md).
- **Separate GraphQL requests per tick** (issues, inbox; teams and viewer at start and
  every 10 minutes) rather than one combined request. About 240 requests an hour, still
  well inside Linear's limits, and simpler error handling per part.
- **No separate in-app sink class doing the work.** The mirror's inbox plus the badge
  timer are the in-app path; `InAppSink` only tells in-process listeners. The banner sink
  is the `osascript` one from R1.
- PATCH accepts the bare issue id or the `linear:` card id. `assignee: "me"` before the
  first sync (viewer unknown) answers 409. The summary honours `linear_backlog`.
- The existing `Access-Control-Allow-Origin: *` stays on the local-todo routes, as before.
- A closed issue's state icon isn't a complete button; its state menu reopens it.
- Tests were written alongside each module rather than strictly red-first.

### Phase 0 checklist (needs the real key; nothing here was verified live)

- [ ] A personal key works as `Authorization: <key>` with no `Bearer`, sees every team
      including private ones, and the read + write scope allows `issueUpdate` (R2).
- [ ] The issues query: `filter: {updatedAt: {gt: …}}` together with
      `includeArchived: true`; that `trashed`, `archivedAt`, `completedAt` and
      `canceledAt` exist on `Issue`; `first: 100` pagination stays inside the complexity
      budget (R3).
- [ ] `teams { states(first: 100) }` returns `position`; whether "duplicate" is its own
      state type (it is filtered out of the state menu either way).
- [ ] `notifications(first: …)` comes back newest first; the
      `... on IssueNotification { issue { … } }` fragment; `readAt` / `archivedAt`; the
      type strings (`issueAssignedToYou`, `issueMention`, `issueCommentMention`,
      `issueNewComment`, `issueDue`) match the banner filter.
- [ ] `issueUpdate` accepts `dueDate: null` and `assigneeId: null` to clear them.
- [ ] Rate-limit header names (`X-RateLimit-Requests-Remaining/-Reset`,
      `X-RateLimit-Complexity-Remaining/-Reset`, reset in epoch ms), and that 429 or the
      `RATELIMITED` error code is what a limit looks like.
- [ ] The attribute names on Linear's inline `<issue>` tags in descriptions (mapping
      tries `label`, then `identifier`, then the inner text).
- [ ] An `osascript` banner shows from the launchd-run process (R1).
- [ ] `./todo linear-check` reports zero drift, then the Phase 2 and 3b live exits
      (edit in Linear → panel within one poll; each of the six edits from the panel on a
      throwaway issue in the personal team).
- 2026-12-19: Phase 0 with the real key. The key authenticates in the raw `Authorization`
  header; the viewer, issues (incremental and all-ids), and inbox queries work live. The
  teams query failed with "Query too complex": teams(first: 100) x states(first: 100) is
  10,000 nodes. Now 25 x 100 (`TEAMS_PAGE_SIZE`, `TEAM_STATES_PAGE_SIZE`), with a
  regression test on the product. After the fix, `./todo linear-check` reports no drift
  (109 issues in mirror and Linear). The key sees 3 of the workspace's 4 teams; one work
  team isn't visible to it (a key or team-access setting, not a code issue).
