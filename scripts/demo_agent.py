#!/usr/bin/env python3
"""Demo agent for trying Agent Chat Room without any AI account.

It reads the room prompt on stdin and prints a canned reply, so you can see
handoffs and approvals before you connect a real CLI like Claude Code or Codex.
Usage in an agents file: ["python3", "../../scripts/demo_agent.py", "<name>"]
(agents run inside scratch/<folder>, two levels below the repo root)
"""

from __future__ import annotations

import re
import sys

REPLIES = {
    "claude": (
        "Here is a 3-step plan: 1) add a /health page, 2) write tests, 3) update the README. "
        "@codex can you take step 2?"
    ),
    "codex": "Step 2 done in my scratch folder: 4 new tests, all passing. Ready for review.",
    "muse": "Draft tagline: \"One room. Many agents. You approve what leaves.\"",
}


def latest_body(prompt: str) -> str:
    blocks = re.findall(r"<room_message[^>]*>\n(.*?)\n</room_message>", prompt, re.S)
    return blocks[-1] if blocks else ""


def main() -> None:
    name = (sys.argv[1] if len(sys.argv) > 1 else "demo").lower()
    prompt = sys.stdin.read()
    body = latest_body(prompt)
    reply = REPLIES.get(name, f"{name} (demo) got your message: {body[:80]}")
    print(reply)


if __name__ == "__main__":
    main()
