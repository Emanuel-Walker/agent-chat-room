"""Grok Bot webhook adapter. Config only in this version. Never calls a real webhook."""

from __future__ import annotations

from agent_room.models import AdapterResult, ThreadContext


class GrokBotAdapter:
    kind = "grok_bot"

    def handle(self, context: ThreadContext) -> AdapterResult:
        url = (context.agent_config.get("webhook_url") or "").strip()
        enabled = bool(context.agent_config.get("enabled"))
        if not url:
            return AdapterResult(
                reply="Grok Bot adapter has no webhook URL configured. No webhook was called."
            )
        if not enabled:
            return AdapterResult(
                reply="Grok Bot adapter is in config-only mode. No webhook was called."
            )
        # Even if enabled later, this MVP still refuses to call out.
        return AdapterResult(
            reply="Grok Bot adapter refuses to call external webhooks in this version. No webhook was called."
        )
