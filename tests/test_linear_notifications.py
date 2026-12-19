"""Linear inbox notifications: notify once, seen-state, quiet hours, type filter, routes."""

from datetime import datetime

import pytest

from linear_overlay_helpers import make_service, running_overlay
from todo_app.linear.fake_source import FakeLinearSource
from todo_app.linear.mirror import LinearMirror
from todo_app.linear.notifications import (
    InAppSink,
    NotificationCenter,
    NotificationSink,
    OsascriptBannerSink,
    badge_title,
    in_quiet_hours,
)
from todo_app.linear.runtime import LinearService

DAYTIME = datetime(2026, 3, 10, 12, 0)
NIGHT = datetime(2026, 3, 10, 23, 30)


class RecordingSink(NotificationSink):
    def __init__(self):
        self.banners = []

    def deliver(self, title, subtitle, body):
        self.banners.append((title, subtitle, body))


def build(tmp_path, now=DAYTIME):
    source = FakeLinearSource()
    mirror = LinearMirror(tmp_path / "mirror.json")
    sink = RecordingSink()
    clock = {"now": now}
    center = NotificationCenter(mirror, [sink], local_now=lambda: clock["now"])
    service = LinearService(source, mirror, notifications=center)
    service.worker.run_once()
    return source, mirror, sink, center, service, clock


def test_existing_inbox_is_recorded_without_banners(tmp_path):
    _, _, sink, center, _, _ = build(tmp_path)
    assert sink.banners == []
    assert center.unseen_count() == 3  # notif-4 is already read in Linear


def test_new_notification_banners_once_even_across_restarts(tmp_path):
    source, _, sink, _, service, _ = build(tmp_path)
    source.add_notification("notif-new", "issueAssignedToYou", "issue-per-8")
    service.worker.run_once()
    service.worker.run_once()
    assert len(sink.banners) == 1
    assert "PER-8" in sink.banners[0][1]

    restarted_sink = RecordingSink()
    restarted = NotificationCenter(LinearMirror(tmp_path / "mirror.json"), [restarted_sink], local_now=lambda: DAYTIME)
    LinearService(source, restarted.mirror, notifications=restarted).worker.run_once()
    assert restarted_sink.banners == []


def test_seen_stays_seen(tmp_path):
    _, mirror, _, center, service, _ = build(tmp_path)
    service.mark_seen(["notif-1"])
    service.worker.run_once()
    reloaded = NotificationCenter(LinearMirror(mirror.path), [], local_now=lambda: DAYTIME)
    items = {item["id"]: item for item in reloaded.inbox_payload()["notifications"]}
    assert items["notif-1"]["seen"] is True
    assert reloaded.unseen_count() == 2


def test_quiet_hours_hold_banners_but_count_in_badge(tmp_path):
    source, _, sink, center, service, clock = build(tmp_path, now=NIGHT)
    source.add_notification("notif-night", "issueMention", "issue-per-5")
    service.worker.run_once()
    assert sink.banners == []
    assert center.unseen_count() == 4
    clock["now"] = DAYTIME
    service.worker.run_once()
    assert len(sink.banners) == 1


def test_filtered_types_do_not_banner_but_reach_inbox(tmp_path):
    source, _, sink, center, service, _ = build(tmp_path)
    source.add_notification("notif-react", "issueEmojiReaction", "issue-per-5")
    service.worker.run_once()
    assert sink.banners == []
    assert "notif-react" in {item["id"] for item in center.inbox_payload()["notifications"]}


def test_comment_banners_only_on_issues_assigned_to_me(tmp_path):
    source, _, sink, _, service, _ = build(tmp_path)
    source.add_notification("c-mine", "issueNewComment", "issue-per-5")
    source.add_notification("c-theirs", "issueNewComment", "issue-wrk-9")
    service.worker.run_once()
    assert len(sink.banners) == 1 and "PER-5" in sink.banners[0][1]


def test_quiet_hours_window_wraps_midnight():
    assert in_quiet_hours(NIGHT, "21:00", "07:30")
    assert in_quiet_hours(datetime(2026, 3, 10, 6, 0), "21:00", "07:30")
    assert not in_quiet_hours(DAYTIME, "21:00", "07:30")


def test_osascript_banner_passes_text_as_arguments():
    calls = []
    OsascriptBannerSink(runner=lambda argv, **_: calls.append(argv)).deliver("Linear", "PER-1", 'Say "hi" & quit')
    argv = calls[0]
    assert argv[:2] == ["osascript", "-e"]
    assert 'Say "hi" & quit' not in argv[2]
    assert argv[3:] == ["Linear", "PER-1", 'Say "hi" & quit']


def test_in_app_sink_notifies_listeners():
    sink = InAppSink()
    hits = []
    sink.listeners.append(lambda: hits.append(1))
    sink.deliver("t", "s", "b")
    assert hits == [1]


def test_badge_title():
    assert badge_title(0) == "Todos"
    assert badge_title(3) == "Todos · 3"


def test_notification_routes_list_and_mark_seen(tmp_path):
    _, mirror, _, center, service, _ = build(tmp_path)
    with running_overlay(tmp_path, service) as (client, _):
        _, before = client.get("/api/linear/notifications")
        status, _ = client.request("POST", "/api/linear/notifications/seen", body={"ids": ["notif-1"]})
        _, after = client.get("/api/linear/notifications")
        refused, _ = client.request(
            "POST", "/api/linear/notifications/seen", body={"ids": ["notif-2"]}, headers={"Origin": "https://evil.example"}
        )
    assert before["unseen_count"] == 3 and status == 200
    assert after["unseen_count"] == 2
    assert refused == 403
    first = before["notifications"][0]
    assert set(first) == {"id", "type", "title", "subtitle", "identifier", "url", "created_at", "seen"}
    assert first["url"].startswith("https://linear.app/")
