"""Echo test adapter. Replies with the message text and can hold an outbound action."""

from __future__ import annotations

import re

from agent_room.models import AdapterResult, OutboundAction, ThreadContext

OUTBOUND_RE = re.compile(r"outbound:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
MENTION_RE = re.compile(r"@echo\b", re.IGNORECASE)
HANDOFF_RE = re.compile(r"\bhandoff:@([A-Za-z0-9_-]+)", re.IGNORECASE)


class EchoAdapter:
    kind = "echo"

    def handle(self, context: ThreadContext) -> AdapterResult:
        cleaned = MENTION_RE.sub("", context.message.body).strip()
        outbound: list[OutboundAction] = []
        match = OUTBOUND_RE.search(cleaned)
        if match:
            summary = match.group(1).strip()[:200]
            outbound.append(
                OutboundAction(
                    action_type="notify",
                    summary=summary or "notify",
                    payload={"text": summary},
                )
            )
            cleaned = OUTBOUND_RE.sub("", cleaned).strip()
        cleaned = HANDOFF_RE.sub(r"@\1", cleaned).strip()
        reply = f"echo: {cleaned}" if cleaned else "echo: (empty)"
        return AdapterResult(reply=reply, outbound=outbound)
