"""Background job runner. Agents run in parallel, one active job per agent."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from agent_room.adapters.base import AdapterRegistry
from agent_room.bootcheck import probe_agent, skip_notice
from agent_room.db import Database
from agent_room.models import AdapterResult, Approval, Job, Message, OutboundAction, ThreadContext
from agent_room.roles import ALL_MENTION, roll_call_line
from agent_room.routing import parse_mentions

EmitFn = Callable[[str, dict[str, Any]], None]

# Agents with real tools (shell, file writes). Another agent's reply can only
# suggest them. The operator taps Run to start one. echo and the rest stay automatic.
GATED_AGENTS = frozenset({"claude", "codex"})


class JobRunner:
    def __init__(
        self,
        db: Database,
        adapters: AdapterRegistry,
        emit: EmitFn,
        timeout_seconds: float = 15.0,
        max_hops: int = 3,
        max_workers: int = 8,
        extra_path: str | None = None,
    ):
        self.db = db
        self.adapters = adapters
        self.emit = emit
        self.timeout_seconds = timeout_seconds
        self.max_hops = max(1, int(max_hops))
        self.extra_path = extra_path
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="room-job")
        self._cv = threading.Condition()
        self._busy: set[str] = set()
        # One stop switch per running job, so a person can stop it from the room.
        self._cancels: dict[str, threading.Event] = {}
        self._stopped_by: dict[str, str] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="room-job-dispatch", daemon=True)
        self._thread.start()
        self.wake()

    def stop(self) -> None:
        self._stop.set()
        self.wake()
        if self._thread:
            self._thread.join(timeout=5)
        self._pool.shutdown(wait=False)

    def wake(self) -> None:
        with self._cv:
            self._cv.notify_all()

    def enqueue(
        self,
        trigger: Message,
        actor: str,
        hop: int = 0,
        root_message_id: str | None = None,
    ) -> dict[str, Any]:
        root_id = root_message_id or trigger.id
        names = parse_mentions(trigger.body)
        if trigger.author_kind == "agent":
            names = [name for name in names if name != trigger.author.lower()]
        replies: list[Message] = []
        unknown: list[str] = []
        jobs: list[Job] = []

        if ALL_MENTION in names:
            names = [name for name in names if name != ALL_MENTION]
            # Only people can call a roll call, so agents can't fan out to everyone.
            if trigger.author_kind != "agent":
                replies.extend(self._roll_call(trigger, actor))

        if hop >= self.max_hops and names:
            note = self.db.insert_message(
                room_id=trigger.room_id,
                author="system",
                author_kind="system",
                body=f"Handoff stopped: hop limit of {self.max_hops} was reached.",
                reply_to=trigger.id,
            )
            self.db.insert_audit(
                event_type="handoff_limit",
                actor=actor,
                room_id=trigger.room_id,
                details={"max_hops": self.max_hops, "message_id": trigger.id, "blocked": names},
            )
            self.emit("message", {"message": note.to_dict()})
            replies.append(note)
            return {"replies": replies, "jobs": jobs, "unknown": unknown, "approvals": []}

        if trigger.author_kind == "agent":
            gated = [name for name in names if name in GATED_AGENTS]
            names = [name for name in names if name not in GATED_AGENTS]
            for name in gated:
                replies.append(self._suggest(trigger, name, actor))

        for name in names:
            agent = self.db.get_agent_by_name(trigger.room_id, name)
            if agent is None:
                unknown.append(name)
                note = self.db.insert_message(
                    room_id=trigger.room_id,
                    author="system",
                    author_kind="system",
                    body=f"No agent named @{name} is in this room.",
                    reply_to=trigger.id,
                )
                self.db.insert_audit(
                    event_type="unknown_mention",
                    actor=actor,
                    room_id=trigger.room_id,
                    details={"mention": name, "message_id": trigger.id},
                )
                self.emit("message", {"message": note.to_dict()})
                replies.append(note)
                continue

            status = probe_agent(agent, extra_path=self.extra_path)
            self.db.upsert_agent_status(status)
            if status.status != "ready":
                note = self.db.insert_message(
                    room_id=trigger.room_id,
                    author="system",
                    author_kind="system",
                    body=skip_notice(agent.name, status.reason),
                    reply_to=trigger.id,
                )
                self.db.insert_audit(
                    event_type="agent_skipped",
                    actor=actor,
                    room_id=trigger.room_id,
                    details={"mention": name, "reason": status.reason, "message_id": trigger.id},
                )
                self.emit("message", {"message": note.to_dict()})
                replies.append(note)
                continue

            self.db.insert_audit(
                event_type="handoff",
                actor=actor,
                room_id=trigger.room_id,
                details={
                    "from": actor,
                    "to": agent.name,
                    "agent_id": agent.id,
                    "message_id": trigger.id,
                },
            )
            job = self.db.insert_job(
                room_id=trigger.room_id,
                root_message_id=root_id,
                trigger_message_id=trigger.id,
                agent_name=agent.name,
                agent_id=agent.id,
                hop=hop,
                actor=actor,
            )
            jobs.append(job)
            self.emit("job", {"job": job.to_dict()})

        if jobs:
            self.wake()
        return {"replies": replies, "jobs": jobs, "unknown": unknown, "approvals": []}

    def _suggest(self, trigger: Message, name: str, actor: str) -> Message:
        """Post "x suggested @name. Tap Run to start it." instead of starting a gated agent.

        Why: injected text in one agent's reply must not chain into an agent that
        can run commands. A person decides.
        """
        note = self.db.insert_message(
            room_id=trigger.room_id,
            author="system",
            author_kind="system",
            body=f"{trigger.author} suggested @{name}. Tap Run to start it.",
            reply_to=trigger.id,
        )
        suggestion = self.db.insert_suggestion(
            room_id=trigger.room_id,
            source_message_id=trigger.id,
            note_message_id=note.id,
            suggested_by=trigger.author,
            agent_name=name,
        )
        self.db.insert_audit(
            event_type="handoff_suggested",
            actor=actor,
            room_id=trigger.room_id,
            details={"from": trigger.author, "to": name, "message_id": trigger.id, "suggestion_id": suggestion["id"]},
        )
        self.emit("message", {"message": {**note.to_dict(), "suggestion": suggestion}})
        return note

    def _roll_call(self, trigger: Message, actor: str) -> list[Message]:
        """Post one short line per enabled agent: name, role, online or offline.

        Why not ask each agent: a real agent run takes seconds to minutes and its
        free text could mention paths or tasks. This answer is instant and safe.
        """
        lines: list[Message] = []
        for agent in self.db.list_agents(trigger.room_id):
            if agent.config.get("enabled") is False:
                continue
            status = probe_agent(agent, extra_path=self.extra_path)
            self.db.upsert_agent_status(status)
            reply = self.db.insert_message(
                room_id=trigger.room_id,
                author=agent.name,
                author_kind="agent",
                body=roll_call_line(agent.name, online=status.status == "ready"),
                reply_to=trigger.id,
            )
            self.emit("message", {"message": reply.to_dict()})
            lines.append(reply)
        self.db.insert_audit(
            event_type="roll_call",
            actor=actor,
            room_id=trigger.room_id,
            details={"message_id": trigger.id, "agents": [m.author for m in lines]},
        )
        return lines

    def cancel(self, job_id: str, actor: str) -> Job | None:
        """Stop a queued or running job. Returns the job, or None if it is not active."""
        job = self.db.get_job(job_id)
        if job is None or job.status not in ("queued", "running", "accepted"):
            return None
        self.db.insert_audit(
            event_type="job_cancel_requested",
            actor=actor,
            room_id=job.room_id,
            details={"job_id": job.id, "agent": job.agent_name, "status": job.status},
        )
        cancelled = self.db.cancel_queued_job(job_id)
        if cancelled is not None:
            self._announce_stopped(cancelled, actor)
            return cancelled
        # Already running: flip its stop switch. _execute posts the note when the agent exits.
        with self._cv:
            switch = self._cancels.get(job_id)
            self._stopped_by[job_id] = actor
        if switch is not None:
            switch.set()
        return self.db.get_job(job_id)

    def _announce_stopped(self, job: Job, actor: str) -> None:
        note = self.db.insert_message(
            room_id=job.room_id,
            author="system",
            author_kind="system",
            body=f"Stopped @{job.agent_name} (asked by {actor}).",
            reply_to=job.trigger_message_id,
        )
        self.db.insert_audit(
            event_type="job_cancelled",
            actor=actor,
            room_id=job.room_id,
            details={"job_id": job.id, "agent": job.agent_name},
        )
        self.emit("job", {"job": job.to_dict()})
        self.emit("message", {"message": note.to_dict()})

    def _partial_sender(self, job: Job):
        """Pass an agent's text-so-far to the room as a 'partial' event."""

        def send(text: str) -> None:
            self.emit(
                "partial",
                {
                    "partial": {
                        "job_id": job.id,
                        "room_id": job.room_id,
                        "agent_name": job.agent_name,
                        "reply_to": job.trigger_message_id,
                        "text": text,
                    }
                },
            )

        return send

    def wait_for_root(self, root_message_id: str, timeout: float) -> None:
        deadline = time.time() + max(0.0, timeout)
        with self._cv:
            while self.db.root_jobs_pending(root_message_id):
                remaining = deadline - time.time()
                if remaining <= 0:
                    return
                self._cv.wait(timeout=min(0.5, remaining))

    def _loop(self) -> None:
        while not self._stop.is_set():
            started = self._start_ready_jobs()
            if not started:
                with self._cv:
                    if self._stop.is_set():
                        return
                    self._cv.wait(timeout=0.5)

    def _start_ready_jobs(self) -> int:
        started = 0
        for job in self.db.list_queued_jobs():
            with self._cv:
                claimed = self.db.claim_job(job.id, self._busy)
                if claimed is None:
                    continue
                self._busy.add(claimed.agent_name)
            self.emit("job", {"job": claimed.to_dict()})
            self._pool.submit(self._run_job, claimed.id)
            started += 1
        return started

    def _run_job(self, job_id: str) -> None:
        job = self.db.get_job(job_id)
        try:
            if job is not None:
                self._execute(job)
        finally:
            with self._cv:
                if job is not None:
                    self._busy.discard(job.agent_name)
                self._cv.notify_all()
            self.wake()

    def _execute(self, job: Job) -> None:
        trigger = self.db.get_message(job.trigger_message_id)
        if trigger is None:
            finished = self.db.finish_job(job.id, "failed", "trigger message is missing")
            if finished:
                self.emit("job", {"job": finished.to_dict()})
            return

        agent = None
        if job.agent_id:
            agent = self.db.get_agent_by_id(job.agent_id)
        if agent is None:
            agent = self.db.get_agent_by_name(job.room_id, job.agent_name)
        if agent is None:
            finished = self.db.finish_job(job.id, "failed", f"agent {job.agent_name} is missing")
            if finished:
                self.emit("job", {"job": finished.to_dict()})
            return

        adapter = self.adapters.get(agent.kind)
        if adapter is None:
            note = self.db.insert_message(
                room_id=job.room_id,
                author="system",
                author_kind="system",
                body=f"@{agent.name} has kind {agent.kind}, which has no adapter.",
                reply_to=trigger.id,
            )
            self.emit("message", {"message": note.to_dict()})
            finished = self.db.finish_job(job.id, "failed", f"no adapter for kind {agent.kind}")
            if finished:
                self.emit("job", {"job": finished.to_dict()})
            return

        recent = self.db.list_messages(job.room_id)
        send_timeout = 10.0
        wait_timeout = self.timeout_seconds
        try:
            if agent.config.get("send_timeout_seconds") is not None:
                send_timeout = float(agent.config.get("send_timeout_seconds"))
            if agent.config.get("wait_timeout_seconds") is not None:
                wait_timeout = float(agent.config.get("wait_timeout_seconds"))
            elif agent.config.get("timeout_seconds") is not None:
                wait_timeout = float(agent.config.get("timeout_seconds"))
        except (TypeError, ValueError):
            pass
        if send_timeout <= 0:
            send_timeout = 10.0
        if wait_timeout <= 0:
            wait_timeout = self.timeout_seconds

        context = ThreadContext(
            room_id=job.room_id,
            agent_id=agent.id,
            agent_name=agent.name,
            agent_kind=agent.kind,
            agent_config=agent.config,
            message=trigger,
            recent=recent,
            timeout_seconds=wait_timeout,
        )

        stop_switch = threading.Event()
        with self._cv:
            self._cancels[job.id] = stop_switch
            # A stop request can arrive after the job is marked running but before the
            # switch exists. Honor it now so the agent is never left running.
            if job.id in self._stopped_by:
                stop_switch.set()
        context.cancel_event = stop_switch
        context.on_partial = self._partial_sender(job)
        context.job_id = job.id

        accepted_timer = threading.Timer(send_timeout, self._mark_accepted, args=(job.id,))
        accepted_timer.daemon = True
        accepted_timer.start()
        try:
            result = adapter.handle(context)
        except Exception as exc:
            result = AdapterResult(reply=f"@{agent.name} failed: {type(exc).__name__}.")
            self.db.insert_audit(
                event_type="adapter_error",
                actor=agent.name,
                room_id=job.room_id,
                details={"agent_id": agent.id, "error": type(exc).__name__},
            )
        finally:
            accepted_timer.cancel()
            with self._cv:
                self._cancels.pop(job.id, None)
                stopped_by = self._stopped_by.pop(job.id, None)

        if stop_switch.is_set():
            # Someone stopped this job. Drop whatever the agent produced.
            finished = self.db.finish_job(job.id, "cancelled")
            if finished:
                self._announce_stopped(finished, stopped_by or "operator")
            return

        approvals: list[object] = []
        if result.reply:
            reply = self.db.insert_message(
                room_id=job.room_id,
                author=agent.name,
                author_kind="agent",
                body=result.reply,
                reply_to=trigger.id,
            )
            self.db.insert_audit(
                event_type="agent_reply",
                actor=agent.name,
                room_id=job.room_id,
                details={"agent_id": agent.id, "message_id": reply.id, "hop": job.hop},
            )
            self.emit("message", {"message": reply.to_dict()})
            self.enqueue(reply, actor=agent.name, hop=job.hop + 1, root_message_id=job.root_message_id)

        for action in result.outbound or []:
            item = self._hold(trigger, agent, action, job.actor)
            approvals.append(item)
            if isinstance(item, Approval):
                self.emit("approval", {"approval": item.to_dict()})

        finished = self.db.finish_job(job.id, "done")
        if finished:
            self.emit("job", {"job": finished.to_dict()})

    def _mark_accepted(self, job_id: str) -> None:
        updated = self.db.mark_job_accepted(job_id)
        if updated is not None and updated.accepted_at:
            self.emit("job", {"job": updated.to_dict()})

    def _hold(self, source: Message, agent, action: OutboundAction, actor: str):
        item = self.db.insert_approval(
            room_id=source.room_id,
            action_type=action.action_type,
            summary=action.summary,
            payload=action.payload,
            agent_id=agent.id,
            agent_name=agent.name,
        )
        self.db.insert_audit(
            event_type="outbound_held",
            actor=actor,
            room_id=source.room_id,
            details={
                "approval_id": item.id,
                "agent": agent.name,
                "action_type": action.action_type,
                "summary": action.summary,
            },
        )
        return item
