from __future__ import annotations

from conftest import TEST_PIN

PIN = {"pin": TEST_PIN}


def _hold(client, auth, text="notify test"):
    return client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": f"@echo please help outbound: {text}"},
    )


def test_outbound_is_held(client, auth):
    res = _hold(client, auth)
    assert res.status_code == 200
    data = res.json()
    assert data["replies"][0]["body"] == "echo: please help"
    assert len(data["approvals"]) == 1
    item = data["approvals"][0]
    assert item["status"] == "pending"
    assert item["summary"] == "notify test"
    assert item["action_type"] == "notify"

    listed = client.get("/api/rooms/main/approvals?status=pending", headers=auth)
    assert listed.status_code == 200
    assert listed.json()["approvals"][0]["id"] == item["id"]


def test_approve_records_but_does_not_execute(client, auth):
    held = _hold(client, auth, "ping the outside").json()["approvals"][0]
    res = client.post(f"/api/approvals/{held['id']}/approve", headers=auth, json=PIN)
    assert res.status_code == 200
    data = res.json()
    assert data["approval"]["status"] == "approved"
    assert data["executed"] is False
    assert "Nothing was sent" in data["message"]["body"]

    again = client.post(f"/api/approvals/{held['id']}/approve", headers=auth, json=PIN)
    assert again.status_code == 409


def test_reject_outbound(client, auth):
    held = _hold(client, auth, "do not send").json()["approvals"][0]
    res = client.post(f"/api/approvals/{held['id']}/reject", headers=auth, json={"decided_by": "operator"})
    assert res.status_code == 200
    assert res.json()["approval"]["status"] == "rejected"
    assert res.json()["executed"] is False

    pending = client.get("/api/rooms/main/approvals?status=pending", headers=auth).json()
    assert pending["approvals"] == []


def test_approve_missing(client, auth):
    res = client.post("/api/approvals/does-not-exist/approve", headers=auth, json=PIN)
    assert res.status_code == 404


def test_full_relay_flow(client, auth):
    hello = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "hello room"},
    )
    assert hello.status_code == 200

    mention = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@echo hello agents outbound: notify test"},
    )
    assert mention.status_code == 200
    payload = mention.json()
    assert payload["replies"][0]["body"] == "echo: hello agents"
    approval_id = payload["approvals"][0]["id"]
    assert payload["approvals"][0]["status"] == "pending"

    decided = client.post(f"/api/approvals/{approval_id}/approve", headers=auth, json=PIN)
    assert decided.status_code == 200
    assert decided.json()["approval"]["status"] == "approved"
    assert decided.json()["executed"] is False

    events = client.get("/api/rooms/main/audit", headers=auth).json()["events"]
    types = [e["event_type"] for e in events]
    assert "message_posted" in types
    assert "handoff" in types
    assert "agent_reply" in types
    assert "outbound_held" in types
    assert "outbound_approved" in types
