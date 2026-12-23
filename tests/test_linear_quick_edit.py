"""PATCH /api/linear/issues/<id>: the D5 allowlist, validation, failure, guard, Undo, audit."""

import logging

import pytest

from linear_overlay_helpers import make_service, running_overlay
from todo_app.linear.fake_source import FakeLinearSource
from todo_app.linear.interface import LinearSourceError

ISSUE = "issue-per-2"
PATH = f"/api/linear/issues/{ISSUE}"


@pytest.fixture
def source():
    return FakeLinearSource()


@pytest.fixture
def service(tmp_path, source):
    return make_service(tmp_path, source)


def test_state_change_goes_to_linear_and_updates_mirror(tmp_path, source, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.request("PATCH", PATH, body={"state": "state-per-completed"})
    assert status == 200 and body["success"] is True
    assert body["todo"]["completed"] is True
    assert body["todo"]["linear"]["state_type"] == "completed"
    assert source.issues[ISSUE]["state"]["type"] == "completed"
    assert service.mirror.issue(ISSUE)["state"]["id"] == "state-per-completed"


def test_undo_restores_previous_state_id(tmp_path, service):
    before = service.mirror.issue(ISSUE)["state"]["id"]
    with running_overlay(tmp_path, service) as (client, _):
        client.request("PATCH", PATH, body={"state": "state-per-completed"})
        status, body = client.request("PATCH", PATH, body={"state": before})
    assert status == 200
    assert body["todo"]["linear"]["state_id"] == before
    assert body["todo"]["completed"] is False


def test_each_allowed_field_is_applied(tmp_path, source, service):
    changes = {"due_date": "2027-01-05", "priority": 2, "title": "  Book   the dentist  ", "assignee": None}
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.request("PATCH", PATH, body=changes)
    card = body["todo"]
    assert status == 200
    assert card["due_at"] == "2027-01-05"
    assert card["linear"]["priority"] == 2
    assert card["title"] == "Book the dentist"
    assert source.issues[ISSUE]["assignee"] is None


def test_assign_to_me_uses_viewer_id(tmp_path, source, service):
    source.issues["issue-wrk-4"]["assignee"] = None
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.request("PATCH", "/api/linear/issues/linear:issue-wrk-4", body={"assignee": "me"})
    assert status == 200 and body["todo"]["linear"]["assignee_is_me"] is True


@pytest.mark.parametrize(
    "changes",
    [
        {"description": "nope"},
        {},
        {"state": "state-per-completed", "labels": ["x"]},
        {"due_date": "2027-13-40"},
        {"due_date": "tomorrow"},
        {"priority": 7},
        {"priority": True},
        {"title": ""},
        {"title": "x" * 256},
        {"assignee": "user-alex"},
    ],
)
def test_invalid_changes_are_refused_with_400(tmp_path, source, service, changes):
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.request("PATCH", PATH, body=changes)
    assert status == 400 and body["success"] is False
    assert "update_issue" not in source.calls


def test_state_from_another_team_is_refused(tmp_path, source, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, _ = client.request("PATCH", PATH, body={"state": "state-wrk-completed"})
    assert status == 400
    assert "update_issue" not in source.calls


def test_unknown_issue_is_404(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, _ = client.request("PATCH", "/api/linear/issues/issue-nope", body={"title": "x"})
    assert status == 404


def test_linear_failure_leaves_mirror_unchanged(tmp_path, source, service):
    before = service.mirror.issue(ISSUE)
    source.fail_updates_with = LinearSourceError("Linear API returned HTTP 503.")
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.request("PATCH", PATH, body={"title": "Never lands"})
    assert status == 502 and "503" in body["error"]
    assert service.mirror.issue(ISSUE) == before


def test_write_needs_own_host_own_origin_and_the_key(tmp_path, source, service):
    with running_overlay(tmp_path, service) as (client, _):
        cross_site, _ = client.request("PATCH", PATH, body={"title": "x"}, headers={"Origin": "https://evil.example"})
        rebound, _ = client.request("PATCH", PATH, body={"title": "x"}, headers={"Host": "attacker.example"})
        no_key, _ = client.request("PATCH", PATH, body={"title": "x"}, headers={"Origin": "null"}, key=None)
    assert (cross_site, rebound, no_key) == (403, 403, 401)
    assert "update_issue" not in source.calls


def test_disabled_linear_refuses_writes(tmp_path):
    with running_overlay(tmp_path, None) as (client, _):
        status, _ = client.request("PATCH", PATH, body={"title": "x"})
    assert status == 403


def test_poll_during_edit_keeps_the_edit(tmp_path, source, service):
    stale = dict(service.mirror.issue(ISSUE))
    with running_overlay(tmp_path, service) as (client, _):
        client.request("PATCH", PATH, body={"title": "Edited here"})
    service.mirror.apply_changed_issues([stale])  # a poll that started before the edit
    assert service.mirror.issue(ISSUE)["title"] == "Edited here"


def test_each_write_is_audited_without_the_key(tmp_path, service, caplog):
    with caplog.at_level(logging.INFO, logger="todo_app.linear.audit"):
        with running_overlay(tmp_path, service) as (client, _):
            client.request("PATCH", PATH, body={"title": "Audited", "priority": 1})
    lines = [record.getMessage() for record in caplog.records if record.name == "todo_app.linear.audit"]
    assert any("PER-2 title" in line and "'Audited'" in line for line in lines)
    assert any("PER-2 priority" in line for line in lines)
