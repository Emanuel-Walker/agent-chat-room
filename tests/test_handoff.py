from __future__ import annotations

from agent_room.adapters.base import AdapterRegistry
from agent_room.models import AdapterResult
from agent_room.routing import Router


class ScriptedAdapter:
    kind = "scripted"

    def handle(self, context):
        return AdapterResult(reply=str(context.agent_config.get("reply") or "ok"))


def _install(app, specs, max_hops=3):
    app.state.router.adapters.register(ScriptedAdapter())
    app.state.router.max_hops = max_hops
    app.state.db.seed_headless_agents(specs)


def test_agent_to_agent_handoff(client, auth, app):
    _install(
        app,
        [
            {"id": "alpha", "name": "alpha", "kind": "scripted", "reply": "please help @beta"},
            {"id": "beta", "name": "beta", "kind": "scripted", "reply": "beta is done"},
        ],
    )
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@alpha take this"},
    )
    assert res.status_code == 200
    data = res.json()
    authors = [m["author"] for m in data["replies"]]
    bodies = [m["body"] for m in data["replies"]]
    assert authors == ["alpha", "beta"]
    assert "please help @beta" in bodies
    assert "beta is done" in bodies
    events = client.get("/api/rooms/main/audit", headers=auth).json()["events"]
    types = [e["event_type"] for e in events]
    assert types.count("handoff") >= 2


def test_hop_limit_stops_loop(client, auth, app):
    _install(
        app,
        [
            {"id": "alpha", "name": "alpha", "kind": "scripted", "reply": "loop @beta"},
            {"id": "beta", "name": "beta", "kind": "scripted", "reply": "loop @alpha"},
        ],
        max_hops=2,
    )
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@alpha start"},
    )
    assert res.status_code == 200
    replies = res.json()["replies"]
    authors = [m["author"] for m in replies]
    # hop 0: alpha, hop 1: beta, hop 2: limit note. No second alpha.
    assert authors == ["alpha", "beta", "system"]
    assert "hop limit" in replies[-1]["body"]
    events = client.get("/api/rooms/main/audit", headers=auth).json()["events"]
    assert any(e["event_type"] == "handoff_limit" for e in events)


def test_self_mention_does_not_loop(client, auth, app):
    _install(app, [{"id": "alpha", "name": "alpha", "kind": "scripted", "reply": "I am @alpha still"}])
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@alpha hi"},
    )
    assert res.status_code == 200
    authors = [m["author"] for m in res.json()["replies"]]
    assert authors == ["alpha"]


def test_failed_headless_does_not_fan_out(client, auth, app, settings, python_bin):
    stub = settings.project_root / "scripts" / "headless_stub.py"
    app.state.db.seed_headless_agents(
        [
            {
                "id": "codex",
                "name": "codex",
                "kind": "headless",
                "command": [python_bin, str(stub), "--login-error"],
                "cwd": str(settings.scratch_root / "codex"),
                "timeout_seconds": 8,
            }
        ]
    )
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@codex ping"},
    )
    assert res.status_code == 200
    authors = [m["author"] for m in res.json()["replies"]]
    assert authors == ["codex"]
    body = res.json()["replies"][0]["body"].lower()
    assert "codex login" in body
    assert "echo:" not in body
