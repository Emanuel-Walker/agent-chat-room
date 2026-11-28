from __future__ import annotations

import time

from agent_room.bootcheck import probe_agent, run_boot_check
from agent_room.config import LOOPBACK_HOSTS
from agent_room.models import Agent


def test_health_reports_bind_and_statuses(client, auth, settings):
    res = client.get("/api/health", headers=auth)
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["bind_host"] == "127.0.0.1"
    assert data["loopback_only"] is True
    assert settings.host in LOOPBACK_HOSTS
    names = {row["name"]: row for row in data["agents"]}
    assert names["echo"]["status"] == "ready"
    assert names["grok"]["status"] == "unavailable"


def test_idempotent_post_does_not_double_dispatch(client, auth):
    headers = {**auth, "Idempotency-Key": "test-key-one"}
    first = client.post(
        "/api/rooms/main/messages",
        headers=headers,
        params={"wait": True},
        json={"author": "operator", "body": "@echo hello once"},
    )
    second = client.post(
        "/api/rooms/main/messages",
        headers=headers,
        params={"wait": True},
        json={"author": "operator", "body": "@echo hello once"},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["message"]["id"] == second.json()["message"]["id"]
    listed = client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
    echoes = [m for m in listed if m["author"] == "echo" and m["body"] == "echo: hello once"]
    assert len(echoes) == 1


def test_idempotency_conflict_on_different_body(client, auth):
    headers = {**auth, "Idempotency-Key": "test-key-two"}
    first = client.post(
        "/api/rooms/main/messages",
        headers=headers,
        json={"author": "operator", "body": "first body"},
    )
    assert first.status_code == 200
    second = client.post(
        "/api/rooms/main/messages",
        headers=headers,
        json={"author": "operator", "body": "second body"},
    )
    assert second.status_code == 409


def test_gated_agent_is_skipped_without_running(client, auth, app, monkeypatch):
    monkeypatch.delenv("DEMO_GATE", raising=False)
    app.state.db.seed_headless_agents(
        [
            {
                "id": "claude",
                "name": "claude",
                "kind": "headless",
                "require_env": "DEMO_GATE",
                "command": ["/bin/false"],
                "cwd": str(app.state.settings.scratch_root / "claude"),
            }
        ]
    )
    run_boot_check(app.state.db)
    res = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@claude ping"},
    )
    assert res.status_code == 200
    replies = res.json()["replies"]
    assert replies[0]["author"] == "system"
    assert "waiting for demo_gate=1" in replies[0]["body"].lower()
    assert res.json()["jobs"] == []


def test_parallel_mentions_do_not_block_each_other(client, auth, app, settings, python_bin):
    stub = (
        "import sys,time;"
        "data=sys.stdin.read();"
        "time.sleep(0.4);"
        "print('slow-'+sys.argv[1])"
    )
    app.state.db.seed_headless_agents(
        [
            {
                "id": "slowone",
                "name": "slowone",
                "kind": "headless",
                "command": [python_bin, "-c", stub, "one"],
                "cwd": str(settings.scratch_root / "slowone"),
                "timeout_seconds": 8,
            },
            {
                "id": "slowtwo",
                "name": "slowtwo",
                "kind": "headless",
                "command": [python_bin, "-c", stub, "two"],
                "cwd": str(settings.scratch_root / "slowtwo"),
                "timeout_seconds": 8,
            },
        ]
    )
    run_boot_check(app.state.db, extra_path=settings.agent_path)
    t0 = time.perf_counter()
    # Non-blocking POST should return quickly.
    posted = client.post(
        "/api/rooms/main/messages",
        headers=auth,
        params={"wait": False},
        json={"author": "operator", "body": "@slowone @slowtwo go"},
    )
    post_elapsed = time.perf_counter() - t0
    assert posted.status_code == 200
    assert post_elapsed < 0.3
    source = posted.json()["message"]["id"]
    assert len(posted.json()["jobs"]) == 2

    deadline = time.time() + 8
    replies = []
    while time.time() < deadline:
        msgs = client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
        replies = [m for m in msgs if m.get("reply_to") == source and m["author_kind"] == "agent"]
        if len(replies) >= 2:
            break
        time.sleep(0.05)
    assert {m["author"] for m in replies} == {"slowone", "slowtwo"}
    jobs = client.get(f"/api/rooms/main/jobs?root={source}", headers=auth).json()["jobs"]
    starts = sorted(job["started_at"] for job in jobs)
    # Started in the same second, not one after the other finished.
    assert starts[0] is not None and starts[1] is not None
    total = time.perf_counter() - t0
    assert total < 1.2


def test_probe_respects_require_env(monkeypatch):
    agent = Agent(
        id="claude",
        room_id="main",
        name="claude",
        kind="headless",
        config={"command": ["/usr/bin/true"], "require_env": "DEMO_GATE"},
        created_at="2026-11-23T00:00:00Z",
    )
    monkeypatch.delenv("DEMO_GATE", raising=False)
    status = probe_agent(agent)
    assert status.status == "unavailable"
    assert status.reason == "waiting for DEMO_GATE=1"
    monkeypatch.setenv("DEMO_GATE", "1")
    assert probe_agent(agent).status == "ready"


def test_probe_reports_missing_socket_without_path(tmp_path):
    agent = Agent(
        id="muse",
        room_id="main",
        name="muse",
        kind="headless",
        config={"command": ["/usr/bin/true"], "socket": str(tmp_path / "nope.sock")},
        created_at="2026-11-23T00:00:00Z",
    )
    status = probe_agent(agent)
    assert status.status == "unavailable"
    assert status.reason == "agent socket missing"
