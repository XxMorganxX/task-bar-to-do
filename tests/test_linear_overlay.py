"""Overlay routes with Linear: cards per mode, the disabled path, 403s and reserved names."""

from datetime import date

import pytest

from linear_overlay_helpers import linear_cards, make_service, running_overlay
from todo_app.linear.fake_source import FakeLinearSource
from todo_app.overlay import server as overlay_server


@pytest.fixture
def service(tmp_path):
    return make_service(tmp_path, FakeLinearSource(today=date.today()))


def identifiers(todos):
    return {card["linear"]["identifier"] for card in linear_cards(todos)}


def test_open_mode_merges_default_linear_cards_after_local_todos(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.get("/api/todos?mode=open")
    assert status == 200
    assert body["todos"][0]["id"] == "todo-1"
    shown = identifiers(body["todos"])
    assert {"PER-1", "PER-2", "WRK-3", "WRK-4"} <= shown
    assert not {"WRK-9", "PER-10", "PER-12"} & shown  # someone else's, backlog, done


def test_backlog_flag_adds_backlog_cards(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        _, body = client.get("/api/todos?mode=open&linear_backlog=1")
    assert {"PER-10", "WRK-11"} <= identifiers(body["todos"])


def test_due_mode_has_only_cards_due_today(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        _, body = client.get("/api/todos?mode=due")
    assert identifiers(body["todos"]) == {"PER-2", "WRK-3"}


def test_completed_mode_has_recently_closed_cards(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        _, body = client.get("/api/todos?mode=completed")
    assert identifiers(body["todos"]) == {"PER-12", "WRK-13"}


def test_summary_counts_include_linear_cards(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        _, summary = client.get("/api/todos/summary")
        _, open_list = client.get("/api/todos?mode=open")
    assert summary["counts"]["open"] == len(open_list["todos"])
    assert summary["counts"]["due"] == 2


def test_disabled_linear_returns_enabled_false_and_no_cards(tmp_path):
    with running_overlay(tmp_path, None) as (client, _):
        status, body = client.get("/api/linear/status")
        _, todos = client.get("/api/todos?mode=open&linear_backlog=1")
    assert (status, body) == (200, {"success": True, "enabled": False})
    assert linear_cards(todos["todos"]) == []


def test_status_lists_teams_without_duplicate_states(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        _, body = client.get("/api/linear/status")
    assert body["enabled"] is True and body["state"] == "ok" and body["can_edit"] is True
    assert [team["key"] for team in body["teams"]] == ["PER", "WRK"]
    assert all(state["type"] != "duplicate" for team in body["teams"] for state in team["states"])


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/api/todos/linear:issue-per-1/complete"),
        ("POST", "/api/todos/linear%3Aissue-per-1/reopen"),
        ("POST", "/api/todos/linear:issue-per-1/advance"),
        ("PATCH", "/api/todos/linear:issue-per-1"),
        ("DELETE", "/api/todos/linear:issue-per-1"),
    ],
)
def test_local_todo_writes_to_linear_ids_are_forbidden(tmp_path, service, method, path):
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.request(method, path, body={"title": "x"})
    assert status == 403 and body["success"] is False


@pytest.mark.parametrize("name", ["__linear__:PER", "__LINEAR__x", "personal", "Work"])
def test_reserved_category_names_are_refused(tmp_path, service, name):
    with running_overlay(tmp_path, service) as (client, manager):
        status, _ = client.request("POST", "/api/todos/categories", body={"name": name})
        create_status, _ = client.request("POST", "/api/todos", body={"title": "Note", "group": name})
    assert status == 400 and create_status == 400
    assert manager.created == []


def test_ordinary_category_name_still_works(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, body = client.request("POST", "/api/todos/categories", body={"name": "Errands"})
    assert status == 201 and body["category"] == "Errands"


def test_cross_site_origin_gets_no_linear_data(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, _ = client.get("/api/linear/status", headers={"Origin": "https://evil.example"})
        _, todos = client.get("/api/todos?mode=open", headers={"Origin": "https://evil.example"})
    assert status == 403
    assert linear_cards(todos["todos"]) == []


def test_file_panel_with_token_is_allowed(tmp_path, service):
    headers = {"Origin": "null", overlay_server.PANEL_TOKEN_HEADER: overlay_server.PANEL_TOKEN}
    with running_overlay(tmp_path, service) as (client, _):
        status, _ = client.get("/api/linear/status", headers=headers)
        refused, _ = client.get("/api/linear/status", headers={"Origin": "null"})
    assert status == 200 and refused == 403


def test_foreign_host_header_is_refused(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, _ = client.get("/api/linear/status", headers={"Host": "rebind.example:8421"})
    assert status == 403


def test_same_origin_loopback_page_is_allowed(tmp_path, service):
    with running_overlay(tmp_path, service) as (client, _):
        status, _ = client.get("/api/linear/status", headers={"Origin": f"http://127.0.0.1:{client.port}"})
    assert status == 200
