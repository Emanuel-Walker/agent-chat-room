"""Parse at-mentions and expose a thin router around the job runner."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from agent_room.adapters.base import AdapterRegistry
from agent_room.db import Database
from agent_room.models import Message

MENTION_RE = re.compile(r"(?:^|\s)@([A-Za-z0-9_-]+)")
# "@ all" or "@ claude" with a stray space (easy to type on a phone). Only
# crew names count here, so text like "meet @ 5" never turns into a mention.
SPACED_MENTION_RE = re.compile(r"(?:^|\s)@\s+([A-Za-z0-9_-]+)\b")


UNTAGGED_HINT = (
    "No agent was tagged, so nobody will answer. "
    "Start with @claude, @codex or @muse to ask one, or @all for a roll call."
)


def untagged_hint(body: str) -> str | None:
    """A short tip for a message that tags nobody. Shown once, never stored."""
    return None if parse_mentions(body) else UNTAGGED_HINT


def parse_mentions(body: str) -> list[str]:
    from agent_room.roles import ALL_MENTION, ROLES

    found: list[str] = []
    seen: set[str] = set()
    hits = [(m.start(), m.group(1).lower()) for m in MENTION_RE.finditer(body)]
    for m in SPACED_MENTION_RE.finditer(body):
        name = m.group(1).lower()
        if name == ALL_MENTION or name in ROLES:
            hits.append((m.start(), name))
    for _, name in sorted(hits):
        if name not in seen:
            seen.add(name)
            found.append(name)
    return found


@dataclass
class DispatchResult:
    replies: list[Message]
    approvals: list[object]
    unknown: list[str]
    jobs: list[object] = field(default_factory=list)


def collect_thread(messages: list[Message], root_id: str) -> list[Message]:
    """Return replies in the root thread, parents before children, stable by time."""
    by_parent: dict[str | None, list[Message]] = {}
    for msg in messages:
        by_parent.setdefault(msg.reply_to, []).append(msg)
    collected: list[Message] = []

    def walk(parent_id: str) -> None:
        for msg in by_parent.get(parent_id, []):
            collected.append(msg)
            walk(msg.id)

    walk(root_id)
    return collected


class Router:
    def __init__(
        self,
        db: Database,
        adapters: AdapterRegistry,
        timeout_seconds: float = 15.0,
        max_hops: int = 3,
    ):
        self.db = db
        self.adapters = adapters
        self.timeout_seconds = timeout_seconds
        self._max_hops = max(1, int(max_hops))
        self.runner = None

    @property
    def max_hops(self) -> int:
        return self._max_hops

    @max_hops.setter
    def max_hops(self, value: int) -> None:
        self._max_hops = max(1, int(value))
        if self.runner is not None:
            self.runner.max_hops = self._max_hops

    def dispatch(self, source: Message, actor: str, hop: int = 0, wait: bool = True) -> DispatchResult:
        if self.runner is None:
            raise RuntimeError("Job runner is not attached to the router.")
        if self.runner.max_hops != self._max_hops:
            self.runner.max_hops = self._max_hops
        queued = self.runner.enqueue(source, actor=actor, hop=hop, root_message_id=source.id)
        if wait:
            # Headless agents may take a few minutes. Tests use short stubs.
            self.runner.wait_for_root(source.id, timeout=600.0)
            thread = collect_thread(self.db.list_messages(source.room_id), source.id)
            seen = set()
            approvals = []
            for item in list(queued["approvals"]) + self.db.list_approvals(source.room_id):
                ident = getattr(item, "id", None)
                if ident is not None:
                    if ident in seen:
                        continue
                    seen.add(ident)
                    if getattr(item, "created_at", source.created_at) >= source.created_at:
                        approvals.append(item)
                else:
                    approvals.append(item)
            return DispatchResult(
                replies=thread,
                approvals=approvals,
                unknown=queued["unknown"],
                jobs=queued["jobs"],
            )
        return DispatchResult(
            replies=queued["replies"],
            approvals=queued["approvals"],
            unknown=queued["unknown"],
            jobs=queued["jobs"],
        )
