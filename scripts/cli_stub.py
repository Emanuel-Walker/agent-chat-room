#!/usr/bin/env python3
"""Safe test command for the CLI adapter. Reads JSON on stdin and prints a reply."""

import json
import sys

def main() -> None:
    raw = sys.stdin.read()
    if not raw.strip():
        print("cli: (empty input)")
        return
    data = json.loads(raw)
    body = data.get("body", "")
    print("cli: " + body)

if __name__ == "__main__":
    main()
