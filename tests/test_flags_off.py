"""REQUIRE_APPROVER_PIN and INBOUND_REQUIRE_AGENT_KEY are off by default.

The room is private to your computer, so the room token alone can approve and can post inbound.
"""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from agent_room.app import create_app
from conftest import TEST_TOKEN

AUTH = {"Authorization": f"Bearer {TEST_TOKEN}"}
KEY = "inbound-key-for-tests-0123456789"  # gitleaks:allow (fake test value)


@pytest.fixture
def relaxed(settings):
    with TestClient(create_app(replace(settings, require_approver_pin=False, inbound_require_agent_key=False))) as c:
        yield c


def _held(c):
    res = c.post("/api/rooms/main/messages", headers=AUTH, params={"wait": True},
                 json={"author": "operator", "body": "@echo hi outbound: notify test"})
    return res.json()["approvals"][0]


def test_defaults_are_off(monkeypatch, tmp_path):
    from agent_room.config import load_settings

    monkeypatch.delenv("REQUIRE_APPROVER_PIN", raising=False)
    monkeypatch.delenv("INBOUND_REQUIRE_AGENT_KEY", raising=False)
    s = load_settings(room_token="x" * 40, data_dir=tmp_path)
    assert s.require_approver_pin is False
    assert s.inbound_require_agent_key is False


def test_env_flags_turn_both_on(monkeypatch, tmp_path):
    from agent_room.config import load_settings

    monkeypatch.setenv("REQUIRE_APPROVER_PIN", "1")
    monkeypatch.setenv("INBOUND_REQUIRE_AGENT_KEY", "true")
    s = load_settings(room_token="x" * 40, data_dir=tmp_path)
    assert s.require_approver_pin is True
    assert s.inbound_require_agent_key is True


def test_approve_without_pin_works(relaxed):
    held = _held(relaxed)
    res = relaxed.post(f"/api/approvals/{held['id']}/approve", headers=AUTH, json={})
    assert res.status_code == 200
    assert res.json()["approval"]["status"] == "approved"
    assert res.json()["approval"]["decided_by"] == "operator"
    assert res.json()["executed"] is False


def test_approve_still_needs_room_token(relaxed):
    held = _held(relaxed)
    assert relaxed.post(f"/api/approvals/{held['id']}/approve", json={}).status_code == 401


def test_approve_works_even_with_no_pin_configured(settings):
    app = create_app(replace(settings, approver_pin_hash="", require_approver_pin=False))
    with TestClient(app) as c:
        held = _held(c)
        assert c.post(f"/api/approvals/{held['id']}/approve", headers=AUTH).status_code == 200


def test_health_reports_pin_not_required(relaxed):
    assert relaxed.get("/api/health", headers=AUTH).json()["approver_pin_required"] is False


def test_health_reports_pin_required_in_strict_mode(client, auth):
    assert client.get("/api/health", headers=auth).json()["approver_pin_required"] is True


def test_inbound_accepts_room_token(relaxed):
    agent = relaxed.app.state.db.get_agent_by_name("main", "grok")
    res = relaxed.post(f"/api/inbound/agents/{agent.id}", headers=AUTH, json={"body": "via room token"})
    assert res.status_code == 200


def test_inbound_accepts_agent_key_too(relaxed):
    db = relaxed.app.state.db
    agent = db.get_agent_by_name("main", "grok")
    db.update_agent_config(agent.id, dict(agent.config, inbound_key=KEY))
    res = relaxed.post(f"/api/inbound/agents/{agent.id}",
                       headers={"Authorization": f"Bearer {KEY}"}, json={"body": "via key"})
    assert res.status_code == 200


def test_inbound_wrong_token_is_401(relaxed):
    agent = relaxed.app.state.db.get_agent_by_name("main", "grok")
    res = relaxed.post(f"/api/inbound/agents/{agent.id}",
                       headers={"Authorization": "Bearer wrong"}, json={"body": "x"})
    assert res.status_code == 401


def test_inbound_unknown_agent_is_still_401(relaxed):
    res = relaxed.post("/api/inbound/agents/does-not-exist", headers=AUTH, json={"body": "x"})
    assert res.status_code == 401


def test_inbound_body_is_still_fenced_as_agent(relaxed):
    agent = relaxed.app.state.db.get_agent_by_name("main", "grok")
    relaxed.post(f"/api/inbound/agents/{agent.id}", headers=AUTH, json={"body": "hello"})
    msgs = relaxed.get("/api/rooms/main/messages?limit=5", headers=AUTH).json()["messages"]
    mine = [m for m in msgs if m["body"] == "hello"]
    assert mine and mine[-1]["author_kind"] == "agent"
