"""Single source of truth for the Linear mirror: tunables, display scope, strings, GraphQL.

Secrets and on/off switches come from `todo_app.settings` (which reads `.env`); everything
that shapes behaviour lives here. See tasks/linear-sync.md for the decisions (D1-D10).
"""

from __future__ import annotations

import os

# -- API -----------------------------------------------------------------------
API_URL = "https://api.linear.app/graphql"
HTTP_TIMEOUT_SECONDS = 20
# Linear caps `first` at 250; 100 keeps each page's query complexity well inside budget.
PAGE_SIZE = 100
# Teams and their workflow states are nested connections, so their sizes multiply. Linear
# refused 100 x 100 ("Query too complex"); 25 x 100 stays at a quarter of that.
TEAMS_PAGE_SIZE = 25
TEAM_STATES_PAGE_SIZE = 100
# Guard against a runaway pagination loop (100 pages x 100 issues = 10k issues).
MAX_PAGES = 100
# Back off before Linear does: when fewer requests than this remain in the window,
# the source refuses further calls until the window resets.
RATE_LIMIT_MIN_REMAINING_REQUESTS = 25
RATE_LIMIT_MIN_REMAINING_COMPLEXITY = 5000
# Used when Linear says "rate limited" without a usable reset header.
RATE_LIMIT_DEFAULT_RETRY_SECONDS = 300

# -- Sync timing (D1, D8) ------------------------------------------------------
POLL_INTERVAL_SECONDS = 30
FULL_RECONCILE_INTERVAL_SECONDS = 600
# Incremental ticks ask for issues updated after (cursor - overlap), against clock skew.
CURSOR_OVERLAP_SECONDS = 120
# sync_now() calls closer together than this collapse into one sync (panel open, wake).
SYNC_NOW_DEBOUNCE_SECONDS = 10
BACKOFF_INITIAL_SECONDS = 30
BACKOFF_MAX_SECONDS = 900
INBOX_FETCH_LIMIT = 50

# -- Display scope (D3) --------------------------------------------------------
# "me_or_unassigned" or "everyone".
SHOWN_ASSIGNEES = "me_or_unassigned"
OPEN_STATE_TYPES = ("triage", "unstarted", "started")
BACKLOG_STATE_TYPES = ("backlog",)
COMPLETED_STATE_TYPES = ("completed", "canceled")
COMPLETED_RETENTION_DAYS = 14
# Moving to a "duplicate" state needs a target issue, so it is left out of the state menu.
HIDDEN_MENU_STATE_TYPES = ("duplicate",)
# Server-side order inside a list; the browser regroups by time (D10).
STATE_TYPE_SORT_RANK = {"started": 0, "unstarted": 1, "triage": 1, "backlog": 2, "completed": 3, "canceled": 3}

# -- Cards (mapping table) -----------------------------------------------------
CARD_ID_PREFIX = "linear:"
GROUP_PREFIX = "__linear__:"
DESCRIPTION_MAX_CHARS = 600
ALLOWED_URL_PREFIX = "https://linear.app/"
PRIORITY_LABELS = {0: "No priority", 1: "Urgent", 2: "High", 3: "Medium", 4: "Low"}

# -- Quick edits (D5) ----------------------------------------------------------
EDITABLE_FIELDS = ("state", "due_date", "priority", "title", "assignee")
TITLE_MAX_CHARS = 255
AUDIT_LOGGER_NAME = "todo_app.linear.audit"

# -- Notifications (D4) --------------------------------------------------------
# Linear notification types that raise a macOS banner. Everything still lands in the
# in-app inbox and the badge; this only filters banners.
BANNER_NOTIFICATION_TYPES = ("issueAssignedToYou", "issueMention", "issueCommentMention", "issueDue", "issueNewComment")
# Comment notifications only banner for issues assigned to me (D4).
BANNER_ONLY_WHEN_ASSIGNED_TO_ME_TYPES = ("issueNewComment",)
# Same env vars and defaults as the briefing quiet hours (todo_manager.DEFAULT_BRIEFING_QUIET_HOURS_*).
QUIET_HOURS_START = os.environ.get("BRIEFING_QUIET_HOURS_START", "21:00")
QUIET_HOURS_END = os.environ.get("BRIEFING_QUIET_HOURS_END", "07:30")
# More held banners than this flush as one summary banner when quiet hours end.
HELD_BANNER_SUMMARY_THRESHOLD = 3
NOTIFICATION_TYPE_LABELS = {
    "issueAssignedToYou": "Assigned to you",
    "issueUnassignedFromYou": "Unassigned from you",
    "issueMention": "Mentioned you",
    "issueCommentMention": "Mentioned you in a comment",
    "issueNewComment": "New comment",
    "issueCommentReaction": "Reacted to a comment",
    "issueEmojiReaction": "Reacted",
    "issueDue": "Due soon",
    "issueStatusChanged": "Status changed",
    "issueCreated": "New issue",
    "issueBlocking": "Blocking",
    "issueUnblocked": "Unblocked",
    "issueSubscribed": "Subscribed",
    "issuePriorityUrgent": "Marked urgent",
}
NOTIFICATION_FALLBACK_LABEL = "Linear update"
BANNER_TITLE = "Linear"
HELD_BANNER_SUMMARY = "{count} Linear notifications during quiet hours"
BADGE_TITLE_TEMPLATE = "Todos · {count}"
BADGE_TITLE_PLAIN = "Todos"

# -- User-facing strings -------------------------------------------------------
ERROR_DISABLED = "Linear sync is turned off."
ERROR_NOT_FOUND = "That Linear issue is not in the mirror."
ERROR_FIELDS = "Only state, due_date, priority, title and assignee can be changed."
ERROR_STATE_TEAM = "That state does not belong to this issue's team."
ERROR_DUE_DATE = "due_date must be YYYY-MM-DD or null."
ERROR_PRIORITY = "priority must be a whole number from 0 to 4."
ERROR_TITLE = f"title must be 1 to {TITLE_MAX_CHARS} characters."
ERROR_ASSIGNEE = 'assignee can only be "me" or null.'
ERROR_NO_VIEWER = "Linear has not been synced yet, so 'me' is unknown. Try again in a moment."
ERROR_LINEAR_REJECTED = "Linear did not accept the change: {reason}"
ERROR_LOCAL_WRITE = "Linear issues can't be changed through the todo routes."
ERROR_RESERVED_CATEGORY = "'{name}' is reserved for Linear. Pick another category name."
ERROR_GUARD = "Request refused: it must come from the local panel."
ERROR_RATE_LIMITED = "Linear rate limit reached; retrying after it resets."

# -- GraphQL (the only queries and the one mutation the app sends) -------------
ISSUE_FIELDS = """
  id identifier title description url dueDate priority priorityLabel
  createdAt updatedAt archivedAt trashed completedAt canceledAt
  state { id name type }
  team { id key name }
  project { name }
  parent { identifier }
  assignee { id name }
"""

ISSUES_QUERY = (
    """
query Issues($first: Int!, $after: String, $filter: IssueFilter, $includeArchived: Boolean) {
  issues(first: $first, after: $after, filter: $filter, includeArchived: $includeArchived) {
    nodes {"""
    + ISSUE_FIELDS
    + """}
    pageInfo { hasNextPage endCursor }
  }
}
"""
)

ISSUE_IDS_QUERY = """
query IssueIds($first: Int!, $after: String) {
  issues(first: $first, after: $after) {
    nodes { id }
    pageInfo { hasNextPage endCursor }
  }
}
"""

TEAMS_QUERY = ("""
query Teams($first: Int!) {
  teams(first: $first) {
    nodes {
      id key name
      states(first: %(states)d) { nodes { id name type position } }
    }
  }
}
""" % {"states": TEAM_STATES_PAGE_SIZE})

VIEWER_QUERY = """
query Viewer { viewer { id name } }
"""

INBOX_QUERY = """
query Inbox($first: Int!) {
  notifications(first: $first) {
    nodes {
      id type createdAt readAt archivedAt
      actor { name }
      ... on IssueNotification {
        issue { id identifier title url }
      }
    }
  }
}
"""

ISSUE_UPDATE_MUTATION = (
    """
mutation IssueUpdate($id: String!, $input: IssueUpdateInput!) {
  issueUpdate(id: $id, input: $input) {
    success
    issue {"""
    + ISSUE_FIELDS
    + """}
  }
}
"""
)
