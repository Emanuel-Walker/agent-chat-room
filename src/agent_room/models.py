"""Plain data objects used across the room server."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Message:
    id: str
    room_id: str
    author: str
    author_kind: str
    body: str
    reply_to: str | None
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Agent:
    id: str
    room_id: str
    name: str
    kind: str
    config: dict[str, Any]
    created_at: str

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "room_id": self.room_id,
            "name": self.name,
            "kind": self.kind,
            "created_at": self.created_at,
        }


@dataclass
class Approval:
    id: str
    room_id: str
    agent_id: str | None
    agent_name: str | None
    action_type: str
    summary: str
    payload: dict[str, Any]
    status: str
    created_at: str
    decided_at: str | None
    decided_by: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AuditEvent:
    id: str
    room_id: str | None
    event_type: str
    actor: str
    details: dict[str, Any]
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OutboundAction:
    action_type: str
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class AdapterResult:
    reply: str | None = None
    outbound: list[OutboundAction] = field(default_factory=list)


@dataclass
class ThreadContext:
    room_id: str
    agent_id: str
    agent_name: str
    agent_kind: str
    agent_config: dict[str, Any]
    message: Message
    recent: list[Message]
    timeout_seconds: float = 15.0
    # Set by the job runner. cancel_event stops the run; on_partial gets text so far.
    cancel_event: Any = None
    on_partial: Any = None
    # The job this run belongs to. Error notes in the room point to it ("ref <job id>").
    job_id: str | None = None


@dataclass
class Job:
    id: str
    room_id: str
    root_message_id: str
    trigger_message_id: str
    agent_id: str | None
    agent_name: str
    hop: int
    status: str
    error: str | None
    created_at: str
    started_at: str | None = None
    accepted_at: str | None = None
    finished_at: str | None = None
    actor: str = "operator"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AgentStatus:
    room_id: str
    name: str
    status: str
    reason: str
    checked_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

