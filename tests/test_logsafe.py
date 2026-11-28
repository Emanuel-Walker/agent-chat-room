"""A room token must never reach a log line, whatever path it takes."""

from __future__ import annotations

import logging

import pytest

from tests.conftest import TEST_TOKEN


class ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


@pytest.fixture
def capture(app):
    # create_app (via the app fixture) installs the filters we are testing.
    # Pin the level so INFO lines are kept no matter what ran before.
    handlers, levels = {}, {}
    for name in ("uvicorn.access", "uvicorn.error", "agent_room"):
        logger = logging.getLogger(name)
        levels[name] = logger.level
        logger.setLevel(logging.DEBUG)
        handler = ListHandler()
        logger.addHandler(handler)
        handlers[name] = handler
    yield handlers
    for name, handler in handlers.items():
        logging.getLogger(name).removeHandler(handler)
        logging.getLogger(name).setLevel(levels[name])


def test_access_log_hides_token_in_query_string(capture):
    # Same shape uvicorn uses: '%s - "%s %s HTTP/%s" %d'
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000", "GET", f"/api/rooms/main/events?token={TEST_TOKEN}&x=1", "1.1", 401,
    )
    line = capture["uvicorn.access"].lines[-1]
    assert TEST_TOKEN not in line
    assert "token=[redacted]" in line
    assert "x=1" in line


@pytest.mark.parametrize("param", ["access_token", "api_key", "secret", "auth"])
def test_access_log_hides_other_secret_params(capture, param):
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", f"/x?{param}=abc123def", "1.1", 200
    )
    assert "abc123def" not in capture["uvicorn.access"].lines[-1]


def test_any_log_line_hides_the_exact_token(capture):
    logging.getLogger("uvicorn.error").warning("bad header %s", f"Bearer {TEST_TOKEN}")
    logging.getLogger("agent_room").error(f"oops {TEST_TOKEN} leaked")
    assert all(TEST_TOKEN not in line for line in capture["uvicorn.error"].lines + capture["agent_room"].lines)


def test_filters_are_installed_once(app, settings):
    from agent_room.app import create_app

    create_app(settings)
    filters = [f for f in logging.getLogger("uvicorn.access").filters if type(f).__name__ == "SecretLogFilter"]
    assert len(filters) == 1


def test_live_env_does_not_leak_into_tests():
    import os

    # The live .env sets these on the host. Tests must never see them.
    assert "ROOM_TOKEN" not in os.environ
    assert "CLAUDE_AVAILABLE" not in os.environ
