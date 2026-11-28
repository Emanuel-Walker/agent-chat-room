"""Design pass (Nov 26, 2026): readable title, robot crew avatars, no outside hosts."""

from __future__ import annotations

import re

from agent_room.app import STATIC_DIR
from agent_room.roles import role_for

CREW = ("ari", "claude", "codex", "cursor", "muse", "hermes")


def _read(name: str) -> str:
    return (STATIC_DIR / name).read_text("utf-8")


def test_login_says_agent_room_in_real_text():
    html = _read("index.html")
    # The old figlet art is gone; the title is real, selectable text.
    assert "__  __" not in html and "<pre" not in html
    assert re.search(r"AGENT CHAT\s*</span>\s*<span[^>]*>\s*ROOM", html)
    assert "an isolated verse . a working bridge" in html
    assert 'id="gate-crew"' in html


def test_title_font_is_self_hosted_and_nothing_loads_from_other_hosts():
    css = _read("app.css")
    assert "/static/fonts/title-mono-bold-v1.woff2" in css
    assert (STATIC_DIR / "fonts" / "title-mono-bold-v1.woff2").stat().st_size < 10_000
    for name in ("index.html", "app.css", "app.js"):
        text = _read(name)
        # Links that agents write in messages are fine; nothing the page itself loads may be remote.
        assert not re.search(r"(src|href|url)\s*[=(]\s*[\"']?https?://", text), name
        assert "@import" not in text


def test_font_is_served_with_long_cache(client):
    res = client.get("/static/fonts/title-mono-bold-v1.woff2")
    assert res.status_code == 200
    assert res.headers["content-type"] in ("font/woff2", "application/font-woff2")
    assert "immutable" in res.headers["cache-control"]


def test_every_crew_member_has_its_own_robot():
    js = _read("app.js")
    block = js[js.index("const ROBOTS = {"):js.index("// end ROBOTS")]
    bodies = {}
    for name in CREW:
        m = re.search(rf"\n  {name}: `(.*?)`,\n", block, re.S)
        assert m, f"no robot for {name}"
        bodies[name] = m.group(1)
    # Distinct shapes, not one robot recolored.
    assert len(set(bodies.values())) == len(CREW)
    for name, svg in bodies.items():
        # The page CSP has no 'unsafe-inline' for styles, so style attributes would be dropped.
        assert "style=" not in svg, name
        assert "<script" not in svg and "on" + "load" not in svg, name


def test_robot_motion_respects_reduced_motion():
    css = _read("app.css")
    assert "@keyframes bot-blink" in css and "@keyframes bot-pulse" in css
    reduced = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert "animation: none" in reduced


def test_roles_match_the_crew_list():
    assert role_for("ari") == "chief of staff"
    assert role_for("claude") == "lead dev"
    assert role_for("codex") == "builder"
    assert role_for("cursor") == "coder"
    assert role_for("muse") == "creative"
    assert role_for("hermes") == "standby"
