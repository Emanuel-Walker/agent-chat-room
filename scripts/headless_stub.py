#!/usr/bin/env python3
"""Test stand-in for a headless agent CLI. Reads a prompt on stdin and prints a reply."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path


def main() -> None:
    args = set(sys.argv[1:])
    raw = sys.stdin.read()
    if "--login-error" in args:
        sys.stderr.write("Not logged in. run `codex login`\n")
        sys.exit(1)
    if "--fail" in args:
        sys.stderr.write("boom\n")
        sys.exit(2)
    handoff = re.search(r"HANDOFF:@([A-Za-z0-9_-]+)", raw)
    if handoff:
        text = f"passing to @{handoff.group(1)}"
    else:
        text = f"stub cwd={os.getcwd()}"
    print(text)
    if "--write-file" in args:
        Path("last_message.txt").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
