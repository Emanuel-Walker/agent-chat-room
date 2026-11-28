"""Room fix (Nov 26, 2026): auth hardening, history paging, @all roll call, agent roles."""

from __future__ import annotations

import pytest

from agent_room.routing import parse_mentions

DATA_ROUTES = [
    "/api/health",
    "/api/rooms",
    "/api/rooms/main",
    "/api/rooms/main/messages",
    "/api/rooms/main/agents",
    "/api/rooms/main/jobs",
    "/api/rooms/main/approvals",
    "/api/rooms/main/audit",
    "/api/rooms/main/events",
]


@pytest.mark.parametrize("path", DATA_ROUTES)
def test_every_data_route_needs_a_token(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong-token-value-123456789"}).status_code == 401


@pytest.mark.parametrize("path", DATA_ROUTES[:-1])
def test_token_in_query_string_is_refused(client, path, auth):
    # Why: tokens in URLs end up in server logs and browser history.
    token = auth["Authorization"].split(" ", 1)[1]
    assert client.get(path, params={"token": token}).status_code == 401


def test_posting_and_deciding_need_a_token(client):
    assert client.post("/api/rooms/main/messages", json={"body": "hi"}).status_code == 401
    assert client.post("/api/approvals/x/approve").status_code == 401
    assert client.post("/api/approvals/x/reject").status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_not_public(client, path):
    assert client.get(path).status_code == 404


def test_api_responses_are_not_cached(client, auth):
    res = client.get("/api/rooms/main/messages", headers=auth)
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/health").headers["cache-control"] == "no-store"


def _post(client, auth, body):
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": body},
    )
    assert res.status_code == 200
    return res.json()


def test_history_returns_newest_page_in_order(client, auth):
    for i in range(7):
        _post(client, auth, f"note {i}")
    res = client.get("/api/rooms/main/messages", headers=auth, params={"limit": 3})
    data = res.json()
    bodies = [m["body"] for m in data["messages"]]
    assert bodies == ["note 4", "note 5", "note 6"]
    assert data["has_more"] is True


def test_history_pages_backwards_with_before(client, auth):
    for i in range(5):
        _post(client, auth, f"page {i}")
    first = client.get("/api/rooms/main/messages", headers=auth, params={"limit": 2}).json()
    oldest_id = first["messages"][0]["id"]
    older = client.get(
        "/api/rooms/main/messages", headers=auth, params={"limit": 2, "before": oldest_id}
    ).json()
    assert [m["body"] for m in older["messages"]] == ["page 1", "page 2"]


def test_db_list_messages_returns_newest_not_oldest(app):
    db = app.state.db
    for i in range(10):
        db.insert_message(room_id="main", author="op", author_kind="human", body=f"m{i}")
    bodies = [m.body for m in db.list_messages("main", limit=3) if m.author == "op"]
    assert bodies == ["m7", "m8", "m9"]


def test_audit_list_is_limited(client, auth):
    for i in range(6):
        _post(client, auth, f"audit {i}")
    res = client.get("/api/rooms/main/audit", headers=auth, params={"limit": 2})
    assert len(res.json()["events"]) == 2


def test_all_mention_is_parsed_in_any_case():
    assert parse_mentions("hey @ALL check in") == ["all"]
    assert parse_mentions("@All") == ["all"]


def test_all_roll_call_reaches_every_enabled_agent(client, auth, app):
    data = _post(client, auth, "Morning @All")
    replies = [m for m in data["replies"] if m["author_kind"] == "agent"]
    authors = sorted(m["author"] for m in replies)
    # Seeded agents: echo and cli are enabled, grok is disabled.
    assert authors == ["cli", "echo"]
    assert data["unknown"] == []
    for reply in replies:
        lines = reply["body"].strip().splitlines()
        assert 1 <= len(lines) <= 2
        assert reply["author"] in reply["body"]
        assert "online" in reply["body"] or "offline" in reply["body"]


def test_all_roll_call_names_roles_and_leaks_nothing(client, auth, app, settings):
    app.state.db.seed_headless_agents(
        [
            {"name": "codex", "kind": "headless", "command": ["/bin/true"], "cwd": "/home/secret/repo"},
            {"name": "hermes", "kind": "headless", "command": ["/bin/true"], "enabled": False},
        ]
    )
    data = _post(client, auth, "@all")
    by_author = {m["author"]: m["body"] for m in data["replies"] if m["author_kind"] == "agent"}
    assert "codex" in by_author
    assert "hermes" not in by_author
    assert "builder" in by_author["codex"]
    for body in by_author.values():
        assert "/" not in body
        assert "secret" not in body
        assert "@" not in body


def test_all_from_an_agent_does_not_fan_out(app):
    runner = app.state.runner
    msg = app.state.db.insert_message(room_id="main", author="codex", author_kind="agent", body="@all hi")
    result = runner.enqueue(msg, actor="codex", hop=1)
    assert result["replies"] == [] and result["jobs"] == []


def test_agents_list_includes_roles(client, auth, app):
    app.state.db.seed_headless_agents([{"name": "muse", "kind": "headless", "command": ["/bin/true"]}])
    agents = {a["name"]: a for a in client.get("/api/rooms/main/agents", headers=auth).json()["agents"]}
    assert agents["muse"]["role"] == "creative"
    assert agents["echo"]["role"] == "test agent"
