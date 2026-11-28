"""SQLite storage for rooms, messages, agents, approvals, and audit events."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from agent_room.models import Agent, AgentStatus, Approval, AuditEvent, Job, Message
from agent_room.redact import redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    UNIQUE(room_id, name)
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    author TEXT NOT NULL,
    author_kind TEXT NOT NULL,
    body TEXT NOT NULL,
    reply_to TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    agent_id TEXT,
    agent_name TEXT,
    action_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by TEXT
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    room_id TEXT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_room_created ON messages(room_id, created_at);
CREATE INDEX IF NOT EXISTS idx_approvals_room_status ON approvals(room_id, status);
CREATE INDEX IF NOT EXISTS idx_audit_room_created ON audit_events(room_id, created_at);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    root_message_id TEXT NOT NULL,
    trigger_message_id TEXT NOT NULL,
    agent_id TEXT,
    agent_name TEXT NOT NULL,
    hop INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    error TEXT,
    actor TEXT NOT NULL DEFAULT 'operator',
    created_at TEXT NOT NULL,
    started_at TEXT,
    accepted_at TEXT,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_root ON jobs(root_message_id, status);
CREATE INDEX IF NOT EXISTS idx_jobs_room_created ON jobs(room_id, created_at);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response_json TEXT NOT NULL,
    message_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- An agent reply that names claude or codex does not start them. It leaves a
-- suggestion the operator can run with one tap.
CREATE TABLE IF NOT EXISTS suggestions (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    source_message_id TEXT NOT NULL,
    note_message_id TEXT NOT NULL,
    suggested_by TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    run_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_suggestions_note ON suggestions(note_message_id);

CREATE TABLE IF NOT EXISTS agent_status (
    room_id TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    PRIMARY KEY (room_id, name)
);
"""


# The agent crew lives in the main room. Other channels share that roster.
HOME_ROOM = "main"
CHANNELS = (
    ("main", "Main Room"),
    ("builds", "Builds"),
    ("research", "Research"),
    ("alerts", "Alerts"),
)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id() -> str:
    return str(uuid.uuid4())


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def seed_defaults(self, cli_command: list[str]) -> None:
        with self._lock:
            for room_id, room_name in CHANNELS:
                self._conn.execute(
                    "INSERT OR IGNORE INTO rooms (id, name, created_at) VALUES (?, ?, ?)",
                    (room_id, room_name, now_iso()),
                )
            self._ensure_agent_locked(
                "echo",
                "main",
                "echo",
                "echo",
                {},
            )
            self._ensure_agent_locked(
                "cli",
                "main",
                "cli",
                "cli",
                {"command": cli_command, "timeout_seconds": 15},
            )
            self._ensure_agent_locked(
                "grok",
                "main",
                "grok",
                "grok_bot",
                {
                    "webhook_url": "",
                    "webhook_key": "",
                    "enabled": False,
                },
            )
            self._conn.commit()

    def seed_headless_agents(self, specs: list[dict[str, Any]]) -> None:
        """Insert or refresh builtin headless agents (claude, codex, muse, hermes)."""
        with self._lock:
            for spec in specs:
                name = str(spec.get("name") or "").lower()
                if not name:
                    continue
                kind = str(spec.get("kind") or "headless")
                agent_id = str(spec.get("id") or name)
                config = {key: value for key, value in spec.items() if key not in {"id", "name", "kind"}}
                existing = self._conn.execute(
                    "SELECT id FROM agents WHERE room_id = ? AND name = ?",
                    ("main", name),
                ).fetchone()
                if existing is None:
                    self._conn.execute(
                        """
                        INSERT INTO agents (id, room_id, name, kind, config_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (agent_id, "main", name, kind, json.dumps(config), now_iso()),
                    )
                else:
                    self._conn.execute(
                        """
                        UPDATE agents
                        SET kind = ?, config_json = ?
                        WHERE room_id = ? AND name = ?
                        """,
                        (kind, json.dumps(config), "main", name),
                    )
            self._conn.commit()

    def _ensure_agent_locked(
        self, agent_id: str, room_id: str, name: str, kind: str, config: dict[str, Any]
    ) -> None:
        existing = self._conn.execute(
            "SELECT id FROM agents WHERE room_id = ? AND name = ?",
            (room_id, name.lower()),
        ).fetchone()
        if existing is None:
            self._conn.execute(
                """
                INSERT INTO agents (id, room_id, name, kind, config_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (agent_id, room_id, name.lower(), kind, json.dumps(config), now_iso()),
            )

    def get_room(self, room_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
        return dict(row) if row else None

    def list_rooms(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM rooms ORDER BY created_at, rowid").fetchall()
        return [dict(r) for r in rows]

    def list_messages(self, room_id: str, limit: int = 200) -> list[Message]:
        """Return the newest `limit` messages, oldest first."""
        messages, _has_more = self.list_messages_page(room_id, limit=limit)
        return messages

    def list_messages_page(
        self, room_id: str, limit: int = 100, before_id: str | None = None
    ) -> tuple[list[Message], bool]:
        """Return one page of history, oldest first, plus whether older messages exist.

        Why rowid: created_at only has one-second precision and ids are random,
        so rowid (insert order) is the only reliable chat order and paging cursor.
        """
        limit = max(1, int(limit))
        with self._lock:
            before_rowid = None
            if before_id:
                row = self._conn.execute(
                    "SELECT rowid FROM messages WHERE id = ? AND room_id = ?",
                    (before_id, room_id),
                ).fetchone()
                before_rowid = row[0] if row else None
            if before_rowid is None:
                rows = self._conn.execute(
                    "SELECT * FROM messages WHERE room_id = ? ORDER BY rowid DESC LIMIT ?",
                    (room_id, limit + 1),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM messages
                    WHERE room_id = ? AND rowid < ?
                    ORDER BY rowid DESC
                    LIMIT ?
                    """,
                    (room_id, before_rowid, limit + 1),
                ).fetchall()
        # One extra row tells us whether an older page exists.
        has_more = len(rows) > limit
        newest_first = rows[:limit]
        return [self._message(r) for r in reversed(newest_first)], has_more

    def get_message(self, message_id: str) -> Message | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        return self._message(row) if row else None

    def insert_message(
        self,
        room_id: str,
        author: str,
        author_kind: str,
        body: str,
        reply_to: str | None = None,
        message_id: str | None = None,
    ) -> Message:
        msg = Message(
            id=message_id or new_id(),
            room_id=room_id,
            author=author,
            author_kind=author_kind,
            body=body,
            reply_to=reply_to,
            created_at=now_iso(),
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO messages (id, room_id, author, author_kind, body, reply_to, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (msg.id, msg.room_id, msg.author, msg.author_kind, msg.body, msg.reply_to, msg.created_at),
            )
            self._conn.commit()
        return msg

    def list_agents(self, room_id: str) -> list[Agent]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM agents WHERE room_id = ? ORDER BY name",
                (room_id,),
            ).fetchall()
            if not rows and room_id != HOME_ROOM:
                rows = self._conn.execute(
                    "SELECT * FROM agents WHERE room_id = ? ORDER BY name",
                    (HOME_ROOM,),
                ).fetchall()
        return [self._agent(r) for r in rows]

    def get_agent_by_name(self, room_id: str, name: str) -> Agent | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM agents WHERE room_id = ? AND name = ?",
                (room_id, name.lower()),
            ).fetchone()
            if row is None and room_id != HOME_ROOM:
                row = self._conn.execute(
                    "SELECT * FROM agents WHERE room_id = ? AND name = ?",
                    (HOME_ROOM, name.lower()),
                ).fetchone()
        return self._agent(row) if row else None

    def get_agent_by_id(self, agent_id: str) -> Agent | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
        return self._agent(row) if row else None

    def update_agent_config(self, agent_id: str, config: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE agents SET config_json = ? WHERE id = ?",
                (json.dumps(config), agent_id),
            )
            self._conn.commit()

    def insert_approval(
        self,
        room_id: str,
        action_type: str,
        summary: str,
        payload: dict[str, Any],
        agent_id: str | None = None,
        agent_name: str | None = None,
    ) -> Approval:
        item = Approval(
            id=new_id(),
            room_id=room_id,
            agent_id=agent_id,
            agent_name=agent_name,
            action_type=action_type,
            summary=summary,
            payload=redact(payload) if payload else {},
            status="pending",
            created_at=now_iso(),
            decided_at=None,
            decided_by=None,
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO approvals (
                    id, room_id, agent_id, agent_name, action_type, summary,
                    payload_json, status, created_at, decided_at, decided_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    item.room_id,
                    item.agent_id,
                    item.agent_name,
                    item.action_type,
                    item.summary,
                    json.dumps(item.payload),
                    item.status,
                    item.created_at,
                    item.decided_at,
                    item.decided_by,
                ),
            )
            self._conn.commit()
        return item

    def list_all_approvals(self, status: str | None = None, limit: int = 100) -> list[Approval]:
        """Approvals from every channel, oldest first, so 'approve next' takes the oldest."""
        sql = "SELECT * FROM approvals"
        args: list[Any] = []
        if status:
            sql += " WHERE status = ?"
            args.append(status)
        sql += " ORDER BY created_at ASC, rowid ASC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [self._approval(r) for r in rows]

    def list_approvals(self, room_id: str, status: str | None = None) -> list[Approval]:
        sql = "SELECT * FROM approvals WHERE room_id = ?"
        args: list[Any] = [room_id]
        if status:
            sql += " AND status = ?"
            args.append(status)
        sql += " ORDER BY created_at DESC"
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [self._approval(r) for r in rows]

    def get_approval(self, approval_id: str) -> Approval | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        return self._approval(row) if row else None

    def set_approval_status(self, approval_id: str, status: str, decided_by: str) -> Approval | None:
        if status not in {"approved", "rejected"}:
            raise ValueError("status must be approved or rejected")
        with self._lock:
            row = self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
            if row is None:
                return None
            current = self._approval(row)
            if current.status != "pending":
                return current
            decided_at = now_iso()
            self._conn.execute(
                """
                UPDATE approvals
                SET status = ?, decided_at = ?, decided_by = ?
                WHERE id = ?
                """,
                (status, decided_at, decided_by, approval_id),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        return self._approval(row)

    def insert_audit(
        self,
        event_type: str,
        actor: str,
        details: dict[str, Any] | None = None,
        room_id: str | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            id=new_id(),
            room_id=room_id,
            event_type=event_type,
            actor=actor,
            details=redact(details or {}),
            created_at=now_iso(),
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO audit_events (id, room_id, event_type, actor, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.room_id,
                    event.event_type,
                    event.actor,
                    json.dumps(event.details),
                    event.created_at,
                ),
            )
            self._conn.commit()
        return event

    def list_audit(self, room_id: str, limit: int = 200) -> list[AuditEvent]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM audit_events
                WHERE room_id IS ? OR room_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (room_id, room_id, limit),
            ).fetchall()
        return [self._audit(r) for r in rows]


    def insert_job(
        self,
        room_id: str,
        root_message_id: str,
        trigger_message_id: str,
        agent_name: str,
        agent_id: str | None,
        hop: int = 0,
        actor: str = "operator",
        job_id: str | None = None,
    ) -> Job:
        job = Job(
            id=job_id or new_id(),
            room_id=room_id,
            root_message_id=root_message_id,
            trigger_message_id=trigger_message_id,
            agent_id=agent_id,
            agent_name=agent_name,
            hop=hop,
            status="queued",
            error=None,
            created_at=now_iso(),
            actor=actor,
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO jobs (
                    id, room_id, root_message_id, trigger_message_id, agent_id, agent_name,
                    hop, status, error, actor, created_at, started_at, accepted_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id, job.room_id, job.root_message_id, job.trigger_message_id,
                    job.agent_id, job.agent_name, job.hop, job.status, job.error, job.actor,
                    job.created_at, job.started_at, job.accepted_at, job.finished_at,
                ),
            )
            self._conn.commit()
        return job

    def get_job(self, job_id: str) -> Job | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(row) if row else None

    def list_jobs(self, room_id: str, root_message_id: str | None = None, limit: int = 200) -> list[Job]:
        with self._lock:
            if root_message_id:
                rows = self._conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE room_id = ? AND root_message_id = ?
                    ORDER BY created_at ASC, id ASC
                    LIMIT ?
                    """,
                    (room_id, root_message_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE room_id = ?
                    ORDER BY created_at DESC, id DESC
                    LIMIT ?
                    """,
                    (room_id, limit),
                ).fetchall()
        return [self._job(r) for r in rows]

    def list_queued_jobs(self) -> list[Job]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at ASC, id ASC"
            ).fetchall()
        return [self._job(r) for r in rows]

    def claim_job(self, job_id: str, busy_agents: set[str]) -> Job | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None or row["status"] != "queued":
                return None
            if row["agent_name"] in busy_agents:
                return None
            started = now_iso()
            self._conn.execute(
                "UPDATE jobs SET status = 'running', started_at = ? WHERE id = ? AND status = 'queued'",
                (started, job_id),
            )
            if self._conn.execute("SELECT changes()").fetchone()[0] != 1:
                self._conn.commit()
                return None
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(row) if row else None

    def mark_job_accepted(self, job_id: str) -> Job | None:
        accepted = now_iso()
        with self._lock:
            self._conn.execute(
                """
                UPDATE jobs SET accepted_at = COALESCE(accepted_at, ?), status = CASE
                    WHEN status = 'running' THEN 'accepted'
                    ELSE status
                END
                WHERE id = ?
                """,
                (accepted, job_id),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(row) if row else None

    def cancel_queued_job(self, job_id: str) -> Job | None:
        """Cancel a job only if it has not started. Returns it, or None if it already left the queue."""
        with self._lock:
            self._conn.execute(
                "UPDATE jobs SET status = 'cancelled', finished_at = ? WHERE id = ? AND status = 'queued'",
                (now_iso(), job_id),
            )
            changed = self._conn.execute("SELECT changes()").fetchone()[0] == 1
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(row) if changed and row else None

    def finish_job(self, job_id: str, status: str, error: str | None = None) -> Job | None:
        finished = now_iso()
        with self._lock:
            self._conn.execute(
                "UPDATE jobs SET status = ?, error = ?, finished_at = ? WHERE id = ?",
                (status, error, finished, job_id),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(row) if row else None

    def root_jobs_pending(self, root_message_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS n FROM jobs
                WHERE root_message_id = ? AND status IN ('queued', 'running', 'accepted')
                """,
                (root_message_id,),
            ).fetchone()
        return bool(row["n"] if row else 0)

    def get_idempotency(self, key: str) -> dict[str, Any] | None:
        """A saved reply for this key, if it is younger than 24 hours."""
        self.purge_idempotency()
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM idempotency_keys WHERE key = ?",
                (key,),
            ).fetchone()
        return dict(row) if row else None

    def purge_idempotency(self, max_age_seconds: int = 24 * 3600) -> int:
        """Drop keys older than a day, so the table cannot grow forever."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=max_age_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            cur = self._conn.execute("DELETE FROM idempotency_keys WHERE created_at < ?", (cutoff,))
            self._conn.commit()
        return cur.rowcount

    def save_idempotency(
        self, key: str, room_id: str, request_hash: str, response: dict[str, Any], message_id: str
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO idempotency_keys (key, room_id, request_hash, response_json, message_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (key, room_id, request_hash, json.dumps(response), message_id, now_iso()),
            )
            self._conn.commit()

    def insert_suggestion(
        self, room_id: str, source_message_id: str, note_message_id: str, suggested_by: str, agent_name: str
    ) -> dict[str, Any]:
        row = {
            "id": new_id(),
            "room_id": room_id,
            "source_message_id": source_message_id,
            "note_message_id": note_message_id,
            "suggested_by": suggested_by,
            "agent_name": agent_name,
            "status": "pending",
            "created_at": now_iso(),
            "run_at": None,
        }
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO suggestions (
                    id, room_id, source_message_id, note_message_id, suggested_by,
                    agent_name, status, created_at, run_at
                ) VALUES (:id, :room_id, :source_message_id, :note_message_id, :suggested_by,
                          :agent_name, :status, :created_at, :run_at)
                """,
                row,
            )
            self._conn.commit()
        return row

    def get_suggestion(self, suggestion_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone()
        return dict(row) if row else None

    def claim_suggestion(self, suggestion_id: str) -> dict[str, Any] | None:
        """Mark a pending suggestion as run. Returns None if it was not pending (no double runs)."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE suggestions SET status = 'run', run_at = ? WHERE id = ? AND status = 'pending'",
                (now_iso(), suggestion_id),
            )
            self._conn.commit()
            if cur.rowcount != 1:
                return None
            row = self._conn.execute("SELECT * FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone()
        return dict(row) if row else None

    def suggestions_for_notes(self, note_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Suggestions keyed by the system note that shows them, for the message list."""
        if not note_ids:
            return {}
        marks = ",".join("?" for _ in note_ids)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM suggestions WHERE note_message_id IN ({marks})", list(note_ids)
            ).fetchall()
        return {row["note_message_id"]: dict(row) for row in rows}

    def replace_agent_statuses(self, room_id: str, statuses: list[AgentStatus]) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM agent_status WHERE room_id = ?", (room_id,))
            for item in statuses:
                self._conn.execute(
                    """
                    INSERT INTO agent_status (room_id, name, status, reason, checked_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (item.room_id, item.name, item.status, item.reason, item.checked_at),
                )
            self._conn.commit()

    def upsert_agent_status(self, item: AgentStatus) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO agent_status (room_id, name, status, reason, checked_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(room_id, name) DO UPDATE SET
                    status = excluded.status,
                    reason = excluded.reason,
                    checked_at = excluded.checked_at
                """,
                (item.room_id, item.name, item.status, item.reason, item.checked_at),
            )
            self._conn.commit()

    def get_agent_status(self, room_id: str, name: str) -> AgentStatus | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM agent_status WHERE room_id = ? AND name = ?",
                (room_id, name.lower()),
            ).fetchone()
        return self._status(row) if row else None

    def list_agent_statuses(self, room_id: str) -> list[AgentStatus]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM agent_status WHERE room_id = ? ORDER BY name",
                (room_id,),
            ).fetchall()
            if not rows and room_id != HOME_ROOM:
                rows = self._conn.execute(
                    "SELECT * FROM agent_status WHERE room_id = ? ORDER BY name",
                    (HOME_ROOM,),
                ).fetchall()
        return [self._status(r) for r in rows]

    def _job(self, row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            room_id=row["room_id"],
            root_message_id=row["root_message_id"],
            trigger_message_id=row["trigger_message_id"],
            agent_id=row["agent_id"],
            agent_name=row["agent_name"],
            hop=row["hop"],
            status=row["status"],
            error=row["error"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            accepted_at=row["accepted_at"],
            finished_at=row["finished_at"],
            actor=row["actor"] if "actor" in row.keys() else "operator",
        )

    def _status(self, row: sqlite3.Row) -> AgentStatus:
        return AgentStatus(
            room_id=row["room_id"],
            name=row["name"],
            status=row["status"],
            reason=row["reason"],
            checked_at=row["checked_at"],
        )

    def _message(self, row: sqlite3.Row) -> Message:
        return Message(
            id=row["id"],
            room_id=row["room_id"],
            author=row["author"],
            author_kind=row["author_kind"],
            body=row["body"],
            reply_to=row["reply_to"],
            created_at=row["created_at"],
        )

    def _agent(self, row: sqlite3.Row) -> Agent:
        return Agent(
            id=row["id"],
            room_id=row["room_id"],
            name=row["name"],
            kind=row["kind"],
            config=json.loads(row["config_json"] or "{}"),
            created_at=row["created_at"],
        )

    def _approval(self, row: sqlite3.Row) -> Approval:
        return Approval(
            id=row["id"],
            room_id=row["room_id"],
            agent_id=row["agent_id"],
            agent_name=row["agent_name"],
            action_type=row["action_type"],
            summary=row["summary"],
            payload=json.loads(row["payload_json"] or "{}"),
            status=row["status"],
            created_at=row["created_at"],
            decided_at=row["decided_at"],
            decided_by=row["decided_by"],
        )

    def _audit(self, row: sqlite3.Row) -> AuditEvent:
        return AuditEvent(
            id=row["id"],
            room_id=row["room_id"],
            event_type=row["event_type"],
            actor=row["actor"],
            details=json.loads(row["details_json"] or "{}"),
            created_at=row["created_at"],
        )
