"""LinearMirror: upserts, removals, reconcile, atomic writes, pending edits."""

import json
import os

import pytest

from todo_app.linear.mirror import LinearMirror


def issue(issue_id="i1", updated="2026-03-10T10:00:00.000Z", **overrides):
    base = {
        "id": issue_id,
        "identifier": issue_id.upper(),
        "title": f"Issue {issue_id}",
        "updatedAt": updated,
        "archivedAt": None,
        "trashed": False,
        "state": {"id": "s-todo", "name": "Todo", "type": "unstarted"},
        "team": {"id": "team-per", "key": "PER", "name": "Personal"},
    }
    base.update(overrides)
    return base


@pytest.fixture
def mirror(tmp_path):
    return LinearMirror(tmp_path / "linear" / "mirror.json")


def test_upsert_adds_then_updates_by_id(mirror):
    mirror.apply_changed_issues([issue()])
    mirror.apply_changed_issues([issue(updated="2026-03-10T11:00:00.000Z", title="Renamed")])
    assert [item["title"] for item in mirror.issues()] == ["Renamed"]


def test_archived_update_removes_issue(mirror):
    mirror.apply_changed_issues([issue()])
    mirror.apply_changed_issues([issue(updated="2026-03-10T11:00:00.000Z", archivedAt="2026-03-10T11:00:00.000Z")])
    assert mirror.issues() == []


def test_trashed_update_removes_issue(mirror):
    mirror.apply_changed_issues([issue()])
    mirror.apply_changed_issues([issue(updated="2026-03-10T11:00:00.000Z", trashed=True)])
    assert mirror.issue("i1") is None


def test_reconcile_removes_issues_linear_no_longer_returns(mirror):
    mirror.apply_changed_issues([issue("i1"), issue("i2")])
    removed = mirror.reconcile({"i2"})
    assert removed == ["i1"]
    assert mirror.issue_ids() == {"i2"}


def test_cursor_overlap_replay_is_harmless(mirror):
    batch = [issue("i1"), issue("i2", updated="2026-03-10T10:05:00.000Z")]
    mirror.apply_changed_issues(batch)
    assert mirror.apply_changed_issues(batch) == 0
    assert mirror.issue_ids() == {"i1", "i2"}
    assert mirror.cursor == "2026-03-10T10:05:00.000Z"


def test_state_survives_reload(tmp_path):
    path = tmp_path / "mirror.json"
    first = LinearMirror(path)
    first.apply_changed_issues([issue()])
    first.mark_seen(["n1"])
    second = LinearMirror(path)
    assert second.issue("i1")["title"] == "Issue i1"
    assert second.seen_ids() == {"n1"}


def test_crash_mid_write_keeps_previous_file(tmp_path, monkeypatch):
    path = tmp_path / "mirror.json"
    mirror = LinearMirror(path)
    mirror.apply_changed_issues([issue()])
    before = path.read_text(encoding="utf-8")

    def crash(*_args, **_kwargs):
        raise OSError("disk went away")

    monkeypatch.setattr(os, "replace", crash)
    with pytest.raises(OSError):
        mirror.apply_changed_issues([issue(updated="2026-03-10T12:00:00.000Z", title="Lost")])
    assert path.read_text(encoding="utf-8") == before
    assert json.loads(before)["issues"]["i1"]["title"] == "Issue i1"
    assert [name for name in os.listdir(tmp_path) if name.endswith(".tmp")] == []


def test_corrupt_file_starts_empty_instead_of_crashing(tmp_path):
    path = tmp_path / "mirror.json"
    path.write_text("{not json", encoding="utf-8")
    assert LinearMirror(path).issues() == []


def test_pending_edit_survives_a_stale_poll(mirror):
    mirror.apply_changed_issues([issue()])
    mirror.apply_edit_result(issue(updated="2026-03-10T12:00:00.000Z", title="Edited"), ["title"])
    mirror.apply_changed_issues([issue(updated="2026-03-10T11:00:00.000Z", title="Stale")])
    assert mirror.issue("i1")["title"] == "Edited"
    assert mirror.has_pending_edit("i1")


def test_pending_edit_clears_once_linear_passes_it(mirror):
    mirror.apply_edit_result(issue(updated="2026-03-10T12:00:00.000Z", title="Edited"), ["title"])
    mirror.apply_changed_issues([issue(updated="2026-03-10T12:30:00.000Z", title="Changed in Linear")])
    assert mirror.issue("i1")["title"] == "Changed in Linear"
    assert not mirror.has_pending_edit("i1")


def test_mirror_file_never_contains_unrelated_keys(mirror):
    mirror.apply_changed_issues([issue()])
    stored = json.loads(mirror.path.read_text(encoding="utf-8"))
    assert "api_key" not in json.dumps(stored).lower()
