"""LinearGraphQLSource request shape, pagination and rate limits, over a fake transport."""

import json

import pytest

from todo_app.linear import config
from todo_app.linear.graphql_source import LinearGraphQLSource
from todo_app.linear.interface import LinearSourceError

KEY = "lin_api_TESTKEY000"


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, url, body, headers, timeout):
        self.requests.append({"url": url, "body": json.loads(body), "headers": headers})
        status, response_headers, payload = self.responses.pop(0)
        return status, response_headers, json.dumps(payload).encode()


def page(ids, has_next, cursor=None):
    return {"data": {"issues": {"nodes": [{"id": issue_id} for issue_id in ids], "pageInfo": {"hasNextPage": has_next, "endCursor": cursor}}}}


def test_auth_header_is_the_raw_key_without_bearer():
    transport = FakeTransport([(200, {}, {"data": {"viewer": {"id": "u1", "name": "Sam"}}})])
    LinearGraphQLSource(KEY, transport=transport).viewer()
    request = transport.requests[0]
    assert request["url"] == "https://api.linear.app/graphql"
    assert request["headers"]["Authorization"] == KEY
    assert "Bearer" not in request["headers"]["Authorization"]


def test_incremental_fetch_filters_on_updated_at_and_includes_archived():
    transport = FakeTransport([(200, {}, page(["a"], False))])
    LinearGraphQLSource(KEY, transport=transport).fetch_changed_issues("2026-03-10T10:00:00.000Z")
    variables = transport.requests[0]["body"]["variables"]
    assert variables["filter"] == {"updatedAt": {"gt": "2026-03-10T10:00:00.000Z"}}
    assert variables["includeArchived"] is True
    assert variables["first"] == config.PAGE_SIZE


def test_full_fetch_has_no_filter_and_skips_archived():
    transport = FakeTransport([(200, {}, page(["a"], False))])
    LinearGraphQLSource(KEY, transport=transport).fetch_changed_issues(None)
    variables = transport.requests[0]["body"]["variables"]
    assert "filter" not in variables and variables["includeArchived"] is False


def test_pagination_follows_end_cursor():
    transport = FakeTransport([(200, {}, page(["a", "b"], True, "c1")), (200, {}, page(["c"], False))])
    ids = LinearGraphQLSource(KEY, transport=transport).fetch_all_issue_ids()
    assert ids == {"a", "b", "c"}
    assert transport.requests[0]["body"]["variables"]["after"] is None
    assert transport.requests[1]["body"]["variables"]["after"] == "c1"


def test_update_issue_sends_issue_update_with_input():
    issue = {"id": "i1", "title": "New"}
    transport = FakeTransport([(200, {}, {"data": {"issueUpdate": {"success": True, "issue": issue}}})])
    result = LinearGraphQLSource(KEY, transport=transport).update_issue("i1", {"title": "New", "dueDate": None})
    body = transport.requests[0]["body"]
    assert "issueUpdate(id: $id, input: $input)" in body["query"]
    assert body["variables"] == {"id": "i1", "input": {"title": "New", "dueDate": None}}
    assert result == issue


def test_update_issue_refuses_fields_outside_the_allowlist():
    with pytest.raises(ValueError):
        LinearGraphQLSource(KEY, transport=FakeTransport([])).update_issue("i1", {"description": "x"})


def test_rate_limited_response_raises_with_retry_after_and_blocks_next_call():
    clock = [1000.0]
    headers = {"X-RateLimit-Requests-Remaining": "0", "X-RateLimit-Requests-Reset": str(int((1000 + 60) * 1000))}
    payload = {"errors": [{"message": "Rate limit exceeded", "extensions": {"code": "RATELIMITED"}}]}
    transport = FakeTransport([(400, headers, payload)])
    source = LinearGraphQLSource(KEY, transport=transport, clock=lambda: clock[0])
    with pytest.raises(LinearSourceError) as first:
        source.viewer()
    assert first.value.retry_after == pytest.approx(60, abs=1)
    with pytest.raises(LinearSourceError):
        source.viewer()  # still inside the window: no network call
    assert len(transport.requests) == 1


def test_low_remaining_budget_pauses_before_linear_refuses():
    clock = [1000.0]
    headers = {"X-RateLimit-Requests-Remaining": "3", "X-RateLimit-Requests-Reset": str(int((1000 + 30) * 1000))}
    transport = FakeTransport([(200, headers, {"data": {"viewer": {"id": "u1"}}})])
    source = LinearGraphQLSource(KEY, transport=transport, clock=lambda: clock[0])
    assert source.viewer() == {"id": "u1"}
    with pytest.raises(LinearSourceError) as paused:
        source.viewer()
    assert paused.value.retry_after == pytest.approx(30, abs=1)
    clock[0] = 1031.0
    transport.responses.append((200, {}, {"data": {"viewer": {"id": "u1"}}}))
    assert source.viewer() == {"id": "u1"}


def test_errors_never_contain_the_key():
    payload = {"errors": [{"message": f"bad token {KEY}"}]}
    transport = FakeTransport([(200, {}, payload)])
    with pytest.raises(LinearSourceError) as error:
        LinearGraphQLSource(KEY, transport=transport).viewer()
    assert KEY not in str(error.value)


def test_unauthorized_is_reported_plainly():
    transport = FakeTransport([(401, {}, {"errors": [{"message": "Authentication required"}]})])
    with pytest.raises(LinearSourceError) as error:
        LinearGraphQLSource(KEY, transport=transport).viewer()
    assert "401" in str(error.value)


def test_teams_query_stays_inside_linears_complexity_limit():
    # Linear refused teams(first: 100) x states(first: 100) live with "Query too complex".
    # Nested connections multiply, so the worst-case node count must stay well under 10,000.
    import re

    transport = FakeTransport([(200, {}, {"data": {"teams": {"nodes": []}}})])
    LinearGraphQLSource(KEY, transport=transport).fetch_teams()
    request = transport.requests[0]["body"]
    states_first = int(re.search(r"states\(first:\s*(\d+)\)", request["query"]).group(1))
    assert request["variables"]["first"] * states_first <= 2500
