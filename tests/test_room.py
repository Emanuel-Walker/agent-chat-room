from __future__ import annotations


def test_health_requires_token(client):
    assert client.get("/api/health").status_code == 401


def test_health_ok(client, auth):
    res = client.get("/api/health", headers=auth)
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert res.json()["room"] == "main"


def test_ui_loads_without_token(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Agent Chat Room" in res.text
    # The UI code moved out of the page into a cached script (CSP forbids inline script).
    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "Approve" in script.text


def test_post_message(client, auth):
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "hello room"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["message"]["body"] == "hello room"
    assert data["message"]["author"] == "operator"
    assert data["replies"] == []


def test_unknown_room(client, auth):
    res = client.get("/api/rooms/missing/messages", headers=auth)
    assert res.status_code == 404


def test_empty_body_rejected(client, auth):
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": ""},
    )
    assert res.status_code == 422


def test_mention_echo_reply(client, auth):
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@echo hello agents"},
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data["replies"]) == 1
    reply = data["replies"][0]
    assert reply["author"] == "echo"
    assert reply["author_kind"] == "agent"
    assert reply["body"] == "echo: hello agents"


def test_unknown_mention(client, auth):
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@nobody are you there"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["unknown"] == ["nobody"]
    assert data["replies"][0]["author_kind"] == "system"
    assert "@nobody" in data["replies"][0]["body"]


def test_agents_are_public_without_secrets(client, auth):
    res = client.get("/api/rooms/main/agents", headers=auth)
    assert res.status_code == 200
    names = {a["name"] for a in res.json()["agents"]}
    assert names == {"echo", "cli", "grok"}
    for agent in res.json()["agents"]:
        assert "config" not in agent
        assert "webhook_key" not in agent


def test_x_room_token_header(client):
    res = client.get("/api/health", headers={"X-Room-Token": "test-token-not-for-production"})
    assert res.status_code == 200

def test_load_settings_rejects_placeholder(monkeypatch, tmp_path):
    from agent_room.config import load_settings

    monkeypatch.setenv("ROOM_TOKEN", "change-me-to-a-long-random-value")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    try:
        load_settings()
    except RuntimeError as exc:
        assert "placeholder" in str(exc).lower() or "24" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_load_settings_rejects_nonlocal_bind(monkeypatch, tmp_path):
    from agent_room.config import load_settings

    monkeypatch.setenv("ROOM_TOKEN", "local-dev-token-not-a-placeholder")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.delenv("ALLOW_NONLOCAL_BIND", raising=False)
    try:
        load_settings()
    except RuntimeError as exc:
        assert "Refusing to bind" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_load_settings_allows_explicit_nonlocal_bind(monkeypatch, tmp_path):
    from agent_room.config import load_settings

    monkeypatch.setenv("ROOM_TOKEN", "local-dev-token-not-a-placeholder")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("ALLOW_NONLOCAL_BIND", "1")
    settings = load_settings()
    assert settings.host == "0.0.0.0"


def test_default_bind_is_loopback(monkeypatch, tmp_path):
    from agent_room.config import load_settings

    monkeypatch.setenv("ROOM_TOKEN", "local-dev-token-not-a-placeholder")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("HOST", raising=False)
    settings = load_settings()
    assert settings.host == "127.0.0.1"
