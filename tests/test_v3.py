"""V3: claude stream-json streaming (with a rollback flag) and display-only crew cards."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from agent_room.adapters.headless import ClaudeStreamParser
from agent_room.bootcheck import run_boot_check

REPO = Path(__file__).resolve().parents[1]


def _line(obj) -> bytes:
    return (json.dumps(obj) + "\n").encode()


def _delta(text):
    return {"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                              "delta": {"type": "text_delta", "text": text}}}


INIT = {"type": "system", "subtype": "init", "session_id": "s", "cwd": "/somewhere/private"}


# ---- parser ----

def test_parser_builds_text_from_deltas_and_uses_result_as_final():
    p = ClaudeStreamParser()
    p.feed(_line(INIT))
    assert p.text == ""
    p.feed(_line(_delta("Hi ")))
    p.feed(_line(_delta("there")))
    assert p.text == "Hi there"
    p.feed(_line({"type": "result", "subtype": "success", "is_error": False, "result": "Hi there!"}))
    assert p.final == "Hi there!"
    assert p.is_error is False


def test_parser_handles_lines_split_across_chunks():
    p = ClaudeStreamParser()
    raw = _line(_delta("abc")) + _line(_delta("def"))
    for i in range(0, len(raw), 7):
        p.feed(raw[i:i + 7])
    assert p.text == "abcdef"


def test_parser_ignores_junk_and_tool_noise():
    p = ClaudeStreamParser()
    p.feed(b"not json at all\n")
    p.feed(_line({"type": "user", "message": {"content": [{"type": "tool_result", "content": "/etc/secret"}]}}))
    p.feed(_line({"type": "stream_event", "event": {"type": "content_block_delta",
                                                     "delta": {"type": "input_json_delta", "partial_json": "{"}}}))
    assert p.text == ""
    assert p.final is None


def test_parser_separates_turns_with_a_blank_line():
    p = ClaudeStreamParser()
    p.feed(_line(_delta("Checking.")))
    p.feed(_line({"type": "stream_event", "event": {"type": "message_start", "message": {}}}))
    p.feed(_line(_delta("Done.")))
    assert p.text == "Checking.\n\nDone."


def test_parser_falls_back_to_assistant_text_without_result():
    p = ClaudeStreamParser()
    p.feed(_line({"type": "assistant", "message": {"content": [{"type": "text", "text": "partial answer"}]}}))
    assert p.final is None
    assert p.best_reply() == "partial answer"


def test_parser_marks_error_results():
    p = ClaudeStreamParser()
    p.feed(_line({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "boom"}))
    assert p.is_error is True
    assert p.best_reply() == "boom"


# ---- adapter end to end with a stub that speaks stream-json ----

def _stub_code(lines, sleep=0.25):
    payload = [json.dumps(x) for x in lines]
    return (
        "import sys,time;sys.stdin.read()\n"
        f"for l in {payload!r}:\n"
        f"    print(l, flush=True); time.sleep({sleep})\n"
    )


STREAM_LINES = [INIT, _delta("Hi, "), _delta("five words "), _delta("right here."),
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "Hi, five words right here."}]}},
                {"type": "result", "subtype": "success", "is_error": False, "result": "Hi, five words right here."}]


def _seed(app, settings, name, spec):
    app.state.db.seed_headless_agents([{"id": name, "name": name, "kind": "headless",
                                        "cwd": str(settings.scratch_root / name),
                                        "timeout_seconds": 20, **spec}])
    run_boot_check(app.state.db, extra_path=settings.agent_path)


def _capture(app):
    seen = []
    original = app.state.runner.emit

    def spy(t, p):
        seen.append((t, p))
        original(t, p)

    app.state.runner.emit = spy
    return seen


def _reply(client, auth, name, body, timeout=10):
    source = client.post("/api/rooms/main/messages", headers=auth,
                         json={"author": "operator", "body": body}).json()["message"]["id"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        msgs = client.get("/api/rooms/main/messages", headers=auth).json()["messages"]
        hit = [m for m in msgs if m.get("reply_to") == source and m["author"] == name]
        if hit:
            return hit[0]
        time.sleep(0.05)
    raise AssertionError("no reply")


def test_stream_json_agent_streams_plain_text_and_posts_result(client, auth, app, settings, python_bin):
    _seed(app, settings, "sj", {
        "stream": True,
        "stream_format": "claude-stream-json",
        "stream_command": [python_bin, "-c", _stub_code(STREAM_LINES)],
        "command": [python_bin, "-c", "import sys;sys.stdin.read();print('legacy path')"],
    })
    seen = _capture(app)
    reply = _reply(client, auth, "sj", "@sj go")
    assert reply["body"] == "Hi, five words right here."
    partials = [p["partial"]["text"] for t, p in seen if t == "partial"]
    assert partials, "expected partial text while the agent ran"
    assert all(not x.lstrip().startswith("{") for x in partials), "partials must be text, not JSON"
    assert "/somewhere/private" not in " ".join(partials)
    assert partials[0].startswith("Hi,")
    assert len(partials[0]) < len(reply["body"])


def test_rollback_flag_uses_the_old_command(client, auth, app, settings, python_bin):
    _seed(app, settings, "rb", {
        "stream": False,
        "stream_format": "claude-stream-json",
        "stream_command": [python_bin, "-c", _stub_code(STREAM_LINES, sleep=0)],
        "command": [python_bin, "-c", "import sys;sys.stdin.read();print('legacy path')"],
    })
    seen = _capture(app)
    reply = _reply(client, auth, "rb", "@rb go")
    assert reply["body"] == "legacy path"
    assert not [t for t, _ in seen if t == "partial"]


def test_stream_json_error_result_reports_failure(client, auth, app, settings, python_bin):
    lines = [INIT, {"type": "result", "subtype": "error_during_execution", "is_error": True,
                    "result": "it broke"}]
    _seed(app, settings, "er", {
        "stream": True, "stream_format": "claude-stream-json",
        "stream_command": [python_bin, "-c", _stub_code(lines, sleep=0) + "sys.exit(1)\n"],
    })
    reply = _reply(client, auth, "er", "@er go")
    assert "failed" in reply["body"] and "it broke" in reply["body"]
    assert '{"type"' not in reply["body"]


# ---- deploy config ----

def _deploy_agents():
    # The live agents file is gitignored (it holds a muse session id), so a fresh
    # checkout has none; these checks only run on the machine that has it.
    path = REPO / "deploy/agents.local.json"
    if not path.is_file():
        pytest.skip("deploy/agents.local.json is local only")
    return {a["name"]: a for a in json.loads(path.read_text())["agents"]}


def test_deploy_claude_streams_and_keeps_the_old_command_for_rollback():
    claude = _deploy_agents()["claude"]
    assert claude["stream"] is True
    assert claude["stream_format"] == "claude-stream-json"
    sc = claude["stream_command"]
    assert sc[sc.index("--output-format") + 1] == "stream-json"
    assert "--verbose" in sc and "--include-partial-messages" in sc
    old = claude["command"]
    assert old[old.index("--output-format") + 1] == "text"


def test_deploy_has_ari_and_cursor_as_display_only():
    agents = _deploy_agents()
    for name in ("ari", "cursor"):
        assert agents[name]["kind"] == "display"
        assert "command" not in agents[name]


# ---- display-only crew cards ----

def _seed_display(app, settings):
    app.state.db.seed_headless_agents([
        {"id": "ari", "name": "ari", "kind": "display"},
        {"id": "cursor", "name": "cursor", "kind": "display"},
    ])
    run_boot_check(app.state.db, extra_path=settings.agent_path)


def test_display_agents_are_listed_offline_and_display_only(client, auth, app, settings):
    _seed_display(app, settings)
    agents = {a["name"]: a for a in client.get("/api/rooms/main/agents", headers=auth).json()["agents"]}
    for name, role in (("ari", "chief of staff"), ("cursor", "coder")):
        assert agents[name]["status"] == "unavailable"
        assert agents[name]["display_only"] is True
        assert agents[name]["role"] == role
        assert agents[name]["enabled"] is True


def test_mentioning_a_display_agent_runs_no_job(client, auth, app, settings):
    _seed_display(app, settings)
    res = client.post("/api/rooms/main/messages", headers=auth,
                      json={"author": "operator", "body": "@ari hello"}).json()
    assert res["jobs"] == []
    jobs = client.get("/api/rooms/main/jobs", headers=auth).json()["jobs"]
    assert not [j for j in jobs if j["agent_name"] == "ari"]
    notes = [m["body"] for m in res["replies"]]
    assert notes and "display only" in notes[0]


def test_roll_call_lists_display_agents_as_offline(client, auth, app, settings):
    _seed_display(app, settings)
    res = client.post("/api/rooms/main/messages", headers=auth,
                      json={"author": "operator", "body": "@all"}).json()
    bodies = [m["body"] for m in res["replies"]]
    assert "ari · chief of staff · offline" in bodies
    assert "cursor · coder · offline" in bodies
