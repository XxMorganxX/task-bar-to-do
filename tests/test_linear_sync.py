"""LinearSyncWorker: full and incremental sync, reconcile, backoff, status, debounce."""

import pytest

from todo_app.linear import config
from todo_app.linear.fake_source import FakeLinearSource
from todo_app.linear.interface import LinearSourceError
from todo_app.linear.mirror import LinearMirror
from todo_app.linear.sync import LinearSyncWorker, cursor_with_overlap


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def setup(tmp_path):
    source = FakeLinearSource()
    mirror = LinearMirror(tmp_path / "mirror.json")
    clock = Clock()
    return source, mirror, clock, LinearSyncWorker(source, mirror, clock=clock)


def test_first_sync_is_full_and_fills_mirror(setup):
    source, mirror, _, worker = setup
    assert worker.run_once() is True
    assert mirror.issue_ids() == set(source.issues)
    assert mirror.viewer()["id"] == "user-me"
    assert "fetch_changed_issues:full" in source.calls
    assert worker.status()["state"] == "ok"


def test_later_sync_is_incremental_and_picks_up_changes(setup):
    source, mirror, clock, worker = setup
    worker.run_once()
    source.touch("issue-per-2", title="Book the dentist for Friday")
    clock.now += config.POLL_INTERVAL_SECONDS
    worker.run_once()
    assert source.calls[-2] == "fetch_changed_issues:since"
    assert mirror.issue("issue-per-2")["title"] == "Book the dentist for Friday"


def test_archived_issue_leaves_mirror_on_next_tick(setup):
    source, mirror, clock, worker = setup
    worker.run_once()
    source.touch("issue-per-2", archivedAt="2026-03-10T10:00:00.000Z")
    clock.now += config.POLL_INTERVAL_SECONDS
    worker.run_once()
    assert mirror.issue("issue-per-2") is None


def test_periodic_reconcile_drops_deleted_issues(setup):
    source, mirror, clock, worker = setup
    worker.run_once()
    del source.issues["issue-per-8"]  # permanently deleted: never arrives as an update
    clock.now += config.FULL_RECONCILE_INTERVAL_SECONDS
    worker.run_once()
    assert "fetch_all_issue_ids" in source.calls
    assert mirror.issue("issue-per-8") is None


def test_failure_sets_error_status_and_backs_off_exponentially(setup):
    source, _, _, worker = setup
    source.fail_with = LinearSourceError("Linear API returned HTTP 503.")
    assert worker.run_once() is False
    status = worker.status()
    assert status["state"] == "error"
    assert status["last_error"] == "Linear API returned HTTP 503."
    first = worker.next_run_in
    worker.run_once()
    assert first == config.BACKOFF_INITIAL_SECONDS
    assert worker.next_run_in == 2 * config.BACKOFF_INITIAL_SECONDS


def test_backoff_respects_linear_retry_after(setup):
    source, _, _, worker = setup
    source.fail_with = LinearSourceError("rate limited", retry_after=700)
    worker.run_once()
    assert worker.next_run_in == 700


def test_unexpected_exception_never_escapes(setup):
    source, _, _, worker = setup
    source.fail_with = RuntimeError("boom")  # type: ignore[assignment]
    assert worker.run_once() is False
    assert worker.status()["state"] == "error"


def test_recovery_clears_error(setup):
    source, _, _, worker = setup
    source.fail_with = LinearSourceError("down")
    worker.run_once()
    source.fail_with = None
    assert worker.run_once() is True
    assert worker.status()["last_error"] is None
    assert worker.next_run_in == config.POLL_INTERVAL_SECONDS


def test_sync_now_debounces(setup):
    _, _, clock, worker = setup
    assert worker.sync_now() is True
    clock.now += config.SYNC_NOW_DEBOUNCE_SECONDS - 1
    assert worker.sync_now() is False
    clock.now += 2
    assert worker.sync_now() is True


def test_cursor_overlap_goes_back_two_minutes():
    assert cursor_with_overlap("2026-03-10T10:02:00.000Z") == "2026-03-10T10:00:00.000Z"


def test_worker_thread_starts_and_stops(tmp_path):
    source = FakeLinearSource()
    worker = LinearSyncWorker(source, LinearMirror(tmp_path / "mirror.json"))
    worker.start()
    worker.stop(timeout=2)
    assert worker._thread is None


def test_linear_check_reports_no_drift_after_sync(setup):
    from todo_app.linear.check import run

    source, mirror, _, worker = setup
    worker.run_once()
    lines = []
    assert run(source=source, mirror=mirror, out=lines.append) == 0
    assert "No drift" in lines[-1]


def test_linear_check_exits_non_zero_on_drift(setup):
    from todo_app.linear.check import run

    source, mirror, _, worker = setup
    worker.run_once()
    source.touch("issue-per-2", title="Changed behind the mirror's back")
    lines = []
    assert run(source=source, mirror=mirror, out=lines.append) == 1
    assert any("PER-2 title" in line for line in lines)


def test_linear_check_explains_when_disabled(monkeypatch):
    from todo_app.linear import check

    monkeypatch.setattr(check.runtime, "is_enabled", lambda: False)
    lines = []
    assert check.run(out=lines.append) == 2
    assert "LINEAR_SYNC_ENABLED" in lines[0]
