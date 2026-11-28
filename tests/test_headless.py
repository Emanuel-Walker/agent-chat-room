from __future__ import annotations

from agent_room.adapters.headless import HeadlessCLIAdapter, build_thread_prompt
from agent_room.db import Database
from agent_room.models import Message, ThreadContext


def _context(tmp_path, cwd, command, extra=None, body="@claude hello"):
    cfg = {"command": command, "cwd": str(cwd), "timeout_seconds": 8}
    if extra:
        cfg.update(extra)
    message = Message(
        id="m1",
        room_id="main",
        author="operator",
        author_kind="human",
        body=body,
        reply_to=None,
        created_at="2026-11-21T00:00:00Z",
    )
    return ThreadContext(
        room_id="main",
        agent_id="claude",
        agent_name="claude",
        agent_kind="headless",
        agent_config=cfg,
        message=message,
        recent=[message],
        timeout_seconds=8,
    )


def test_headless_runs_in_scratch(settings, python_bin):
    scratch = settings.scratch_root
    cwd = scratch / "claude"
    adapter = HeadlessCLIAdapter(scratch)
    stub = settings.project_root / "scripts" / "headless_stub.py"
    result = adapter.handle(
        _context(scratch, cwd, [python_bin, str(stub)])
    )
    assert result.reply.startswith("stub cwd=")
    assert str(cwd.resolve()) in result.reply


def test_headless_reads_output_file(settings, python_bin):
    scratch = settings.scratch_root
    cwd = scratch / "codex"
    adapter = HeadlessCLIAdapter(scratch)
    stub = settings.project_root / "scripts" / "headless_stub.py"
    result = adapter.handle(
        _context(
            scratch,
            cwd,
            [python_bin, str(stub), "--write-file"],
            extra={"output_file": "last_message.txt"},
        )
    )
    assert "stub cwd=" in result.reply
    assert (cwd / "last_message.txt").is_file()


def test_headless_refuses_cwd_outside_scratch(settings, python_bin):
    adapter = HeadlessCLIAdapter(settings.scratch_root)
    stub = settings.project_root / "scripts" / "headless_stub.py"
    result = adapter.handle(
        _context(settings.scratch_root, settings.scratch_root.parent, [python_bin, str(stub)])
    )
    assert "outside the scratch root" in result.reply


def test_headless_login_hint(settings, python_bin):
    adapter = HeadlessCLIAdapter(settings.scratch_root)
    stub = settings.project_root / "scripts" / "headless_stub.py"
    ctx = _context(
        settings.scratch_root,
        settings.scratch_root / "codex",
        [python_bin, str(stub), "--login-error"],
    )
    ctx.agent_name = "codex"
    ctx.agent_id = "codex"
    result = adapter.handle(ctx)
    assert "not logged in" in result.reply.lower()
    assert "codex login" in result.reply


def test_disabled_agent_message(settings):
    adapter = HeadlessCLIAdapter(settings.scratch_root)
    ctx = _context(
        settings.scratch_root,
        settings.scratch_root / "hermes",
        ["hermes"],
        extra={"enabled": False, "missing_message": "Hermes is not installed on this host."},
    )
    ctx.agent_name = "hermes"
    result = adapter.handle(ctx)
    assert result.reply == "Hermes is not installed on this host."


def test_prompt_includes_thread():
    message = Message(
        id="m1",
        room_id="main",
        author="operator",
        author_kind="human",
        body="@claude hello",
        reply_to=None,
        created_at="2026-11-21T00:00:00Z",
    )
    ctx = ThreadContext(
        room_id="main",
        agent_id="claude",
        agent_name="claude",
        agent_kind="headless",
        agent_config={},
        message=message,
        recent=[message],
    )
    prompt = build_thread_prompt(ctx)
    assert "@claude hello" in prompt
    assert "Latest message from operator" in prompt
