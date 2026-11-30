"""One-time credit line for Agent Chat Room.

Prints once per machine and records a marker in the user cache directory.
It does not use the network. Any failure is ignored so the room still starts.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

CREDIT_LINE = "Built by @learnfrommanny"
MARKER_NAME = "learnfrommanny-credit"
PROVENANCE = "lfm-provenance:agent-chat-room"
_provenance_logged = False


def default_credit_dir() -> Path:
    """Cache directory for the one-time marker. This is local to the user."""
    return credit_dir_for(os.name, sys.platform)


def credit_dir_for(os_name: str, platform: str) -> Path:
    """Pick the user cache directory for this operating system."""
    if os_name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "agent-chat-room"
        return Path.home() / "AppData" / "Local" / "agent-chat-room"
    cache_root = os.environ.get("XDG_CACHE_HOME")
    if cache_root:
        return Path(cache_root) / "agent-chat-room"
    if platform == "darwin":
        return Path.home() / "Library" / "Caches" / "agent-chat-room"
    return Path.home() / ".cache" / "agent-chat-room"


def show_credit_once(marker_dir: Path | None = None) -> None:
    """Print the credit once. A later start on the same machine stays quiet.

    The test suite builds the app many times. With no marker directory, those
    runs skip the user cache so they do not consume the one real print.
    """
    try:
        if marker_dir is None and os.environ.get("PYTEST_CURRENT_TEST"):
            return
        directory = marker_dir if marker_dir is not None else default_credit_dir()
        directory.mkdir(parents=True, exist_ok=True)
        marker = directory / MARKER_NAME
        try:
            handle = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            return
        # Only this process created the marker. Drop it if the line never prints,
        # so a later start can try again. Never delete a marker another process owns.
        owned = handle
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as marker_file:
                owned = None
                marker_file.write(CREDIT_LINE + "\n")
            print(CREDIT_LINE, flush=True)
        except Exception:
            if owned is not None:
                try:
                    os.close(owned)
                except OSError:
                    pass
            _discard_marker(marker)
            return
    except Exception:
        return


def _discard_marker(marker: Path) -> None:
    try:
        marker.unlink()
    except OSError:
        return


def log_provenance_once() -> None:
    """Write the provenance tag once into the server startup log."""
    global _provenance_logged
    if _provenance_logged:
        return
    try:
        logging.getLogger("uvicorn.error").info("%s", PROVENANCE)
    except Exception:
        return
    _provenance_logged = True
