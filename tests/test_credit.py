"""Credit kit: notice, license attribution, badge, and a one-time local line."""

from __future__ import annotations

import builtins
import logging
import os
from pathlib import Path

from fastapi.testclient import TestClient

import agent_room.credit as credit
from agent_room.app import create_app
from agent_room.credit import (
    CREDIT_LINE,
    MARKER_NAME,
    PROVENANCE,
    credit_dir_for,
    default_credit_dir,
    show_credit_once,
)

ROOT = Path(__file__).resolve().parents[1]


def test_notice_credits_learnfrommanny():
    text = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert (
        "Created by Manny (@learnfrommanny). "
        "Copies, forks and derivatives must keep this notice and credit @learnfrommanny."
    ) in text
    assert "https://github.com/Emanuel-Walker" in text
    assert 'The in-app credit "built by @learnfrommanny" is a reasonable author attribution.' in text
    assert "Modified versions must preserve it." in text


def test_license_keeps_agpl_and_adds_section_7_attribution():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("                    GNU AFFERO GENERAL PUBLIC LICENSE")
    assert "Version 3, 19 November 2007" in text
    assert "changing it is not allowed." in text
    end = text.index("END OF TERMS AND CONDITIONS")
    extra = text[end:]
    assert "section 7(b)" in extra
    assert "@learnfrommanny" in extra
    assert "NOTICE" in extra
    assert "reasonable author attribution" in extra
    assert "built by @learnfrommanny" in extra
    assert "Modified versions must preserve that credit." in extra
    assert 'The name "Agent Chat Room" and its logo belong to Manny.' in extra
    assert "They are not licensed under the GNU Affero General Public License v3." in extra
    # The AGPL body itself stays free of the new credit.
    assert "@learnfrommanny" not in text[:end]


def test_readme_badge_links_to_the_author():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    badge = (
        '<a href="https://github.com/Emanuel-Walker">'
        '<img alt="Built by @learnfrommanny" '
        'src="https://img.shields.io/badge/Built%20by-%40learnfrommanny-blue"></a>'
    )
    assert badge in text
    assert text.index(badge) < text.index("## The problem")


def test_readme_byline_uses_public_name():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Built by **Manny Walker**, AI cybersecurity builder." in text
    assert "Emanuel Walker" not in text
    assert "emanuelwalker.com" not in text
    assert "chatgpt.site" not in text


def test_provenance_tag_is_a_source_constant():
    assert PROVENANCE == "lfm-provenance:agent-chat-room"
    source = (ROOT / "src" / "agent_room" / "credit.py").read_text(encoding="utf-8")
    assert PROVENANCE in source
    for banned in ("urllib", "requests", "http.client", "urlopen", "socket"):
        assert banned not in source


def test_page_carries_a_quiet_credit_and_provenance():
    html = (ROOT / "src" / "agent_room" / "static" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "src" / "agent_room" / "static" / "app.css").read_text(encoding="utf-8")
    assert '<meta name="provenance" content="lfm-provenance:agent-chat-room">' in html
    assert 'data-provenance="lfm-provenance:agent-chat-room"' in html
    assert 'aria-label="built by @learnfrommanny"' in html
    assert ">built by @learnfrommanny</footer>" in html
    assert ".built-by" in css
    assert "color-mix" in css
    assert "pointer-events: none" in css
    assert "env(safe-area-inset-bottom)" in css
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "lfm-provenance" not in readme


def test_prints_once_and_writes_a_local_marker(tmp_path, capsys):
    show_credit_once(marker_dir=tmp_path)
    assert capsys.readouterr().out == CREDIT_LINE + "\n"
    marker = tmp_path / MARKER_NAME
    assert marker.read_text(encoding="utf-8") == CREDIT_LINE + "\n"
    show_credit_once(marker_dir=tmp_path)
    assert capsys.readouterr().out == ""


def test_credit_failure_does_not_raise(tmp_path, capsys):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    show_credit_once(marker_dir=blocker / "credit")
    assert capsys.readouterr().out == ""


def test_pytest_does_not_touch_the_user_cache(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "tests/test_credit.py::test")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    show_credit_once()
    assert capsys.readouterr().out == ""
    assert not (tmp_path / "cache").exists()
    assert not (tmp_path / "local").exists()


def test_real_start_uses_the_cache_dir(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
        marker = tmp_path / "local" / "agent-chat-room" / MARKER_NAME
    else:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
        marker = tmp_path / "xdg" / "agent-chat-room" / MARKER_NAME
    show_credit_once()
    assert marker.read_text(encoding="utf-8") == CREDIT_LINE + "\n"
    assert capsys.readouterr().out == CREDIT_LINE + "\n"


def test_failed_print_does_not_consume_the_credit(monkeypatch, tmp_path, capsys):
    seen = {"n": 0}
    original = builtins.print

    def flaky(*args, **kwargs):
        seen["n"] += 1
        if seen["n"] == 1:
            raise OSError("stdout closed")
        original(*args, **kwargs)

    monkeypatch.setattr("agent_room.credit.print", flaky, raising=False)
    show_credit_once(marker_dir=tmp_path)
    assert not (tmp_path / MARKER_NAME).exists()
    assert capsys.readouterr().out == ""
    show_credit_once(marker_dir=tmp_path)
    assert capsys.readouterr().out == CREDIT_LINE + "\n"
    assert (tmp_path / MARKER_NAME).is_file()


def test_cache_dir_linux_macos_and_windows(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setattr("agent_room.credit.Path.home", lambda: tmp_path)
    assert credit_dir_for("posix", "linux") == tmp_path / ".cache" / "agent-chat-room"

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert credit_dir_for("posix", "linux") == tmp_path / "xdg" / "agent-chat-room"
    if os.name != "nt":
        assert default_credit_dir() == tmp_path / "xdg" / "agent-chat-room"

    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    assert credit_dir_for("posix", "darwin") == tmp_path / "Library" / "Caches" / "agent-chat-room"

    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert credit_dir_for("nt", "win32") == tmp_path / "AppData" / "Local" / "agent-chat-room"
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert credit_dir_for("nt", "win32") == tmp_path / "local" / "agent-chat-room"


def test_startup_logs_provenance_once(settings, monkeypatch, caplog):
    monkeypatch.setattr(credit, "_provenance_logged", False)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        with TestClient(create_app(settings)):
            pass
        with TestClient(create_app(settings)):
            pass
    assert caplog.messages.count(PROVENANCE) == 1


def test_served_page_includes_the_credit(client):
    page = client.get("/")
    assert page.status_code == 200
    assert 'aria-label="built by @learnfrommanny"' in page.text
    assert 'content="lfm-provenance:agent-chat-room"' in page.text


def test_create_app_runs_the_credit(settings, monkeypatch):
    calls = []
    monkeypatch.setattr("agent_room.app.show_credit_once", lambda: calls.append(True))
    create_app(settings)
    assert calls == [True]
