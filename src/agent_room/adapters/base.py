"""Adapter interface and a small registry."""

from __future__ import annotations

from typing import Protocol

from agent_room.models import AdapterResult, ThreadContext


class AgentAdapter(Protocol):
    kind: str

    def handle(self, context: ThreadContext) -> AdapterResult:
        ...


class AdapterRegistry:
    def __init__(self) -> None:
        self._by_kind: dict[str, AgentAdapter] = {}

    def register(self, adapter: AgentAdapter) -> None:
        self._by_kind[adapter.kind] = adapter

    def get(self, kind: str) -> AgentAdapter | None:
        return self._by_kind.get(kind)
