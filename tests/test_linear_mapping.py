"""Linear issue -> card mapping and the display filter. Synthetic data only."""

from datetime import date, datetime, timedelta, timezone

import pytest

from todo_app.linear import config
from todo_app.linear.fake_source import VIEWER, FakeLinearSource
from todo_app.linear.mapping import issue_to_card, markdown_to_plain, select_issues, team_states_for_menu

TODAY = date(2026, 3, 10)
NOW = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)


def make_issue(**overrides):
    issue = {
        "id": "issue-1",
        "identifier": "PER-1",
        "title": "Water the plants",
        "description": None,
        "url": "https://linear.app/example/issue/PER-1",
        "dueDate": None,
        "priority": 0,
        "priorityLabel": "No priority",
        "updatedAt": "2026-03-10T10:00:00.000Z",
        "archivedAt": None,
        "trashed": False,
        "completedAt": None,
        "canceledAt": None,
        "state": {"id": "s-todo", "name": "Todo", "type": "unstarted"},
        "team": {"id": "team-per", "key": "PER", "name": "Personal"},
        "project": None,
        "parent": None,
        "assignee": dict(VIEWER),
    }
    issue.update(overrides)
    return issue


@pytest.mark.parametrize(
    "state_type, completed",
    [("triage", False), ("backlog", False), ("unstarted", False), ("started", False), ("completed", True), ("canceled", True)],
)
def test_card_completed_follows_state_type(state_type, completed):
    card = issue_to_card(make_issue(state={"id": "s", "name": "X", "type": state_type}), VIEWER["id"])
    assert card["completed"] is completed
    assert card["linear"]["state_type"] == state_type


def test_card_keeps_date_only_due_as_all_day():
    card = issue_to_card(make_issue(dueDate="2026-03-12"), VIEWER["id"])
    assert card["due_at"] == "2026-03-12"
    assert card["all_day"] is True
    assert card["due_display"] == "2026-03-12"


def test_card_without_due_date_is_not_all_day():
    card = issue_to_card(make_issue(), VIEWER["id"])
    assert card["due_at"] is None and card["all_day"] is False


def test_card_id_is_prefixed_and_grouped_by_team():
    card = issue_to_card(make_issue(), VIEWER["id"])
    assert card["id"] == "linear:issue-1"
    assert card["group"] == "__linear__:PER"
    assert card["source_type"] == "linear"
    assert card["readonly"] is True and card["can_edit"] is False and card["can_delete"] is False
    assert card["linear_edits"] == list(config.EDITABLE_FIELDS)


def test_sub_issue_carries_parent_identifier():
    card = issue_to_card(make_issue(parent={"identifier": "PER-9"}), VIEWER["id"])
    assert card["linear"]["parent_identifier"] == "PER-9"


def test_issue_without_project_has_null_project_name():
    assert issue_to_card(make_issue(), VIEWER["id"])["linear"]["project_name"] is None
    assert issue_to_card(make_issue(project={"name": "Planning"}), VIEWER["id"])["linear"]["project_name"] == "Planning"


def test_assignee_name_only_shown_for_someone_else():
    mine = issue_to_card(make_issue(), VIEWER["id"])["linear"]
    theirs = issue_to_card(make_issue(assignee={"id": "user-alex", "name": "Alex Example"}), VIEWER["id"])["linear"]
    unassigned = issue_to_card(make_issue(assignee=None), VIEWER["id"])["linear"]
    assert (mine["assignee_is_me"], mine["assignee_name"]) == (True, None)
    assert (theirs["assignee_is_me"], theirs["assignee_name"]) == (False, "Alex Example")
    assert (unassigned["assignee_is_me"], unassigned["assignee_name"]) == (False, None)


def test_non_linear_url_is_dropped():
    assert issue_to_card(make_issue(url="https://evil.example/x"), VIEWER["id"])["url"] is None


def test_archived_and_trashed_issues_are_never_shown():
    issues = [make_issue(id="a", archivedAt="2026-03-09T00:00:00Z"), make_issue(id="b", trashed=True), make_issue(id="c")]
    shown = select_issues(issues, viewer_id=VIEWER["id"], mode="open", include_backlog=True, today=TODAY, now=NOW)
    assert [issue["id"] for issue in shown] == ["c"]


def test_markdown_becomes_plain_text_with_issue_tags_labelled():
    text, truncated = markdown_to_plain(
        '## Plan\n**Bold** and _it_ and `code`.\n- [ ] item\n[link](https://x.example) '
        '<issue id="u1" identifier="PER-2" label="PER-2" /> and <linear-date date="2026-03-12">Mar 12</linear-date>'
    )
    assert truncated is False
    assert "Plan" in text and "##" not in text
    assert "Bold and it and code." in text
    assert "• item" in text
    assert "link" in text and "https://x.example" not in text
    assert "PER-2" in text and "<issue" not in text
    assert "Mar 12" in text and "<linear-date" not in text


def test_long_description_is_truncated_with_flag():
    text, truncated = markdown_to_plain("word " * 400)
    assert truncated is True
    assert len(text) <= config.DESCRIPTION_MAX_CHARS + 1
    assert text.endswith("…")


def test_card_reports_truncated_details():
    card = issue_to_card(make_issue(description="x " * 500), VIEWER["id"])
    assert card["details_truncated"] is True


def test_open_mode_shows_mine_and_unassigned_without_backlog():
    source = FakeLinearSource(today=TODAY, now=NOW)
    shown = select_issues(source.issues.values(), viewer_id=VIEWER["id"], mode="open", include_backlog=False, today=TODAY, now=NOW)
    identifiers = {issue["identifier"] for issue in shown}
    assert "WRK-4" in identifiers  # unassigned
    assert "WRK-9" not in identifiers  # assigned to someone else
    assert "PER-10" not in identifiers  # backlog hidden
    assert not any(issue["state"]["type"] in ("completed", "canceled") for issue in shown)


def test_backlog_toggle_adds_backlog_cards():
    source = FakeLinearSource(today=TODAY, now=NOW)
    shown = select_issues(source.issues.values(), viewer_id=VIEWER["id"], mode="open", include_backlog=True, today=TODAY, now=NOW)
    assert {"PER-10", "WRK-11"} <= {issue["identifier"] for issue in shown}


def test_due_mode_only_shows_today():
    source = FakeLinearSource(today=TODAY, now=NOW)
    shown = select_issues(source.issues.values(), viewer_id=VIEWER["id"], mode="due", include_backlog=False, today=TODAY, now=NOW)
    assert {issue["identifier"] for issue in shown} == {"PER-2", "WRK-3"}


def test_completed_mode_keeps_recently_closed_only():
    source = FakeLinearSource(today=TODAY, now=NOW)
    shown = select_issues(source.issues.values(), viewer_id=VIEWER["id"], mode="completed", include_backlog=False, today=TODAY, now=NOW)
    assert {issue["identifier"] for issue in shown} == {"PER-12", "WRK-13"}


def test_menu_states_leave_out_duplicate_and_keep_order():
    states = team_states_for_menu(FakeLinearSource().teams[0])
    assert [state["type"] for state in states] == ["triage", "backlog", "unstarted", "started", "completed", "canceled"]
