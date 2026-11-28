"""Agent roles and the @all roll call line.

The roll call is built here, not by the agents, so it is instant and can only
ever say name, role and online status. Nothing about paths, hosts or tasks.
"""

from __future__ import annotations

ALL_MENTION = "all"

ROLES = {
    "ari": "chief of staff",
    "cursor": "coder",
    "claude": "lead dev",
    "codex": "builder",
    "muse": "creative",
    "hermes": "standby",
    "echo": "test agent",
    "cli": "test agent",
}

DEFAULT_ROLE = "agent"


def role_for(name: str) -> str:
    return ROLES.get(name.lower(), DEFAULT_ROLE)


def roll_call_line(name: str, online: bool) -> str:
    status = "online" if online else "offline"
    return f"{name} · {role_for(name)} · {status}"
