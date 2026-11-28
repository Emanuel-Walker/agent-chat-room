"""Load builtin headless agent specs from an optional JSON file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_room.config import Settings


def load_agent_specs(settings: Settings) -> list[dict[str, Any]]:
    path = settings.agents_file
    if path is None or not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        agents = raw
    elif isinstance(raw, dict):
        agents = raw.get("agents") or []
    else:
        raise RuntimeError(f"Agent spec file {path} must be a list or an object with an agents array.")
    if not isinstance(agents, list):
        raise RuntimeError(f"Agent spec file {path} has an invalid agents list.")
    specs: list[dict[str, Any]] = []
    for item in agents:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        spec = dict(item)
        spec["name"] = str(spec["name"]).lower()
        spec.setdefault("kind", "headless")
        spec.setdefault("timeout_seconds", settings.headless_timeout_seconds)
        if settings.agent_path and not spec.get("path"):
            spec["path"] = settings.agent_path
        specs.append(spec)
    return specs
