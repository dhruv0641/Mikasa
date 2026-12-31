"""FastAPI local control plane for MIKASA M1."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from brain.auth import AuthError, AuthPort, Principal
from brain.scheduler import (
    AlreadyDispatchedError,
    ApprovalConflictError,
    DeviceAuthError,
    IdempotencyConflictError,
    InvalidStateError,
    NotFoundError,
    PolicyDeniedError,
    PolicyVersionMismatchError,
    StoppedError,
    admit_task,
    cancel_task,
    configure_connection,
    decide_approval,
    get_health,
    get_task,
    trigger_stop,
)

DEFAULT_MAX_BODY_BYTES = 16_384
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_OP_LITERAL = Literal[
    "alarm.set",
    "reminder.set",
    "chat.reply",
    "message.draft",
    "message.send",
    "mail.send",
    "screen.explain",
    "research.lookup",
    "app.open",
    "file.read",
    "file.write",
    "file.upload",
]
_CONTEXT_KEYS = (
    "scope_valid",
    "destination_authorized",
    "target_current",
    "standing_rule_valid",
)


class _StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class CreateTaskRequest(_StrictRequest):
    target: str
    op: _OP_LITERAL
    args_ref: str
    deadline_ms: int = Field(ge=1)


class DecideApprovalRequest(_StrictRequest):
    decision: Literal["approve", "deny"]
    digest: str
    assertion_ref: str


def _is_canonical_uuid(value: object) -> bool:
    if type(value) is not str or not _UUID_RE.fullmatch(value):
        return False
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def _parse_strict_json(raw: bytes, model: type[BaseModel]) -> BaseModel:
    try:
        parsed = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicate_keys)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("invalid JSON body") from exc
    if type(parsed) is not dict:
        raise ValueError("JSON body must be an object")
    try:
        return model.model_validate(parsed, strict=True)
    except ValidationError as exc:
        raise ValueError("invalid request payload") from exc


def _error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    policy_version: int | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "v": 1,
            "code": code,
            "message": message,
            "policy_version": policy_version,
        },
    )


def _parse_nonneg_ascii_int(value: str) -> int | None:
    if len(value) > 20 or not (value.isascii() and value.isdigit()):
        return None
    return int(value)


class _BodyLimitMiddleware:
    """Enforce max request body size for both Content-Length and chunked requests."""

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "").upper()
        if method in ("GET", "HEAD", "DELETE", "OPTIONS"):
            await self.app(scope, receive, send)
            return

        seen_cl = False
        for key, value in scope.get("headers", ()):
            if key.lower() == b"content-length":
                if seen_cl:
                    resp = _error_response(400, "invalid_request", "duplicate Content-Length")
                    await resp(scope, receive, send)
                    return
                seen_cl = True
                try:
                    raw_cl = value.decode("ascii")
                except UnicodeDecodeError:
                    resp = _error_response(400, "invalid_request", "invalid Content-Length")
                    await resp(scope, receive, send)
                    return
                if not (raw_cl.isascii() and raw_cl.isdigit()):
                    resp = _error_response(400, "invalid_request", "invalid Content-Length")
                    await resp(scope, receive, send)
                    return
                if len(raw_cl) > 20 or int(raw_cl) > self.max_body_bytes:
                    resp = _error_response(413, "payload_too_large", "request body too large")
                    await resp(scope, receive, send)
                    return

        chunks: list[bytes] = []
        total = 0
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body = message.get("body", b"")
            total += len(body)
            if total > self.max_body_bytes:
                resp = _error_response(413, "payload_too_large", "request body too large")
                await resp(scope, receive, send)
                return
            chunks.append(body)
            more_body = bool(message.get("more_body", False))

        full_body = b"".join(chunks)
        sent = False

        async def replay_receive() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": full_body, "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)


def _headers_without_duplicates(request: Request) -> dict[str, str]:
    headers: dict[str, str] = {}
    for key, value in request.headers.items():
        low = key.lower()
        if low in headers:
            raise AuthError()
        headers[low] = value
    return headers


def _extract_context_flags(
    provider: Callable[[Principal, str, str], Any] | None,
    principal: Principal,
    op: str,
    target: str,
) -> dict[str, bool]:
    flags = {key: False for key in _CONTEXT_KEYS}
    if provider is None:
        return flags
    raw = provider(principal, op, target)
    if raw is None:
        return flags
    for key in _CONTEXT_KEYS:
        value = raw.get(key) if isinstance(raw, Mapping) else getattr(raw, key, False)
        flags[key] = value is True
    return flags


def create_app(
    *,
    db_path: Path,
    auth_port: AuthPort,
    policy_context_provider: Callable[[Principal, str, str], Any] | None = None,
    clock_ms: Callable[[], int] | None = None,
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
) -> FastAPI:
    if not isinstance(db_path, (Path, str)):
        raise TypeError("db_path must be a Path or str")
    resolved_db = Path(db_path)
    if auth_port is None or not callable(getattr(auth_port, "authenticate", None)):
        raise TypeError("auth_port must implement AuthPort.authenticate")
    if policy_context_provider is not None and not callable(policy_context_provider):
        raise TypeError("policy_context_provider must be callable or None")
    if clock_ms is not None and not callable(clock_ms):
        raise TypeError("clock_ms must be callable or None")
    if type(max_body_bytes) is not int or max_body_bytes < 1:
        raise ValueError("max_body_bytes must be a strict positive int")

    now_fn = (lambda: int(time.time() * 1000)) if clock_ms is None else clock_ms

    @contextmanager
    def open_db() -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(resolved_db), timeout=5.0, isolation_level=None)
        try:
            configure_connection(conn)
            yield conn
        finally:
            conn.close()

    def current_now_ms() -> int:
        value = now_fn()
        if type(value) is not int or value < 0:
            raise RuntimeError("clock_ms must return a non-negative int")
        return value

    def authenticate_request(request: Request, conn: sqlite3.Connection) -> Principal:
        headers = _headers_without_duplicates(request)
        return auth_port.authenticate(headers, conn)

    app = FastAPI(
        title="MIKASA control interface",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(_BodyLimitMiddleware, max_body_bytes=max_body_bytes)

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(_req: Request, _exc: RequestValidationError) -> JSONResponse:
        return _error_response(422, "invalid_request", "invalid request parameters")

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(_req: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return _error_response(exc.status_code, code, "request failed")

    @app.exception_handler(Exception)
    async def _unhandled_error_handler(_req: Request, _exc: Exception) -> JSONResponse:
        return _error_response(500, "internal_error", "internal error")

    @app.get("/v1/health")
    async def health(request: Request) -> JSONResponse:
        try:
            with open_db() as conn:
                conn.execute("SELECT 1 FROM control_state WHERE id = 1").fetchone()
                has_auth = (
                    "authorization" in request.headers
                    or "x-mikasa-device-id" in request.headers
                )
                if not has_auth:
                    return JSONResponse(status_code=200, content={"status": "ok", "db_ok": True})
                try:
                    principal = authenticate_request(request, conn)
                except AuthError:
                    return _error_response(403, "unauthorized", "authentication failed")
                summary = get_health(conn)
                counts = summary["counts_by_state"]
                queue_depth = sum(
                    counts.get(state, 0) for state in ("ready", "leased", "waiting", "approved")
                )
                return JSONResponse(
                    status_code=200,
                    content={
                        "status": "stopped" if summary["stopped"] else "ok",
                        "stopped": summary["stopped"],
                        "policy_version": principal.policy_version,
                        "queue_depth": queue_depth,
                        "unknown_count": counts.get("unknown", 0),
                        "latest_cursor": summary["latest_cursor"],
                    },
                )
        except sqlite3.Error:
            return JSONResponse(
                status_code=503,
                content={"status": "degraded", "db_ok": False},
            )

    @app.post("/v1/tasks")
    async def queue_task(request: Request) -> JSONResponse:
        try:
            headers = _headers_without_duplicates(request)
        except AuthError:
            return _error_response(403, "unauthorized", "authentication failed")

        with open_db() as conn:
            try:
                principal = auth_port.authenticate(headers, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")

        idempotency_key = headers.get("idempotency-key")
        if not _is_canonical_uuid(idempotency_key):
            return _error_response(422, "invalid_request", "valid UUID Idempotency-Key required")
        assert idempotency_key is not None

        raw = await request.body()
        try:
            parsed = _parse_strict_json(raw, CreateTaskRequest)
        except ValueError:
            return _error_response(422, "invalid_request", "invalid task payload")
        assert isinstance(parsed, CreateTaskRequest)
        if not _is_canonical_uuid(parsed.target) or not _is_canonical_uuid(parsed.args_ref):
            return _error_response(422, "invalid_request", "target and args_ref must be UUIDs")

        with open_db() as conn:
            try:
                principal = auth_port.authenticate(headers, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")

            flags = _extract_context_flags(
                policy_context_provider,
                principal,
                parsed.op,
                parsed.target,
            )
            try:
                result = admit_task(
                    conn,
                    device_id=principal.device_id,
                    request_key=idempotency_key.lower(),
                    target=parsed.target,
                    op=parsed.op,
                    args_ref=parsed.args_ref,
                    deadline_ms=parsed.deadline_ms,
                    policy_version=principal.policy_version,
                    now_ms=current_now_ms(),
                    scope_valid=flags["scope_valid"],
                    destination_authorized=flags["destination_authorized"],
                    target_current=flags["target_current"],
                    standing_rule_valid=flags["standing_rule_valid"],
                )
            except StoppedError:
                return _error_response(
                    503,
                    "stopped",
                    "control plane is stopped",
                    policy_version=principal.policy_version,
                )
            except IdempotencyConflictError:
                return _error_response(
                    409,
                    "idempotency_conflict",
                    "idempotency key conflict",
                    policy_version=principal.policy_version,
                )
            except PolicyDeniedError as exc:
                return _error_response(
                    403,
                    exc.reason.value,
                    "action denied by policy",
                    policy_version=principal.policy_version,
                )
            except (DeviceAuthError, PolicyVersionMismatchError):
                return _error_response(
                    403,
                    "forbidden",
                    "device or policy version rejected",
                    policy_version=principal.policy_version,
                )
            except ValueError:
                return _error_response(
                    422,
                    "invalid_request",
                    "invalid task parameters",
                    policy_version=principal.policy_version,
                )

            return JSONResponse(
                status_code=202,
                content={
                    "id": result.task_id,
                    "state": result.state,
                    "policy_version": result.policy_version,
                },
            )

    @app.get("/v1/tasks/{task_id}")
    async def fetch_task(task_id: str, request: Request) -> JSONResponse:
        with open_db() as conn:
            try:
                principal = authenticate_request(request, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")
            if not _is_canonical_uuid(task_id):
                return _error_response(422, "invalid_request", "task id must be a UUID")
            try:
                row = get_task(conn, task_id=task_id, device_id=principal.device_id)
            except NotFoundError:
                return _error_response(
                    404,
                    "not_found",
                    "task not found",
                    policy_version=principal.policy_version,
                )
            except DeviceAuthError:
                return _error_response(403, "unauthorized", "device rejected")
            return JSONResponse(
                status_code=200,
                content={
                    "id": row["id"],
                    "state": row["state"],
                    "policy_version": row["policy_version"],
                },
            )

    @app.delete("/v1/tasks/{task_id}")
    async def remove_task(task_id: str, request: Request) -> JSONResponse:
        with open_db() as conn:
            try:
                principal = authenticate_request(request, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")
            if not _is_canonical_uuid(task_id):
                return _error_response(422, "invalid_request", "task id must be a UUID")
            try:
                result = cancel_task(
                    conn,
                    task_id=task_id,
                    device_id=principal.device_id,
                    now_ms=current_now_ms(),
                )
            except NotFoundError:
                return _error_response(
                    404,
                    "not_found",
                    "task not found",
                    policy_version=principal.policy_version,
                )
            except (AlreadyDispatchedError, InvalidStateError):
                return _error_response(
                    409,
                    "already_dispatched",
                    "task cannot be cancelled",
                    policy_version=principal.policy_version,
                )
            except DeviceAuthError:
                return _error_response(403, "unauthorized", "device rejected")
            return JSONResponse(
                status_code=202,
                content={
                    "id": result["task_id"],
                    "state": result["state"],
                    "policy_version": principal.policy_version,
                },
            )

    @app.post("/v1/approvals/{approval_id}")
    async def decide(approval_id: str, request: Request) -> Response:
        try:
            headers = _headers_without_duplicates(request)
        except AuthError:
            return _error_response(403, "unauthorized", "authentication failed")

        with open_db() as conn:
            try:
                auth_port.authenticate(headers, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")

        if not _is_canonical_uuid(approval_id):
            return _error_response(422, "invalid_request", "approval id must be a UUID")
        raw = await request.body()
        try:
            parsed = _parse_strict_json(raw, DecideApprovalRequest)
        except ValueError:
            return _error_response(422, "invalid_request", "invalid approval payload")
        assert isinstance(parsed, DecideApprovalRequest)
        if not _SHA256_RE.fullmatch(parsed.digest) or not _is_canonical_uuid(parsed.assertion_ref):
            return _error_response(422, "invalid_request", "invalid digest or assertion_ref")

        with open_db() as conn:
            try:
                principal = auth_port.authenticate(headers, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")
            try:
                decide_approval(
                    conn,
                    approval_id=approval_id,
                    device_id=principal.device_id,
                    decision=parsed.decision,
                    digest=parsed.digest,
                    assertion_ref=parsed.assertion_ref,
                    policy_version=principal.policy_version,
                    now_ms=current_now_ms(),
                )
            except NotFoundError:
                return _error_response(
                    404,
                    "not_found",
                    "approval not found",
                    policy_version=principal.policy_version,
                )
            except StoppedError:
                return _error_response(
                    503,
                    "stopped",
                    "control plane is stopped",
                    policy_version=principal.policy_version,
                )
            except ApprovalConflictError:
                return _error_response(
                    409,
                    "approval_conflict",
                    "approval expired, changed, or already used",
                    policy_version=principal.policy_version,
                )
            except DeviceAuthError:
                return _error_response(403, "unauthorized", "device rejected")
            return Response(status_code=204)

    @app.post("/v1/stop")
    async def freeze(request: Request) -> JSONResponse:
        with open_db() as conn:
            try:
                principal = authenticate_request(request, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")
            result = trigger_stop(
                conn,
                reason="owner_stop",
                now_ms=current_now_ms(),
                actor=principal.device_id,
            )
            return JSONResponse(
                status_code=202,
                content={
                    "stopped": result["stopped"],
                    "stopped_ms": result["stopped_ms"],
                    "unacked_peers": [],
                },
            )

    @app.get("/v1/events")
    async def events(request: Request) -> Response:
        try:
            headers = _headers_without_duplicates(request)
        except AuthError:
            return _error_response(403, "unauthorized", "authentication failed")

        with open_db() as conn:
            try:
                principal = auth_port.authenticate(headers, conn)
            except AuthError:
                return _error_response(403, "unauthorized", "authentication failed")

            after_raw = request.query_params.get("after")
            max_raw = request.query_params.get("max_events")
            last_event_id = headers.get("last-event-id")

            if after_raw is not None:
                parsed_after = _parse_nonneg_ascii_int(after_raw)
                if parsed_after is None:
                    return _error_response(422, "invalid_request", "after cursor must be a non-negative integer")
                after_cursor = parsed_after
            elif last_event_id is not None:
                parsed_last = _parse_nonneg_ascii_int(last_event_id)
                if parsed_last is None:
                    return _error_response(422, "invalid_request", "Last-Event-ID must be a non-negative integer")
                after_cursor = parsed_last
            else:
                after_cursor = 0

            if max_raw is None:
                limit = 100
            else:
                parsed_limit = _parse_nonneg_ascii_int(max_raw)
                if parsed_limit is None or not 1 <= parsed_limit <= 1000:
                    return _error_response(422, "invalid_request", "max_events must be in 1..1000")
                limit = parsed_limit

            state_row = conn.execute(
                "SELECT next_event_cursor FROM control_state WHERE id = 1"
            ).fetchone()
            if state_row is None:
                return _error_response(503, "unavailable", "control state unavailable")
            latest_cursor = int(state_row[0]) - 1
            gap = after_cursor > latest_cursor
            rows = (
                []
                if gap
                else conn.execute(
                    "SELECT el.cursor, e.id, e.task, e.seq, el.origin, e.kind, e.time_ms, "
                    "e.reason_code, el.policy_version "
                    "FROM event_log AS el "
                    "JOIN event AS e ON e.id = el.event_id "
                    "JOIN task AS t ON t.id = e.task "
                    "WHERE t.device = ? AND el.cursor > ? "
                    "ORDER BY el.cursor ASC LIMIT ?",
                    (principal.device_id, after_cursor, limit),
                ).fetchall()
            )

        def stream_body() -> Iterator[str]:
            if gap:
                payload = json.dumps(
                    {"v": 1, "after": after_cursor, "latest_cursor": latest_cursor},
                    separators=(",", ":"),
                )
                yield f"event: mikasa.snapshot_required\nid: {latest_cursor}\ndata: {payload}\n\n"
                return
            for row in rows:
                cursor = row[0]
                event_obj = {
                    "v": 1,
                    "id": row[1],
                    "task": row[2],
                    "seq": row[3],
                    "origin": row[4],
                    "kind": row[5],
                    "time_ms": row[6],
                    "code": row[7],
                    "policy_version": row[8],
                }
                payload = json.dumps(event_obj, separators=(",", ":"))
                yield f"event: mikasa.event\nid: {cursor}\ndata: {payload}\n\n"

        return StreamingResponse(
            stream_body(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    return app
