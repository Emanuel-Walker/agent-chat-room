"""FastAPI room server."""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent_room.adapters.base import AdapterRegistry
from agent_room.adapters.cli import CLIAdapter, default_python
from agent_room.adapters.headless import HeadlessCLIAdapter
from agent_room.adapters.echo import EchoAdapter
from agent_room.adapters.grok_bot import GrokBotAdapter
from agent_room.agentspec import load_agent_specs
from agent_room.authguard import AuthGuard
from agent_room.bootcheck import notice_body, run_boot_check
from agent_room.config import LOOPBACK_HOSTS, PROJECT_ROOT, Settings, load_settings
from agent_room.credit import log_provenance_once, show_credit_once
from agent_room.db import Database
from agent_room.events import EventHub, TooManyStreams
from agent_room.jobs import JobRunner
from agent_room.logsafe import install_log_filters
from agent_room.models import Approval
from agent_room.roles import ALL_MENTION, ROLES, role_for
from agent_room.routing import untagged_hint, Router

load_dotenv(PROJECT_ROOT / ".env")

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Only the login shell and its static files load without a token.
# Scripts and styles must come from our own files: no inline script, no other hosts.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' data:",
        "connect-src 'self'",
        "manifest-src 'self'",
        "worker-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
STATIC_CACHE = "public, max-age=31536000, immutable"
# The room needs no camera, microphone, location, payment or USB access.
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


def _served_over_https(request: Request) -> bool:
    """True behind an HTTPS reverse proxy (X-Forwarded-Proto https, or a *.ts.net host) or direct https."""
    if request.url.scheme == "https":
        return True
    if request.headers.get("x-forwarded-proto", "").lower() == "https":
        return True
    host = request.headers.get("host", "").split(":")[0].lower()
    return host.endswith(".ts.net")


def event_room(event: dict[str, Any]) -> str | None:
    """Which room an event belongs to, or None for room-less events like ping."""
    for key in ("message", "job", "approval", "partial", "suggestion"):
        item = event.get(key)
        if isinstance(item, dict) and item.get("room_id"):
            return str(item["room_id"])
    return None


def _asset_version() -> str:
    """Short hash of the static files, so a new deploy busts the year-long cache."""
    digest = hashlib.sha256()
    for name in ("app.css", "app.js"):
        path = STATIC_DIR / name
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


class MessageIn(BaseModel):
    author: str = Field(default="operator", min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=8000)


class DecisionIn(BaseModel):
    decided_by: str = Field(default="operator", min_length=1, max_length=80)


class ApproveIn(DecisionIn):
    # Typed in the UI for each approval. Compared as a SHA-256 digest, never stored.
    pin: str | None = Field(default=None, max_length=128)


class InboundIn(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    outbound_type: str | None = Field(default=None, max_length=80)
    outbound_summary: str | None = Field(default=None, max_length=200)


def _tokens_match(provided: str, expected: str) -> bool:
    """Constant time, and the length is hidden too: both sides are hashed first."""
    if not provided or not expected:
        return False
    return secrets.compare_digest(
        hashlib.sha256(provided.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def _pin_matches(provided: str | None, expected_hash: str) -> bool:
    if not provided or not expected_hash:
        return False
    digest = hashlib.sha256(provided.strip().encode("utf-8")).hexdigest()
    return secrets.compare_digest(digest, expected_hash)


def _token_from_request(authorization: str | None, x_room_token: str | None) -> str:
    # Headers only. A token in the URL ends up in server logs and browser history.
    if x_room_token:
        return x_room_token.strip()
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value:
            return value.strip()
        if not value:
            return authorization.strip()
    return ""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    show_credit_once()
    # Before anything can log: scrub the token and secret query params from every line.
    install_log_filters(settings.room_token)
    db = Database(settings.db_path)
    db.init_schema()
    cli_command = list(settings.cli_stub_command)
    if cli_command:
        cli_command[0] = default_python()
    db.seed_defaults(cli_command)
    db.seed_headless_agents(load_agent_specs(settings))

    registry = AdapterRegistry()
    registry.register(EchoAdapter())
    registry.register(CLIAdapter())
    registry.register(GrokBotAdapter())
    registry.register(
        HeadlessCLIAdapter(
            scratch_root=settings.scratch_root,
            default_path=settings.agent_path,
        )
    )
    router = Router(
        db,
        registry,
        timeout_seconds=settings.cli_timeout_seconds,
        max_hops=settings.max_handoff_hops,
    )
    hub = EventHub()

    def emit(event_type: str, payload: dict[str, Any]) -> None:
        hub.publish({"type": event_type, **payload})

    runner = JobRunner(
        db,
        registry,
        emit,
        timeout_seconds=settings.headless_timeout_seconds,
        max_hops=settings.max_handoff_hops,
        extra_path=settings.agent_path,
    )
    router.runner = runner

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        log_provenance_once()
        hub.set_loop(asyncio.get_running_loop())
        runner.start()
        statuses = run_boot_check(db, extra_path=settings.agent_path)
        # Startup notices go to #alerts so restarts don't bury the main conversation.
        notice = db.insert_message(
            room_id="alerts",
            author="system",
            author_kind="system",
            body=notice_body(statuses),
        )
        db.insert_audit(
            event_type="boot_check",
            actor="system",
            room_id="main",
            details={"agents": [item.to_dict() for item in statuses]},
        )
        emit("message", {"message": notice.to_dict()})
        try:
            yield
        finally:
            runner.stop()
            hub.set_loop(None)
            db.close()

    # No /docs, /redoc or /openapi.json: only the login page loads without a token.
    app = FastAPI(
        title="Agent Chat Room",
        version="0.1.2",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/") and response.status_code == 200:
            # File names carry a ?v=<hash>, so these can be cached for a year.
            response.headers["Cache-Control"] = STATIC_CACHE
        elif path in ("/", "/sw.js", "/manifest.webmanifest"):
            # Always check for a newer shell, but never hold room data (it has none).
            response.headers["Cache-Control"] = "no-cache"
        else:
            # Room data must never sit in a browser or proxy cache.
            response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = PERMISSIONS_POLICY
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if _served_over_https(request):
            # Only on https: an HSTS header on plain http would be ignored or, worse,
            # pin a local http address that has no certificate.
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    # Compress JSON and static files. Starlette skips text/event-stream, so the live stream stays live.
    app.add_middleware(GZipMiddleware, minimum_size=800)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.state.settings = settings
    app.state.db = db
    app.state.hub = hub
    app.state.router = router
    app.state.runner = runner

    def alert_failed_auth(count: int) -> None:
        # Count only. Never the token or PIN that was tried.
        note = db.insert_message(
            room_id="alerts",
            author="system",
            author_kind="system",
            body=f"{count} failed sign-in or PIN attempts in the last 60 seconds. The room is slowing them down.",
        )
        db.insert_audit(event_type="auth_failures", actor="system", room_id="alerts", details={"count": count})
        emit("message", {"message": note.to_dict()})

    guard = AuthGuard(on_alert=alert_failed_auth)
    app.state.auth_guard = guard

    def require_token(
        authorization: str | None = Header(default=None),
        x_room_token: str | None = Header(default=None, alias="X-Room-Token"),
    ) -> str:
        provided = _token_from_request(authorization, x_room_token)
        expected = settings.room_token
        if not _tokens_match(provided, expected):
            guard.failed("room token")
            raise HTTPException(status_code=401, detail="Invalid or missing room token")
        return provided

    def is_reserved_author(author: str) -> bool:
        name = author.strip().lower()
        if name in {"system", ALL_MENTION} or name in ROLES:
            return True
        return any(agent.name.lower() == name for agent in db.list_agents("main"))

    def require_room(room_id: str) -> dict[str, Any]:
        room = db.get_room(room_id)
        if room is None:
            raise HTTPException(status_code=404, detail="Room not found")
        return room

    @app.get("/api/health")
    def health(_token: str = Depends(require_token)) -> dict[str, Any]:
        return {
            "ok": True,
            "room": "main",
            "bind_host": settings.host,
            "loopback_only": settings.host in LOOPBACK_HOSTS,
            "approver_pin_required": settings.require_approver_pin,
            "agents": [item.to_dict() for item in db.list_agent_statuses("main")],
        }

    @app.get("/api/rooms")
    def list_rooms(_token: str = Depends(require_token)) -> dict[str, Any]:
        return {"rooms": db.list_rooms()}

    @app.get("/api/rooms/{room_id}")
    def get_room(room_id: str, _token: str = Depends(require_token)) -> dict[str, Any]:
        return require_room(room_id)

    @app.get("/api/rooms/{room_id}/messages")
    def list_messages(
        room_id: str,
        limit: int = Query(default=100, ge=1, le=500),
        before: str | None = Query(default=None, max_length=80),
        _token: str = Depends(require_token),
    ) -> dict[str, Any]:
        # Newest page first, so the room opens fast. `before` loads older pages.
        require_room(room_id)
        messages, has_more = db.list_messages_page(room_id, limit=limit, before_id=before)
        # Handoff suggestions ride on their system note, so the UI can draw a Run button.
        suggestions = db.suggestions_for_notes([m.id for m in messages if m.author_kind == "system"])
        rows = []
        for m in messages:
            row = m.to_dict()
            if m.id in suggestions:
                row["suggestion"] = suggestions[m.id]
            rows.append(row)
        return {"messages": rows, "has_more": has_more}

    @app.post("/api/suggestions/{suggestion_id}/run")
    def run_suggestion(suggestion_id: str, _token: str = Depends(require_token)) -> dict[str, Any]:
        """The operator taps Run on "x suggested @codex". This posts an operator message that starts it."""
        item = db.get_suggestion(suggestion_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Suggestion not found")
        claimed = db.claim_suggestion(suggestion_id)
        if claimed is None:
            raise HTTPException(status_code=409, detail="This suggestion was already run")
        message = db.insert_message(
            room_id=claimed["room_id"],
            author="operator",
            author_kind="human",
            body=f"@{claimed['agent_name']} run the handoff that {claimed['suggested_by']} suggested above.",
            reply_to=claimed["source_message_id"],
        )
        db.insert_audit(
            event_type="handoff_run",
            actor="operator",
            room_id=claimed["room_id"],
            details={"suggestion_id": claimed["id"], "to": claimed["agent_name"], "message_id": message.id},
        )
        emit("suggestion", {"suggestion": claimed})
        emit("message", {"message": message.to_dict()})
        dispatched = router.dispatch(message, actor="operator", wait=False)
        return {
            "suggestion": claimed,
            "message": message.to_dict(),
            "jobs": [job.to_dict() if hasattr(job, "to_dict") else job for job in dispatched.jobs],
        }

    @app.post("/api/rooms/{room_id}/messages")
    def post_message(
        room_id: str,
        body: MessageIn,
        _token: str = Depends(require_token),
        wait: bool = Query(default=False),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    ) -> dict[str, Any]:
        require_room(room_id)
        author = body.author.strip() or "operator"
        if is_reserved_author(author):
            # Otherwise a person could post as "claude" and the next prompt would show it as claude.
            raise HTTPException(status_code=400, detail="That author name is reserved for an agent or the system")
        request_hash = hashlib.sha256(
            f"{room_id}\n{author}\n{body.body}".encode("utf-8")
        ).hexdigest()
        key = (idempotency_key or "").strip()
        if key:
            existing = db.get_idempotency(key)
            if existing is not None:
                if existing["request_hash"] != request_hash:
                    raise HTTPException(
                        status_code=409,
                        detail="Idempotency-Key was reused with a different request body",
                    )
                return json.loads(existing["response_json"])
        message = db.insert_message(
            room_id=room_id,
            author=author,
            author_kind="human",
            body=body.body,
        )
        db.insert_audit(
            event_type="message_posted",
            actor=author,
            room_id=room_id,
            details={"message_id": message.id, "wait": wait},
        )
        emit("message", {"message": message.to_dict()})
        dispatched = router.dispatch(message, actor=author, wait=wait)
        # Sync notices (unknown or skipped agents) are already emitted in the runner.
        if wait:
            for item in dispatched.approvals:
                if isinstance(item, Approval):
                    emit("approval", {"approval": item.to_dict()})
        payload = {
            "message": message.to_dict(),
            "replies": [m.to_dict() for m in dispatched.replies],
            "approvals": [
                item.to_dict() if isinstance(item, Approval) else item
                for item in dispatched.approvals
            ],
            "unknown": dispatched.unknown,
            "jobs": [job.to_dict() if hasattr(job, "to_dict") else job for job in dispatched.jobs],
            "hint": untagged_hint(body.body),
        }
        if key:
            db.save_idempotency(key, room_id, request_hash, payload, message.id)
        return payload

    @app.get("/api/rooms/{room_id}/agents")
    def list_agents(room_id: str, _token: str = Depends(require_token)) -> dict[str, Any]:
        require_room(room_id)
        statuses = {item.name: item.to_dict() for item in db.list_agent_statuses(room_id)}
        agents = []
        for agent in db.list_agents(room_id):
            row = agent.public_dict()
            row["role"] = role_for(agent.name)
            row["enabled"] = agent.config.get("enabled") is not False
            row["display_only"] = agent.kind == "display"
            status = statuses.get(agent.name)
            if status:
                row["status"] = status["status"]
                row["status_reason"] = status["reason"]
            agents.append(row)
        return {"agents": agents}

    @app.get("/api/rooms/{room_id}/jobs")
    def list_jobs(
        room_id: str,
        root: str | None = Query(default=None, max_length=80),
        _token: str = Depends(require_token),
    ) -> dict[str, Any]:
        require_room(room_id)
        return {"jobs": [job.to_dict() for job in db.list_jobs(room_id, root_message_id=root)]}

    @app.get("/api/rooms/{room_id}/approvals")
    def list_approvals(
        room_id: str,
        status: str | None = Query(default=None, max_length=20),
        _token: str = Depends(require_token),
    ) -> dict[str, Any]:
        require_room(room_id)
        return {"approvals": [a.to_dict() for a in db.list_approvals(room_id, status=status)]}

    def _decide(approval_id: str, status: str, decided_by: str) -> dict[str, Any]:
        item = db.get_approval(approval_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Approval not found")
        if item.status != "pending":
            raise HTTPException(status_code=409, detail=f"Already {item.status}")
        updated = db.set_approval_status(approval_id, status, decided_by)
        if updated is None:
            raise HTTPException(status_code=404, detail="Approval not found")
        event_type = "outbound_approved" if status == "approved" else "outbound_rejected"
        db.insert_audit(
            event_type=event_type,
            actor=decided_by,
            room_id=updated.room_id,
            details={
                "approval_id": updated.id,
                "action_type": updated.action_type,
                "summary": updated.summary,
                "executed": False,
            },
        )
        note_body = (
            f"Outbound action {updated.action_type} was {status}: {updated.summary}."
            if status == "rejected"
            else (
                f"Outbound action {updated.action_type} was approved: {updated.summary}. "
                "It was recorded only. Nothing was sent."
            )
        )
        note = db.insert_message(
            room_id=updated.room_id,
            author="system",
            author_kind="system",
            body=note_body,
        )
        emit("approval", {"approval": updated.to_dict()})
        emit("message", {"message": note.to_dict()})
        return {"approval": updated.to_dict(), "message": note.to_dict(), "executed": False}

    @app.post("/api/approvals/{approval_id}/approve")
    def approve(
        approval_id: str, body: ApproveIn | None = None, _token: str = Depends(require_token)
    ) -> dict[str, Any]:
        # With REQUIRE_APPROVER_PIN on, the room token alone cannot approve: the PIN is also needed.
        # The PIN is checked before the approval is looked up, so ids cannot be probed.
        # With it off (the default), the room token is enough, as before the PIN existed.
        if settings.require_approver_pin:
            _check_approver_pin(approval_id, body)
        # Who decided is set here, never taken from the request.
        return _decide(approval_id, "approved", "operator")

    def _check_approver_pin(approval_id: str, body: ApproveIn | None) -> None:
        if not settings.approver_pin_hash:
            raise HTTPException(status_code=403, detail="Approvals are locked: APPROVER_PIN is not set")
        if not _pin_matches(body.pin if body else None, settings.approver_pin_hash):
            guard.failed("approver PIN")
            db.insert_audit(
                event_type="approval_pin_refused",
                actor="operator",
                room_id=None,
                details={"approval_id": approval_id[:80]},
            )
            raise HTTPException(status_code=403, detail="Approver PIN is missing or wrong")

    @app.post("/api/approvals/{approval_id}/reject")
    def reject(
        approval_id: str, body: DecisionIn | None = None, _token: str = Depends(require_token)
    ) -> dict[str, Any]:
        return _decide(approval_id, "rejected", "operator")

    @app.get("/api/approvals")
    def list_all_approvals(
        status: str | None = Query(default=None, max_length=20),
        _token: str = Depends(require_token),
    ) -> dict[str, Any]:
        return {"approvals": [a.to_dict() for a in db.list_all_approvals(status=status)]}

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(
        job_id: str, body: DecisionIn | None = None, _token: str = Depends(require_token)
    ) -> dict[str, Any]:
        job = runner.cancel(job_id, actor="operator")
        if job is None:
            raise HTTPException(status_code=404, detail="No queued or running job with that id")
        return {"job": job.to_dict()}

    @app.get("/api/rooms/{room_id}/audit")
    def list_audit(
        room_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        _token: str = Depends(require_token),
    ) -> dict[str, Any]:
        require_room(room_id)
        return {"events": [e.to_dict() for e in db.list_audit(room_id, limit=limit)]}

    @app.post("/api/inbound/agents/{agent_id}")
    def inbound(
        agent_id: str,
        body: InboundIn,
        authorization: str | None = Header(default=None),
        x_room_token: str | None = Header(default=None, alias="X-Room-Token"),
    ) -> dict[str, Any]:
        # With INBOUND_REQUIRE_AGENT_KEY on, only the agent's own inbound_key works.
        # With it off (the default), the room token or the agent's inbound_key works.
        # An unknown agent gets the same 401 as a wrong key, so agent ids cannot be probed.
        provided = _token_from_request(authorization, x_room_token)
        agent = db.get_agent_by_id(agent_id[:80])
        inbound_key = (agent.config.get("inbound_key") or "").strip() if agent else ""
        accepted = _tokens_match(provided, inbound_key)
        if not settings.inbound_require_agent_key:
            accepted = accepted or _tokens_match(provided, settings.room_token)
        if agent is None or not accepted:
            guard.failed("inbound key")
            raise HTTPException(status_code=401, detail="Invalid or missing inbound key")
        message = db.insert_message(
            room_id=agent.room_id,
            author=agent.name,
            author_kind="agent",
            body=body.body,
        )
        db.insert_audit(
            event_type="inbound_callback",
            actor=agent.name,
            room_id=agent.room_id,
            details={"agent_id": agent.id, "message_id": message.id},
        )
        emit("message", {"message": message.to_dict()})
        approvals = []
        if body.outbound_summary:
            item = db.insert_approval(
                room_id=agent.room_id,
                action_type=body.outbound_type or "notify",
                summary=body.outbound_summary,
                payload={"source": "inbound"},
                agent_id=agent.id,
                agent_name=agent.name,
            )
            db.insert_audit(
                event_type="outbound_held",
                actor=agent.name,
                room_id=agent.room_id,
                details={
                    "approval_id": item.id,
                    "agent": agent.name,
                    "action_type": item.action_type,
                    "summary": item.summary,
                },
            )
            emit("approval", {"approval": item.to_dict()})
            approvals.append(item.to_dict())
        return {"message": message.to_dict(), "approvals": approvals}

    def _event_stream(request: Request, only_room: str | None) -> StreamingResponse:
        try:
            queue = hub.subscribe()
        except TooManyStreams:
            raise HTTPException(status_code=429, detail="Too many live streams are open. Close a tab and retry.")

        async def generate():
            try:
                yield "event: hello\ndata: {\"ok\": true}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=20)
                    except asyncio.TimeoutError:
                        yield "event: ping\ndata: {}\n\n"
                        continue
                    if only_room is not None and event_room(event) not in (None, only_room):
                        continue
                    data = json.dumps(event, default=str)
                    yield f"event: {event.get('type', 'message')}\ndata: {data}\n\n"
            finally:
                hub.unsubscribe(queue)

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/rooms/{room_id}/events")
    async def stream_room_events(
        room_id: str, request: Request, _token: str = Depends(require_token)
    ) -> StreamingResponse:
        require_room(room_id)
        return _event_stream(request, only_room=room_id)

    @app.get("/api/events")
    async def stream_all_events(
        request: Request, _token: str = Depends(require_token)
    ) -> StreamingResponse:
        # One stream for every channel, so the UI can show unread counts on other tabs.
        return _event_stream(request, only_room=None)

    shell = (STATIC_DIR / "index.html").read_text("utf-8").replace("{{V}}", _asset_version())

    @app.get("/")
    def index() -> HTMLResponse:
        # The shell is static: no room data until the browser sends a valid token.
        return HTMLResponse(shell)

    @app.get("/sw.js")
    def service_worker() -> FileResponse:
        # Served from the root so the worker can control the whole app.
        return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript")

    @app.get("/manifest.webmanifest")
    def manifest() -> FileResponse:
        return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    return app
