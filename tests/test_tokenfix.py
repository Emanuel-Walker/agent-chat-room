"""Token + response fix (Nov 26, 2026): spaced mentions, untagged hint, smooth crew strip."""

from __future__ import annotations

from agent_room.app import STATIC_DIR
from agent_room.routing import UNTAGGED_HINT, parse_mentions, untagged_hint


def _read(name: str) -> str:
    return (STATIC_DIR / name).read_text("utf-8")


def test_spaced_all_counts_as_a_roll_call():
    # the owner typed "hello everyone @ all" and nothing happened.
    assert parse_mentions("hello everyone @ all") == ["all"]
    assert parse_mentions("@ claude look at this") == ["claude"]


def test_spaced_mention_only_matches_crew_names():
    assert parse_mentions("meet @ 5 by the door") == []
    assert parse_mentions("prices @ home") == []


def test_mentions_keep_message_order_and_no_duplicates():
    assert parse_mentions("@codex then @ claude then @codex") == ["codex", "claude"]


def test_untagged_hint_only_for_messages_that_tag_nobody():
    assert untagged_hint("hello") == UNTAGGED_HINT
    assert untagged_hint("@claude hi") is None
    assert untagged_hint("hi @ all") is None


def test_post_returns_hint_and_does_not_store_it(client, auth):
    res = client.post("/api/rooms/main/messages", headers=auth, json={"body": "hello"}).json()
    assert res["hint"] == UNTAGGED_HINT
    bodies = [m["body"] for m in client.get("/api/rooms/main/messages", headers=auth).json()["messages"]]
    assert UNTAGGED_HINT not in bodies


def test_post_with_a_mention_has_no_hint(client, auth):
    res = client.post("/api/rooms/main/messages", headers=auth, json={"body": "@all hi"}).json()
    assert res["hint"] is None
    assert any("·" in m["body"] for m in res["replies"])


def test_ui_shows_the_hint():
    js = _read("app.js")
    assert "if (result.hint) toast(result.hint" in js


def test_crew_strip_hides_native_scrollbar_and_fades_edges():
    css = _read("app.css")
    block = css.split(".crew {", 1)[1].split("}", 1)[0]
    assert "scrollbar-width: none" in block
    assert "mask-image" in block
    assert ".crew::-webkit-scrollbar { display: none; }" in css
    assert ".crew.more-left" in css and ".crew.more-right" in css


def test_wheel_scrolls_the_crew_strip_sideways():
    js = _read("app.js")
    assert '$("crew").addEventListener("wheel", crewWheel, { passive: false })' in js
    assert "function updateCrewFades()" in js


def test_service_worker_cache_bumped_for_new_shell():
    assert 'const CACHE = "agent-room-shell-v4";' in _read("sw.js")
