from __future__ import annotations

import os
from pathlib import Path

# Importing agent_room runs load_dotenv(), which copies the live .env into
# os.environ (real ROOM_TOKEN, CLAUDE_AVAILABLE=1, ...). Tests must not depend on
# the machine they run on, so drop every variable that import added.
_ENV_BEFORE_IMPORT = set(os.environ)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from agent_room.adapters.cli import default_python  # noqa: E402
from agent_room.app import create_app  # noqa: E402
from agent_room.config import Settings, hash_pin  # noqa: E402

LIVE_ENV_KEYS = sorted(set(os.environ) - _ENV_BEFORE_IMPORT)
for _key in LIVE_ENV_KEYS:
    os.environ.pop(_key, None)


TEST_TOKEN = "test-token-not-for-production"
# Approver PIN for tests only. The live one lives in .env and is never in code.
TEST_PIN = "24681357"


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    path = tmp_path / "data"
    path.mkdir()
    return path


@pytest.fixture
def settings(data_dir: Path) -> Settings:
    return Settings(
        room_token=TEST_TOKEN,
        data_dir=data_dir,
        host="127.0.0.1",
        port=8080,
        cli_timeout_seconds=8.0,
        headless_timeout_seconds=8.0,
        max_handoff_hops=3,
        scratch_root=data_dir.parent / "scratch",
        agents_file=None,
        approver_pin_hash=hash_pin(TEST_PIN),
        # Most tests exercise the stricter mode. tests/test_flags_off.py covers the defaults.
        require_approver_pin=True,
        inbound_require_agent_key=True,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app) -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


@pytest.fixture
def python_bin() -> str:
    return default_python()
