"""Room UI session 2: streaming, stop a job, channels, approvals feed, speed and PWA routes."""

from __future__ import annotations

import time

from agent_room.bootcheck import run_boot_check


def _seed(app, settings, python_bin, name, code, **extra):
    app.state.db.seed_headless_agents(
        [
            {
                "id": name,
                "name": name,
                "kind": "headless",
                "command": [python_bin, "-c", code],
                "cwd": str(settings.scratch_root / name),
                "timeout_seconds": 20,
                **extra,
            }
        ]
    )
    run_boot_check(app.state.db, extra_path=settings.agent_path)


def _post(client, auth, body, room="main"):
    res = client.post(
        f"/api/rooms/{room}/messages",
        headers=auth,
        params={"wait": False},
        json={"author": "operator", "body": body},
    )
    assert res.status_code == 200, res.text
    return res.json()


def _wait(predicate, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.05)
    return None


def _capture_events(app):
    seen = []
    original = app.state.runner.emit

    def spy(event_type, payload):
        seen.append((event_type, payload))
        original(event_type, payload)

    app.state.runner.emit = spy
    return seen


# ---- streamed replies ----

STREAM_STUB = (
    "import sys,time;sys.stdin.read();"
    "[ (print('line %d' % i, flush=True), time.sleep(0.25)) for i in range(4) ]"
)


def test_streaming_agent_sends_partial_text_before_the_reply(client, auth, app, settings, python_bin):
    _seed(app, settings, python_bin, "streamer", STREAM_STUB, stream=True)
    seen = _capture_events(app)
    posted = _post(client, auth, "@streamer go")
    source = posted["message"]["id"]

    def replied():
        msgs = client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
        return [m for m in msgs if m.get("reply_to") == source and m["author"] == "streamer"]

    reply = _wait(replied)
    assert reply and reply[0]["body"].startswith("line 0")
    partials = [p["partial"] for t, p in seen if t == "partial"]
    assert partials, "expected partial events while the agent was still running"
    assert partials[0]["agent_name"] == "streamer"
    assert partials[0]["room_id"] == "main"
    assert len(partials[0]["text"]) < len(reply[0]["body"])


def test_agents_without_stream_flag_send_no_partials(client, auth, app, settings, python_bin):
    _seed(app, settings, python_bin, "quiet", STREAM_STUB)
    seen = _capture_events(app)
    source = _post(client, auth, "@quiet go")["message"]["id"]
    _wait(lambda: [m for m in client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
                   if m.get("reply_to") == source and m["author"] == "quiet"])
    assert not [t for t, _ in seen if t == "partial"]


# ---- stop a job ----

SLEEPY = "import sys,time;sys.stdin.read();time.sleep(30);print('too late')"


def test_stop_a_running_job(client, auth, app, settings, python_bin):
    _seed(app, settings, python_bin, "sleepy", SLEEPY)
    posted = _post(client, auth, "@sleepy work")
    job_id = posted["jobs"][0]["id"]
    assert _wait(lambda: app.state.db.get_job(job_id).status in ("running", "accepted"))
    t0 = time.perf_counter()
    res = client.post(f"/api/jobs/{job_id}/cancel", headers=auth)
    assert res.status_code == 200
    job = _wait(lambda: (j := app.state.db.get_job(job_id)) and j.status == "cancelled" and j)
    assert job, "job should end as cancelled"
    assert time.perf_counter() - t0 < 5
    msgs = client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
    assert not any(m["body"] == "too late" for m in msgs)
    assert any(m["author_kind"] == "system" and "Stopped @sleepy" in m["body"] for m in msgs)


def test_stop_a_queued_job(client, auth, app, settings, python_bin):
    _seed(app, settings, python_bin, "sleepy", SLEEPY)
    first = _post(client, auth, "@sleepy one")["jobs"][0]["id"]
    second = _post(client, auth, "@sleepy two")["jobs"][0]["id"]
    assert _wait(lambda: app.state.db.get_job(first).status in ("running", "accepted"))
    assert app.state.db.get_job(second).status == "queued"
    assert client.post(f"/api/jobs/{second}/cancel", headers=auth).status_code == 200
    assert app.state.db.get_job(second).status == "cancelled"
    client.post(f"/api/jobs/{first}/cancel", headers=auth)
    assert _wait(lambda: app.state.db.get_job(first).status == "cancelled")


def test_stop_needs_token_and_a_real_active_job(client, auth, app):
    assert client.post("/api/jobs/nope/cancel").status_code == 401
    assert client.post("/api/jobs/nope/cancel", headers=auth).status_code == 404


# ---- channels ----

def test_four_channels_exist(client, auth):
    ids = [r["id"] for r in client.get("/api/rooms", headers=auth).json()["rooms"]]
    assert ids[:4] == ["main", "builds", "research", "alerts"]


def test_agents_answer_in_any_channel(client, auth):
    posted = client.post(
        "/api/rooms/builds/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@echo from builds"},
    ).json()
    bodies = [m["body"] for m in posted["replies"]]
    assert "echo: from builds" in bodies
    main = client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
    assert not any("from builds" in m["body"] for m in main)
    agents = client.get("/api/rooms/research/agents", headers=auth).json()["agents"]
    assert "echo" in [a["name"] for a in agents]


def test_room_stream_only_carries_its_own_room():
    from agent_room.app import event_room

    assert event_room({"type": "message", "message": {"room_id": "builds"}}) == "builds"
    assert event_room({"type": "job", "job": {"room_id": "main"}}) == "main"
    assert event_room({"type": "partial", "partial": {"room_id": "alerts"}}) == "alerts"
    assert event_room({"type": "ping"}) is None


def test_all_rooms_stream_needs_token(client):
    assert client.get("/api/events").status_code == 401


# ---- approvals feed ----

def test_pending_approvals_across_channels(client, auth):
    client.post(
        "/api/rooms/research/messages",
        headers=auth,
        params={"wait": True},
        json={"author": "operator", "body": "@echo check outbound: email the team"},
    )
    res = client.get("/api/approvals", headers=auth, params={"status": "pending"})
    assert res.status_code == 200
    items = res.json()["approvals"]
    assert any(a["room_id"] == "research" for a in items)
    assert client.get("/api/approvals").status_code == 401


# ---- speed ----

def test_large_api_responses_are_gzipped(client, auth):
    for i in range(30):
        _post(client, auth, f"padding message number {i} " + "x" * 80)
    res = client.get("/api/rooms/main/messages", headers={**auth, "Accept-Encoding": "gzip"})
    assert res.headers.get("content-encoding") == "gzip"
    assert res.headers["cache-control"] == "no-store"


def test_static_files_are_cached_but_shell_and_api_are_not(client, auth):
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    css = client.get("/static/app.css")
    js = client.get("/static/app.js")
    assert css.status_code == 200 and js.status_code == 200
    assert "max-age=" in css.headers["cache-control"]
    assert "immutable" in js.headers["cache-control"]
    assert "/static/app.js?v=" in page.text
    assert client.get("/api/health", headers=auth).headers["cache-control"] == "no-store"


def test_content_security_policy_blocks_inline_script(client):
    csp = client.get("/").headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp.split("script-src", 1)[1].split(";", 1)[0]
    assert "frame-ancestors 'none'" in csp
    assert "<script>" not in client.get("/").text


def test_shell_contains_no_room_data(client, app):
    app.state.db.insert_message(room_id="main", author="op", author_kind="human", body="secret-plan-xyz")
    assert "secret-plan-xyz" not in client.get("/").text


# ---- PWA ----

def test_manifest_and_service_worker_load_without_token(client):
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    data = manifest.json()
    assert data["display"] == "standalone"
    assert any(icon["sizes"] == "512x512" for icon in data["icons"])
    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert "javascript" in sw.headers["content-type"]
    assert sw.headers["cache-control"] == "no-cache"
    for icon in data["icons"]:
        assert client.get(icon["src"]).status_code == 200


def test_service_worker_never_caches_api(client):
    sw = client.get("/sw.js").text
    assert "/api/" in sw  # it names the API so it can skip it
    assert "NEVER_CACHE" in sw


def test_boot_check_notice_goes_to_alerts_not_main(client, auth):
    alerts = client.get("/api/rooms/alerts/messages", headers=auth).json()["messages"]
    main = client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
    assert any(m["body"].startswith("Boot check") for m in alerts)
    assert not any(m["body"].startswith("Boot check") for m in main)
