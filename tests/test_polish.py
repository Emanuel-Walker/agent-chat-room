"""Polish pass (Nov 26, 2026): robots everywhere, a robot app icon, one type and spacing system."""

from __future__ import annotations

import hashlib
import json
import re
import struct

from agent_room.app import STATIC_DIR

APP_NAME = "Agent Chat Room"
# The login card the owner approved. Its markup must not change in this pass.
GATE_SHA256 = "7d0e0f41aa500d27ca690c6aafd4464c9d4ce56a5311b086f2987324c774f3a3"


def _read(name: str) -> str:
    return (STATIC_DIR / name).read_text("utf-8")


def _png_size(path) -> tuple[int, int]:
    # A PNG's width and height sit in the IHDR chunk, right after the 8-byte signature.
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path.name
    return struct.unpack(">II", head[16:24])


def _function_body(js: str, name: str) -> str:
    start = js.index(f"function {name}(")
    end = js.index("\n}\n", start)
    return js[start:end]


def test_login_card_markup_is_unchanged():
    html = _read("index.html")
    gate = re.search(r'<div id="gate">.*?</form>\s*</div>', html, re.S).group(0)
    assert hashlib.sha256(gate.encode()).hexdigest() == GATE_SHA256


def test_no_bracket_faces_left_anywhere():
    for path in STATIC_DIR.rglob("*"):
        if path.suffix in {".js", ".css", ".html", ".svg", ".webmanifest"}:
            text = path.read_text("utf-8")
            assert not re.search(r"\[[o^*\-]_[o^*\-]\]", text), path.name


def test_app_name_everywhere():
    manifest = json.loads(_read("manifest.webmanifest"))
    assert manifest["name"] == APP_NAME
    assert manifest["short_name"] == APP_NAME
    html = _read("index.html")
    assert f'name="apple-mobile-web-app-title" content="{APP_NAME}"' in html
    assert f"<title>{APP_NAME}</title>" in html


def test_icons_are_robots_at_every_size():
    manifest = json.loads(_read("manifest.webmanifest"))
    for icon in manifest["icons"]:
        if icon["type"] != "image/png":
            continue
        path = STATIC_DIR / icon["src"].removeprefix("/static/")
        w, h = (int(n) for n in icon["sizes"].split("x"))
        assert _png_size(path) == (w, h), icon["src"]
    purposes = {i.get("purpose", "any") for i in manifest["icons"]}
    assert {"any", "maskable"} <= purposes
    sizes = {i["sizes"] for i in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    html = _read("index.html")
    touch = re.search(r'rel="apple-touch-icon" href="/static/([^"]+)"', html).group(1)
    assert _png_size(STATIC_DIR / touch) == (180, 180)
    favicon = re.search(r'rel="icon" href="/static/([^"]+)"', html).group(1)
    # /static is cached for a year as immutable, so a new icon needs a new file name.
    for name in [touch, favicon] + [i["src"] for i in manifest["icons"]]:
        assert re.search(r"-v\d+\.(png|svg)$", name), name
    svg = _read(favicon)
    # The favicon is drawn shapes (the claude robot on the floor line), not text glyphs.
    assert "<text" not in svg
    assert "<circle" in svg and "linearGradient" in svg


def test_service_worker_cache_was_bumped_so_installed_apps_update():
    sw = _read("sw.js")
    assert "agent-room-shell-v2" not in sw
    assert re.search(r'const CACHE = "agent-room-shell-v\d+"', sw)
    html = _read("index.html")
    touch = re.search(r'rel="apple-touch-icon" href="(/static/[^"]+)"', html).group(1)
    assert touch in sw


def test_command_bar_rows_carry_robots():
    js = _read("app.js")
    palette = _function_body(js, "renderPalette")
    assert "robotSvg" in palette or "c.icon" in palette
    cmds = _function_body(js, "commands")
    # Every agent command names the agent whose robot it shows.
    for label in ("Roll call", "Stop @", "Approve next", "Reject next", "Mention @"):
        line = next(l for l in cmds.splitlines() if label in l)
        assert "bot:" in line, label


def test_approvals_and_roll_call_carry_robots_with_status():
    js = _read("app.js")
    # presenceBot is robotSvg with the agent's live status (glow or off).
    assert re.search(r"const presenceBot = \(name\) => robotSvg\(name, isOnline\(name\) \? \"glow\" : \"off\"\)", js)
    assert "presenceBot(" in _function_body(js, "renderApprovals")
    roll = _function_body(js, "rollCallHtml")
    assert "robotSvg" in roll and '"glow"' in roll and '"off"' in roll
    # Message avatars dim when that agent is offline.
    assert "isOnline" in _function_body(js, "messageHtml")


def test_one_type_scale_and_8px_spacing():
    css = _read("app.css")
    scale = dict(re.findall(r"--fs-(\w+):\s*(\d+)px", css))
    assert len(scale) >= 5
    assert sorted(int(v) for v in scale.values()) == [12, 13, 15, 17, 20]
    space = [int(v) for v in re.findall(r"--sp-\d+:\s*(\d+)px", css)]
    assert space and all(v % 4 == 0 for v in space)


def test_transitions_are_150_to_200ms_and_reduced_motion_is_respected():
    css = _read("app.css")
    durations = [int(ms) for ms in re.findall(r"--dur(?:-\w+)?:\s*(\d+)ms", css)]
    assert durations and all(150 <= d <= 200 for d in durations)
    # Every transition uses the shared duration token, never a hard-coded time.
    for decl in re.findall(r"transition:\s*([^;]+);", css):
        if "none" in decl:
            continue
        assert "var(--dur" in decl and not re.search(r"\d+(\.\d+)?m?s\b", decl), decl
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_no_gradients_everywhere_and_no_glass():
    css = _read("app.css")
    # One decorative gradient only: the orange-to-cyan floor line under the login crew.
    # The crew strip edge fade is a mask (it hides cards, it adds no color), so it is not counted.
    decorative = [line for line in css.splitlines() if "linear-gradient" in line and "mask-image" not in line]
    assert len(decorative) == 1
    assert "backdrop-filter" not in css


def test_safe_areas_cover_every_edge():
    css = _read("app.css")
    for side in ("top", "bottom", "left", "right"):
        assert f"env(safe-area-inset-{side})" in css, side


def test_stylesheet_blocks_are_closed():
    # A missing "}" makes Chrome nest every later rule under the open one; html/body then lose height: 100%.
    css = re.sub(r"/\*.*?\*/", "", _read("app.css"), flags=re.S)
    depth = 0
    for ch in css:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        assert depth >= 0
    assert depth == 0
    root = re.search(r":root\s*\{([^{}]*)\}", css)
    assert root and "--lane" in root.group(1)
