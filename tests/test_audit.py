from __future__ import annotations

from agent_room.redact import redact


def test_redact_nested_secrets():
    cleaned = redact(
        {
            "webhook_url": "https://example.invalid/routine",
            "webhook_key": "abc123",
            "token": "room-secret",
            "nested": {"authorization": "Bearer abc", "ok": True},
            "note": "token=should-hide and Bearer hunter2",
        }
    )
    assert cleaned["webhook_url"] == "https://example.invalid/routine"
    assert cleaned["webhook_key"] == "[redacted]"
    assert cleaned["token"] == "[redacted]"
    assert cleaned["nested"]["authorization"] == "[redacted]"
    assert cleaned["nested"]["ok"] is True
    assert "[redacted]" in cleaned["note"]
    assert "hunter2" not in cleaned["note"]
    assert "should-hide" not in cleaned["note"]


def test_audit_redacts_when_written(client, auth, app):
    app.state.db.insert_audit(
        event_type="test_secret",
        actor="operator",
        room_id="main",
        details={"webhook_key": "super-secret-webhook-key", "ok": 1},
    )
    events = client.get("/api/rooms/main/audit", headers=auth).json()["events"]
    match = next(e for e in events if e["event_type"] == "test_secret")
    assert match["details"]["webhook_key"] == "[redacted]"
    assert match["details"]["ok"] == 1
    dumped = str(events)
    assert "super-secret-webhook-key" not in dumped


def test_handoff_is_logged(client, auth):
    client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@echo ping"},
    )
    events = client.get("/api/rooms/main/audit", headers=auth).json()["events"]
    types = [e["event_type"] for e in events]
    assert types.count("handoff") >= 1
    handoff = next(e for e in events if e["event_type"] == "handoff")
    assert handoff["details"]["to"] == "echo"
    assert handoff["actor"] == "operator"
