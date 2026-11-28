"""Startup probes for configured agents. Never sends a live chat message."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from agent_room.db import Database, now_iso
from agent_room.models import Agent, AgentStatus



DISPLAY_ONLY_REASON = "display only (works outside this room)"


def _command_list(config: dict[str, Any]) -> list[str]:
    # Check the command that will really run: the streaming one when streaming is on.
    if config.get("stream") and config.get("stream_command"):
        command = config.get("stream_command")
    else:
        command = config.get("command")
    if isinstance(command, list) and command and all(isinstance(part, str) for part in command):
        return command
    return []


def _binary_ok(command: list[str], extra_path: str | None) -> tuple[bool, str]:
    if not command:
        return False, "no command configured"
    raw = command[0]
    path = Path(raw).expanduser()
    if path.is_file() and os.access(path, os.X_OK):
        return True, ""
    found = shutil.which(raw)
    if found:
        return True, ""
    if extra_path:
        env = os.environ.copy()
        env["PATH"] = extra_path
        found = shutil.which(raw, path=extra_path)
        if found:
            return True, ""
    # Base name only: the reason is shown in the room, and full paths do not belong there.
    return False, f"command was not found: {Path(raw).name}"


def probe_agent(agent: Agent, extra_path: str | None = None) -> AgentStatus:
    config = agent.config or {}
    checked = now_iso()
    if agent.kind == "display":
        # Display agents (for example ari and cursor): a card in the crew row only.
        # They never run from the room, so they always show offline.
        return AgentStatus(agent.room_id, agent.name, "unavailable", DISPLAY_ONLY_REASON, checked)
    if config.get("enabled") is False:
        reason = (config.get("missing_message") or "").strip() or "not enabled"
        return AgentStatus(agent.room_id, agent.name, "unavailable", reason, checked)

    # Optional gate: "require_env": "SOME_FLAG" keeps an agent offline until SOME_FLAG=1.
    gate = config.get("require_env")
    if isinstance(gate, str) and gate and os.environ.get(gate, "").strip() != "1":
        return AgentStatus(agent.room_id, agent.name, "unavailable", f"waiting for {gate}=1", checked)

    command = _command_list(config)
    if agent.kind in {"headless", "cli"} and command:
        ok, reason = _binary_ok(command, extra_path or config.get("path"))
        if not ok:
            return AgentStatus(agent.room_id, agent.name, "unavailable", reason, checked)
        # Optional: "socket": "/path/to.sock" for agents that talk over a local socket.
        sock = config.get("socket")
        if isinstance(sock, str) and sock:
            sock_path = Path(sock)
            if not sock_path.exists():
                return AgentStatus(agent.room_id, agent.name, "unavailable", "agent socket missing", checked)
            if not os.access(sock_path, os.R_OK | os.W_OK):
                return AgentStatus(
                    agent.room_id, agent.name, "unavailable",
                    "agent socket is not readable and writable by this service", checked,
                )
        return AgentStatus(agent.room_id, agent.name, "ready", "ready", checked)

    if agent.kind == "echo":
        return AgentStatus(agent.room_id, agent.name, "ready", "ready", checked)

    if agent.kind == "grok_bot":
        if config.get("enabled") is False or not (config.get("webhook_url") or "").strip():
            return AgentStatus(agent.room_id, agent.name, "unavailable", "not enabled", checked)
        return AgentStatus(agent.room_id, agent.name, "ready", "ready", checked)

    if agent.kind in {"headless", "cli"} and not command:
        return AgentStatus(agent.room_id, agent.name, "unavailable", "no command configured", checked)

    return AgentStatus(agent.room_id, agent.name, "ready", "ready", checked)


def run_boot_check(db: Database, extra_path: str | None = None, room_id: str = "main") -> list[AgentStatus]:
    statuses = [probe_agent(agent, extra_path=extra_path) for agent in db.list_agents(room_id)]
    db.replace_agent_statuses(room_id, statuses)
    return statuses


def notice_body(statuses: list[AgentStatus]) -> str:
    if not statuses:
        return "Boot check: no agents were configured."
    parts = []
    for item in statuses:
        if item.status == "ready":
            parts.append(f"{item.name}: ready")
        else:
            parts.append(f"{item.name}: {item.reason}")
    return "Boot check: " + ". ".join(parts) + "."


def skip_notice(name: str, reason: str) -> str:
    # Do not use an at-sign here. That would look like a new mention.
    return f"{name} is {reason}. Skipping this mention."
