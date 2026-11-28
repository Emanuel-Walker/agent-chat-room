"""Runtime settings loaded from the environment."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    room_token: str
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8080
    project_root: Path = PROJECT_ROOT
    cli_timeout_seconds: float = 15.0
    headless_timeout_seconds: float = 180.0
    max_handoff_hops: int = 3
    scratch_root: Path = PROJECT_ROOT / "scratch"
    agents_file: Path | None = None
    agent_path: str | None = None
    # SHA-256 of APPROVER_PIN. The PIN itself is never kept. Empty means approvals are locked.
    approver_pin_hash: str = ""
    # Off by default: the room is private to your computer, so the room token alone can approve.
    # Set REQUIRE_APPROVER_PIN=1 in .env to make approve also need APPROVER_PIN.
    require_approver_pin: bool = False
    # Off by default: inbound callbacks may use the room token or the agent's inbound_key.
    # Set INBOUND_REQUIRE_AGENT_KEY=1 in .env to accept only each agent's own inbound_key.
    inbound_require_agent_key: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "room.db"

    @property
    def cli_stub_command(self) -> list[str]:
        stub = self.project_root / "scripts" / "cli_stub.py"
        return [os.environ.get("PYTHON_BIN", "python3"), str(stub)]


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def hash_pin(pin: str) -> str:
    """The only form of the approver PIN the server keeps."""
    return hashlib.sha256(pin.strip().encode("utf-8")).hexdigest()


PLACEHOLDER_TOKENS = frozenset({
    "change-me-to-a-long-random-value",
    "dev-token-change-me",
    "test-token-not-for-production",
})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def load_settings(
    room_token: str | None = None,
    data_dir: Path | str | None = None,
) -> Settings:
    token = room_token if room_token is not None else os.environ.get("ROOM_TOKEN", "")
    token = token.strip()
    if not token:
        raise RuntimeError(
            "ROOM_TOKEN is missing. Copy .env.example to .env and set a long random token."
        )
    if token in PLACEHOLDER_TOKENS or len(token) < 24:
        raise RuntimeError(
            "ROOM_TOKEN is a placeholder or shorter than 24 characters. Set a long random value."
        )
    raw_dir = data_dir if data_dir is not None else os.environ.get("DATA_DIR", str(PROJECT_ROOT / "data"))
    path = Path(raw_dir).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    host = (os.environ.get("HOST", "127.0.0.1") or "127.0.0.1").strip()
    if host not in LOOPBACK_HOSTS and os.environ.get("ALLOW_NONLOCAL_BIND") != "1":
        raise RuntimeError(
            f"Refusing to bind HOST={host}. Use 127.0.0.1, or set ALLOW_NONLOCAL_BIND=1 only if you really mean it."
        )
    port = int(os.environ.get("PORT", "8080"))
    timeout = float(os.environ.get("CLI_TIMEOUT_SECONDS", "15"))
    headless_timeout = float(os.environ.get("HEADLESS_TIMEOUT_SECONDS", "180"))
    hops = int(os.environ.get("MAX_HANDOFF_HOPS", "3"))
    if hops < 1:
        hops = 1
    scratch_raw = os.environ.get("SCRATCH_ROOT", str(PROJECT_ROOT / "scratch"))
    scratch = Path(scratch_raw).expanduser().resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    agents_raw = os.environ.get("AGENTS_FILE", "").strip()
    agents_file = Path(agents_raw).expanduser().resolve() if agents_raw else None
    agent_path = os.environ.get("AGENT_PATH", "").strip() or None
    pin = os.environ.get("APPROVER_PIN", "").strip()
    return Settings(
        room_token=token,
        data_dir=path,
        host=host,
        port=port,
        cli_timeout_seconds=timeout,
        headless_timeout_seconds=headless_timeout,
        max_handoff_hops=hops,
        scratch_root=scratch,
        agents_file=agents_file,
        agent_path=agent_path,
        approver_pin_hash=hash_pin(pin) if pin else "",
        require_approver_pin=_env_flag("REQUIRE_APPROVER_PIN"),
        inbound_require_agent_key=_env_flag("INBOUND_REQUIRE_AGENT_KEY"),
    )
