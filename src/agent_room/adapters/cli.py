"""CLI runner adapter. Starts a configured command list and posts stdout as a reply."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from agent_room.models import AdapterResult, ThreadContext


def _safe_env() -> dict[str, str]:
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TERM")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env.setdefault("PATH", "/usr/bin:/bin")
    env["PYTHONUNBUFFERED"] = "1"
    return env


class CLIAdapter:
    kind = "cli"

    def handle(self, context: ThreadContext) -> AdapterResult:
        command = context.agent_config.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
            return AdapterResult(reply="CLI adapter has no command configured.")
        timeout = context.agent_config.get("timeout_seconds", context.timeout_seconds)
        try:
            timeout_s = float(timeout)
        except (TypeError, ValueError):
            timeout_s = context.timeout_seconds

        payload = {
            "room_id": context.room_id,
            "agent": context.agent_name,
            "body": context.message.body,
            "recent": [
                {"author": m.author, "body": m.body, "created_at": m.created_at}
                for m in context.recent[-10:]
            ],
        }
        try:
            proc = subprocess.run(
                command,
                input=json.dumps(payload).encode("utf-8"),
                capture_output=True,
                timeout=timeout_s,
                check=False,
                env=_safe_env(),
            )
        except FileNotFoundError:
            return AdapterResult(reply="CLI agent command was not found.")
        except subprocess.TimeoutExpired:
            return AdapterResult(reply="CLI agent timed out.")

        out = proc.stdout.decode("utf-8", "replace").strip()
        if proc.returncode != 0 and not out:
            return AdapterResult(reply=f"CLI agent failed with code {proc.returncode}.")
        return AdapterResult(reply=out or "(no output)")


def default_python() -> str:
    return sys.executable
