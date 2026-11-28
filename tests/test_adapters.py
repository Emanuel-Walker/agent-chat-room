from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from agent_room.db import Database


def test_cli_adapter_runs_configured_command(client, auth):
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@cli summarize this thread"},
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data["replies"]) == 1
    assert data["replies"][0]["author"] == "cli"
    assert data["replies"][0]["body"].startswith("cli:")
    assert "summarize this thread" in data["replies"][0]["body"]
    assert data["approvals"] == []


def test_cli_timeout(client, auth, app, python_bin):
    db: Database = app.state.db
    agent = db.get_agent_by_name("main", "cli")
    db.update_agent_config(
        agent.id,
        {
            "command": [python_bin, "-c", "import time; time.sleep(30)"],
            "timeout_seconds": 0.2,
        },
    )
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@cli take your time"},
    )
    assert res.status_code == 200
    assert res.json()["replies"][0]["body"] == "CLI agent timed out."


def test_grok_adapter_does_not_call_webhook(client, auth, app):
    hits = {"count": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            hits["count"] += 1
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, fmt, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/routine"
        db: Database = app.state.db
        agent = db.get_agent_by_name("main", "grok")
        db.update_agent_config(
            agent.id,
            {"webhook_url": url, "webhook_key": "super-secret-webhook-key", "enabled": True},
        )
        res = client.post(
            "/api/rooms/main/messages",
            headers=auth,
            params={"wait": True},
            json={"author": "operator", "body": "@grok please take this hand-off"},
        )
        assert res.status_code == 200
        body = res.json()["replies"][0]["body"]
        assert "No webhook was called" in body
        assert "super-secret-webhook-key" not in body
        assert hits["count"] == 0
    finally:
        server.shutdown()
        server.server_close()


def _grok_with_key(db: Database, key: str = "inbound-key-for-tests"):
    agent = db.get_agent_by_name("main", "grok")
    db.update_agent_config(agent.id, dict(agent.config, inbound_key=key))
    return agent, {"Authorization": f"Bearer {key}"}


def test_inbound_callback_posts_agent_reply(client, auth, app):
    db: Database = app.state.db
    agent, key = _grok_with_key(db)
    res = client.post(
        f"/api/inbound/agents/{agent.id}",
        headers=key,
        json={"body": "Grok Bot is in the room"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["message"]["author"] == "grok"
    assert data["message"]["body"] == "Grok Bot is in the room"
    assert data["approvals"] == []


def test_inbound_can_hold_outbound(client, auth, app):
    db: Database = app.state.db
    agent, key = _grok_with_key(db)
    res = client.post(
        f"/api/inbound/agents/{agent.id}",
        headers=key,
        json={
            "body": "I would like to send a note",
            "outbound_type": "email",
            "outbound_summary": "send a note to the operator",
        },
    )
    assert res.status_code == 200
    assert len(res.json()["approvals"]) == 1
    assert res.json()["approvals"][0]["status"] == "pending"
    assert res.json()["approvals"][0]["summary"] == "send a note to the operator"


def test_inbound_accepts_dedicated_key(client, app):
    db: Database = app.state.db
    agent = db.get_agent_by_name("main", "grok")
    config = dict(agent.config)
    config["inbound_key"] = "inbound-key-for-tests"
    db.update_agent_config(agent.id, config)
    res = client.post(
        f"/api/inbound/agents/{agent.id}",
        headers={"Authorization": "Bearer inbound-key-for-tests"},
        json={"body": "reply through the dedicated key"},
    )
    assert res.status_code == 200
    assert res.json()["message"]["body"] == "reply through the dedicated key"


def test_inbound_rejects_bad_key(client, app):
    db: Database = app.state.db
    agent = db.get_agent_by_name("main", "grok")
    res = client.post(
        f"/api/inbound/agents/{agent.id}",
        headers={"Authorization": "Bearer wrong"},
        json={"body": "should fail"},
    )
    assert res.status_code == 401
