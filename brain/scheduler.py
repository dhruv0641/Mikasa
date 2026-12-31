from dataclasses import dataclass
import hashlib
import json
import re
import sqlite3
from typing import Any
from uuid import uuid4

from brain.policy import (
    Decision,
    PolicyContext,
    Reason,
    classify_prohibited_alias,
    evaluate_action,
)
from brain.registry import resolve_op_action
from brain.storage import immediate_transaction

DEFAULT_LEASE_MS = 30_000
DEFAULT_RENEW_MS = 10_000
DEFAULT_APPROVAL_TTL_MS = 60_000
MAX_TOKEN_LEN = 256

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PROBE_CONTEXT = PolicyContext(
    authenticated=True,
    policy_current=True,
    scope_valid=True,
    target_current=True,
    standing_rule_valid=True,
    destination_authorized=True,
    emergency_stopped=False,
    device_revoked=False,
    now_ms=0,
    expires_at_ms=1,
)

_EVENT_KINDS = frozenset(
    {
        "task.accepted",
        "task.waiting",
        "effect.dispatched",
        "effect.unknown",
        "task.verified",
        "task.failed",
        "task.cancelled",
        "task.expired",
    }
)
_EVENT_CODES = frozenset(
    {
        "ok",
        "policy",
        "unavailable",
        "approval",
        "uncertain",
        "expired",
        "cancelled",
        "unverified",
        "budget",
    }
)
_POST_DISPATCH_STATES = frozenset({"dispatched", "unknown", "verified"})
_REMINDER_OPS = frozenset({"alarm.set", "reminder.set"})


class SchedulerError(Exception):
    pass


class StoppedError(SchedulerError):
    pass


class DeviceAuthError(SchedulerError):
    pass


class PolicyVersionMismatchError(SchedulerError):
    pass


class IdempotencyConflictError(SchedulerError):
    pass


class PolicyDeniedError(SchedulerError):
    def __init__(self, decision: Decision, reason: Reason) -> None:
        self.decision = decision
        self.reason = reason
        super().__init__(f"action rejected: {decision.value} ({reason.value})")


class NotFoundError(SchedulerError):
    pass


class AlreadyDispatchedError(SchedulerError):
    pass


class StaleFenceError(SchedulerError):
    pass


class ApprovalConflictError(SchedulerError):
    pass


class InvalidStateError(SchedulerError):
    pass


@dataclass(frozen=True, slots=True)
class AdmissionResult:
    task_id: str
    state: str
    policy_version: int
    request_digest: str
    replayed: bool
    approval_id: str | None = None
    cursor: int | None = None


@dataclass(frozen=True, slots=True)
class LeasedTask:
    task_id: str
    device_id: str
    op: str
    target: str
    args_ref: str
    request_digest: str
    priority: int
    deadline_ms: int
    lease_ms: int
    fence: int
    policy_version: int
    worker_id: str


def configure_connection(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")


def _require_str(value: object, field: str, *, max_len: int = MAX_TOKEN_LEN) -> str:
    if (
        type(value) is not str
        or not value
        or value != value.strip()
        or len(value) > max_len
        or _CTRL_RE.search(value)
    ):
        raise ValueError(
            f"{field} must be a non-empty trimmed string (max {max_len} chars, no control chars)"
        )
    return value


def _require_sha256(value: object, field: str) -> str:
    if type(value) is not str or not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field} must be 64 lowercase hex characters")
    return value


def _require_int(value: object, field: str, *, min_value: int = 0) -> int:
    if type(value) is not int or value < min_value:
        raise ValueError(f"{field} must be a strict int >= {min_value}")
    return value


def _require_priority(priority: int | None, op: str) -> int:
    if priority is None:
        return 1 if op in _REMINDER_OPS else 2
    value = _require_int(priority, "priority", min_value=1)
    if value > 5:
        raise ValueError("priority must be in 1..5")
    return value


def _canonical_request_digest(
    *,
    device_id: str,
    target: str,
    op: str,
    args_ref: str,
    deadline_ms: int,
    policy_version: int,
    target_hint: str | None,
) -> str:
    payload = json.dumps(
        {
            "args_ref": args_ref,
            "deadline_ms": deadline_ms,
            "device_id": device_id,
            "op": op,
            "policy_version": policy_version,
            "target": target,
            "target_hint": target_hint,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _control_state(connection: sqlite3.Connection) -> tuple[int, int, int]:
    row = connection.execute(
        "SELECT stopped, policy_version, next_event_cursor FROM control_state WHERE id = 1"
    ).fetchone()
    if row is None:
        raise InvalidStateError("control_state row missing")
    return row[0], row[1], row[2]


def _append_event(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    origin: str,
    kind: str,
    time_ms: int,
    code: str,
    policy_version: int,
) -> tuple[str, int]:
    if kind not in _EVENT_KINDS:
        raise ValueError(f"unsupported event kind: {kind!r}")
    if code not in _EVENT_CODES:
        raise ValueError(f"unsupported event code: {code!r}")
    seq_row = connection.execute(
        "SELECT COALESCE(MAX(seq), 0) + 1 FROM event WHERE task = ?",
        (task_id,),
    ).fetchone()
    seq = int(seq_row[0])
    _, _, cursor = _control_state(connection)
    event_id = str(uuid4())
    connection.execute(
        "INSERT INTO event(id, task, seq, kind, time_ms, reason_code) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (event_id, task_id, seq, kind, time_ms, code),
    )
    connection.execute(
        "INSERT INTO event_log(cursor, event_id, origin, policy_version) "
        "VALUES (?, ?, ?, ?)",
        (cursor, event_id, origin, policy_version),
    )
    connection.execute(
        "UPDATE control_state SET next_event_cursor = ? WHERE id = 1",
        (cursor + 1,),
    )
    connection.execute(
        "INSERT INTO outbox(id, tries, next_ms, ack_ms) VALUES (?, 0, ?, NULL)",
        (event_id, time_ms),
    )
    return event_id, cursor


def _has_post_dispatch_effect(connection: sqlite3.Connection, task_id: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM effect WHERE task = ? "
        "AND state IN ('dispatched', 'unknown', 'verified') LIMIT 1",
        (task_id,),
    ).fetchone()
    return row is not None


def _require_active_device(connection: sqlite3.Connection, device_id: str) -> int:
    device = connection.execute(
        "SELECT revoked_ms, policy_version FROM device WHERE id = ?",
        (device_id,),
    ).fetchone()
    if device is None:
        raise DeviceAuthError("device is not registered")
    if device[0] is not None:
        raise DeviceAuthError("device is revoked")
    return device[1]


def _verify_device_and_policy(
    connection: sqlite3.Connection,
    device_id: str,
    policy_version: int,
    *,
    require_not_stopped: bool = True,
) -> int:
    stopped, current_policy, _ = _control_state(connection)
    if require_not_stopped and stopped == 1:
        raise StoppedError("control plane is stopped")
    device_policy = _require_active_device(connection, device_id)
    if policy_version != device_policy or policy_version != current_policy:
        raise PolicyVersionMismatchError("policy_version does not match device and control state")
    return current_policy


def _requires_approval_for_dispatch(connection: sqlite3.Connection, task_id: str, op: str) -> bool:
    has_approval = connection.execute(
        "SELECT 1 FROM approval WHERE task = ? LIMIT 1",
        (task_id,),
    ).fetchone()
    if has_approval is not None:
        return True
    action = resolve_op_action(op)
    if action is None:
        return True
    return evaluate_action(action, _PROBE_CONTEXT).decision is Decision.ASK


def admit_task(
    connection: sqlite3.Connection,
    *,
    device_id: str,
    request_key: str,
    target: str,
    op: str,
    args_ref: str,
    deadline_ms: int,
    policy_version: int,
    now_ms: int,
    standing_rule_valid: bool = False,
    destination_authorized: bool = False,
    target_current: bool = False,
    scope_valid: bool = False,
    target_hint: str | None = None,
    priority: int | None = None,
) -> AdmissionResult:
    device_id = _require_str(device_id, "device_id")
    request_key = _require_str(request_key, "request_key")
    target = _require_str(target, "target")
    op = _require_str(op, "op")
    args_ref = _require_str(args_ref, "args_ref")
    deadline_ms = _require_int(deadline_ms, "deadline_ms", min_value=1)
    policy_version = _require_int(policy_version, "policy_version", min_value=1)
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    resolved_priority = _require_priority(priority, op)

    if target_hint is not None and type(target_hint) is not str:
        raise PolicyDeniedError(Decision.DENY, Reason.INVALID_CONTEXT)

    # Check prohibited aliases on op, target, and target_hint before replay lookup.
    if (
        classify_prohibited_alias(op) is not None
        or classify_prohibited_alias(target) is not None
        or (target_hint is not None and classify_prohibited_alias(target_hint) is not None)
    ):
        raise PolicyDeniedError(Decision.BLOCK, Reason.ACTION_BLOCKED)

    digest = _canonical_request_digest(
        device_id=device_id,
        target=target,
        op=op,
        args_ref=args_ref,
        deadline_ms=deadline_ms,
        policy_version=policy_version,
        target_hint=target_hint,
    )

    with immediate_transaction(connection):
        _verify_device_and_policy(connection, device_id, policy_version)

        existing = connection.execute(
            "SELECT t.id, t.state, t.request_digest, r.policy_version, "
            "(SELECT id FROM approval WHERE task = t.id ORDER BY expires_ms DESC LIMIT 1), "
            "(SELECT el.cursor FROM event AS e JOIN event_log AS el ON el.event_id = e.id "
            " WHERE e.task = t.id AND e.seq = 1 LIMIT 1) "
            "FROM task AS t "
            "JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.device = ? AND t.request_key = ?",
            (device_id, request_key),
        ).fetchone()
        if existing is not None:
            if existing[2] != digest:
                raise IdempotencyConflictError("request_key reused with different digest")
            return AdmissionResult(
                task_id=existing[0],
                state=existing[1],
                policy_version=existing[3],
                request_digest=existing[2],
                replayed=True,
                approval_id=existing[4],
                cursor=existing[5],
            )

        action = resolve_op_action(op)
        policy_ctx = PolicyContext(
            authenticated=True,
            policy_current=True,
            scope_valid=scope_valid,
            target_current=target_current,
            standing_rule_valid=standing_rule_valid,
            destination_authorized=destination_authorized,
            emergency_stopped=False,
            device_revoked=False,
            now_ms=now_ms,
            expires_at_ms=deadline_ms,
        )
        policy_result = evaluate_action(op if action is None else action, policy_ctx, target_hint)
        if policy_result.decision in (Decision.DENY, Decision.BLOCK):
            raise PolicyDeniedError(policy_result.decision, policy_result.reason)
        if deadline_ms <= now_ms:
            raise PolicyDeniedError(Decision.DENY, Reason.REQUEST_EXPIRED)

        task_id = str(uuid4())
        approval_id: str | None = None
        if policy_result.decision is Decision.ALLOW:
            state = "ready"
            event_kind, event_code = "task.accepted", "ok"
        else:
            state = "waiting"
            event_kind, event_code = "task.waiting", "approval"

        connection.execute(
            "INSERT INTO task(id, device, op, request_key, request_digest, state, priority, "
            "created_ms, deadline_ms, lease_ms, fence, local_ref) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, ?)",
            (
                task_id,
                device_id,
                op,
                request_key,
                digest,
                state,
                resolved_priority,
                now_ms,
                deadline_ms,
                args_ref,
            ),
        )
        connection.execute(
            "INSERT INTO task_request(task_id, target, args_ref, policy_version, plan_digest, "
            "lease_owner, updated_ms) VALUES (?, ?, ?, ?, ?, NULL, ?)",
            (task_id, target, args_ref, policy_version, digest, now_ms),
        )
        if state == "waiting":
            approval_id = str(uuid4())
            approval_expires = min(now_ms + DEFAULT_APPROVAL_TTL_MS, deadline_ms)
            connection.execute(
                "INSERT INTO approval(id, task, digest, version, expires_ms, used_ms) "
                "VALUES (?, ?, ?, ?, ?, NULL)",
                (approval_id, task_id, digest, policy_version, approval_expires),
            )
        _, cursor = _append_event(
            connection,
            task_id=task_id,
            origin=device_id,
            kind=event_kind,
            time_ms=now_ms,
            code=event_code,
            policy_version=policy_version,
        )
        return AdmissionResult(
            task_id=task_id,
            state=state,
            policy_version=policy_version,
            request_digest=digest,
            replayed=False,
            approval_id=approval_id,
            cursor=cursor,
        )


def lease_next(
    connection: sqlite3.Connection,
    *,
    worker_id: str,
    now_ms: int,
    lease_ms: int = DEFAULT_LEASE_MS,
) -> LeasedTask | None:
    worker_id = _require_str(worker_id, "worker_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    lease_ms = _require_int(lease_ms, "lease_ms", min_value=1)

    with immediate_transaction(connection):
        stopped, current_policy, _ = _control_state(connection)
        if stopped == 1:
            return None

        overdue_rows = connection.execute(
            "SELECT t.id, t.device, r.policy_version FROM task AS t "
            "JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.state IN ('ready', 'waiting', 'approved', 'leased') "
            "AND t.deadline_ms <= ? "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM effect AS e WHERE e.task = t.id "
            "  AND e.state IN ('dispatched', 'unknown', 'verified')"
            ")",
            (now_ms,),
        ).fetchall()
        for task_id, device_id, policy_version in overdue_rows:
            connection.execute(
                "UPDATE task SET state = 'expired', lease_ms = NULL, fence = fence + 1 "
                "WHERE id = ?",
                (task_id,),
            )
            connection.execute(
                "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
                (now_ms, task_id),
            )
            _append_event(
                connection,
                task_id=task_id,
                origin=device_id,
                kind="task.expired",
                time_ms=now_ms,
                code="expired",
                policy_version=policy_version,
            )

        reclaim_rows = connection.execute(
            "SELECT id FROM task "
            "WHERE state = 'leased' AND lease_ms IS NOT NULL AND lease_ms <= ? "
            "AND deadline_ms > ? "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM effect WHERE effect.task = task.id "
            "  AND effect.state IN ('dispatched', 'unknown', 'verified')"
            ")",
            (now_ms, now_ms),
        ).fetchall()
        for (task_id,) in reclaim_rows:
            connection.execute(
                "UPDATE task SET state = 'ready', lease_ms = NULL, fence = fence + 1 "
                "WHERE id = ? AND state = 'leased'",
                (task_id,),
            )
            connection.execute(
                "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
                (now_ms, task_id),
            )

        candidate = connection.execute(
            "SELECT t.id, t.device, t.op, r.target, r.args_ref, t.request_digest, "
            "t.priority, t.deadline_ms, t.fence, r.policy_version "
            "FROM task AS t "
            "JOIN task_request AS r ON r.task_id = t.id "
            "JOIN device AS d ON d.id = t.device "
            "WHERE t.state IN ('ready', 'approved') AND t.deadline_ms > ? "
            "AND d.revoked_ms IS NULL "
            "AND r.policy_version = ? AND d.policy_version = ? "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM effect AS e WHERE e.task = t.id "
            "  AND e.state IN ('dispatched', 'unknown', 'verified')"
            ") "
            "ORDER BY t.priority ASC, t.created_ms ASC, t.id ASC LIMIT 1",
            (now_ms, current_policy, current_policy),
        ).fetchone()
        if candidate is None:
            return None

        new_fence = candidate[8] + 1
        expires_at = now_ms + lease_ms
        updated = connection.execute(
            "UPDATE task SET state = 'leased', lease_ms = ?, fence = ? "
            "WHERE id = ? AND fence = ? AND state IN ('ready', 'approved')",
            (expires_at, new_fence, candidate[0], candidate[8]),
        ).rowcount
        if updated != 1:
            return None
        connection.execute(
            "UPDATE task_request SET lease_owner = ?, updated_ms = ? WHERE task_id = ?",
            (worker_id, now_ms, candidate[0]),
        )
        return LeasedTask(
            task_id=candidate[0],
            device_id=candidate[1],
            op=candidate[2],
            target=candidate[3],
            args_ref=candidate[4],
            request_digest=candidate[5],
            priority=candidate[6],
            deadline_ms=candidate[7],
            lease_ms=expires_at,
            fence=new_fence,
            policy_version=candidate[9],
            worker_id=worker_id,
        )


def renew_lease(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    fence: int,
    worker_id: str,
    now_ms: int,
    renew_ms: int = DEFAULT_RENEW_MS,
) -> int:
    task_id = _require_str(task_id, "task_id")
    fence = _require_int(fence, "fence", min_value=0)
    worker_id = _require_str(worker_id, "worker_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    renew_ms = _require_int(renew_ms, "renew_ms", min_value=1)

    with immediate_transaction(connection):
        stopped, _, _ = _control_state(connection)
        if stopped == 1:
            raise StoppedError("control plane is stopped")
        row = connection.execute(
            "SELECT t.state, t.fence, t.lease_ms, t.deadline_ms, t.device, "
            "r.lease_owner, r.policy_version "
            "FROM task AS t JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("task does not exist")
        _verify_device_and_policy(connection, row[4], row[6])
        if row[0] != "leased" or row[1] != fence or row[5] != worker_id:
            raise StaleFenceError("lease ownership or fence does not match")
        if row[2] is None or now_ms >= row[2]:
            raise StaleFenceError("lease has expired")
        if now_ms >= row[3]:
            raise InvalidStateError("task deadline has expired")
        new_lease_ms = now_ms + renew_ms
        connection.execute(
            "UPDATE task SET lease_ms = ? WHERE id = ? AND fence = ?",
            (new_lease_ms, task_id, fence),
        )
        connection.execute(
            "UPDATE task_request SET updated_ms = ? WHERE task_id = ?",
            (now_ms, task_id),
        )
        return new_lease_ms


def prepare_effect(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    fence: int,
    step: int,
    target_digest: str,
    now_ms: int,
) -> str:
    task_id = _require_str(task_id, "task_id")
    fence = _require_int(fence, "fence", min_value=0)
    step = _require_int(step, "step", min_value=1)
    target_digest = _require_sha256(target_digest, "target_digest")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)

    with immediate_transaction(connection):
        stopped, _, _ = _control_state(connection)
        if stopped == 1:
            raise StoppedError("control plane is stopped")
        row = connection.execute(
            "SELECT t.state, t.fence, t.lease_ms, t.deadline_ms, t.device, r.policy_version "
            "FROM task AS t JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("task does not exist")
        _verify_device_and_policy(connection, row[4], row[5])
        if row[0] != "leased" or row[1] != fence:
            raise StaleFenceError("cannot prepare effect without active matching lease")
        if row[2] is None or now_ms >= row[2]:
            raise StaleFenceError("lease has expired")
        if now_ms >= row[3]:
            raise InvalidStateError("task deadline has expired")
        effect_id = str(uuid4())
        connection.execute(
            "INSERT INTO effect(id, task, step, target_digest, state, receipt_ref) "
            "VALUES (?, ?, ?, ?, 'prepared', NULL)",
            (effect_id, task_id, step, target_digest),
        )
        return effect_id


def mark_dispatched(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    fence: int,
    effect_id: str,
    now_ms: int,
) -> tuple[str, int]:
    task_id = _require_str(task_id, "task_id")
    fence = _require_int(fence, "fence", min_value=0)
    effect_id = _require_str(effect_id, "effect_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)

    with immediate_transaction(connection):
        stopped, _, _ = _control_state(connection)
        if stopped == 1:
            raise StoppedError("control plane is stopped")
        row = connection.execute(
            "SELECT t.state, t.fence, t.device, t.lease_ms, t.deadline_ms, t.op, "
            "t.request_digest, r.policy_version "
            "FROM task AS t JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("task does not exist")
        _verify_device_and_policy(connection, row[2], row[7])
        if row[0] != "leased" or row[1] != fence:
            raise StaleFenceError("cannot dispatch without active matching lease")
        if row[3] is None or now_ms >= row[3]:
            raise StaleFenceError("lease has expired")
        if now_ms >= row[4]:
            raise InvalidStateError("task deadline has expired")
        if _requires_approval_for_dispatch(connection, task_id, row[5]):
            approved = connection.execute(
                "SELECT 1 FROM approval AS a "
                "JOIN approval_decision AS d ON d.approval_id = a.id "
                "WHERE a.task = ? AND d.decision = 'approve' AND d.digest = ? LIMIT 1",
                (task_id, row[6]),
            ).fetchone()
            if approved is None:
                raise ApprovalConflictError("ASK operation requires matching approval decision")
        effect = connection.execute(
            "SELECT state FROM effect WHERE id = ? AND task = ?",
            (effect_id, task_id),
        ).fetchone()
        if effect is None:
            raise NotFoundError("effect does not exist for task")
        if effect[0] != "prepared":
            raise InvalidStateError("only a prepared effect can be marked dispatched")

        # Update task.state BEFORE effect.state to satisfy 0003 triggers.
        connection.execute(
            "UPDATE task SET state = 'dispatched' WHERE id = ? AND fence = ?",
            (task_id, fence),
        )
        connection.execute(
            "UPDATE effect SET state = 'dispatched' WHERE id = ? AND task = ? AND state = 'prepared'",
            (effect_id, task_id),
        )
        connection.execute(
            "UPDATE task_request SET updated_ms = ? WHERE task_id = ?",
            (now_ms, task_id),
        )
        return _append_event(
            connection,
            task_id=task_id,
            origin=row[2],
            kind="effect.dispatched",
            time_ms=now_ms,
            code="ok",
            policy_version=row[7],
        )


def record_outcome(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    fence: int,
    effect_id: str,
    outcome: str,
    now_ms: int,
    receipt_ref: str | None = None,
) -> tuple[str, int]:
    task_id = _require_str(task_id, "task_id")
    fence = _require_int(fence, "fence", min_value=0)
    effect_id = _require_str(effect_id, "effect_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    if outcome not in ("verified", "unknown", "failed"):
        raise ValueError("outcome must be 'verified', 'unknown', or 'failed'")
    if outcome == "verified":
        receipt_ref = _require_str(receipt_ref, "receipt_ref")
    elif receipt_ref is not None:
        receipt_ref = _require_str(receipt_ref, "receipt_ref")

    with immediate_transaction(connection):
        row = connection.execute(
            "SELECT t.state, t.fence, t.device, r.policy_version "
            "FROM task AS t JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("task does not exist")
        if row[1] != fence:
            raise StaleFenceError("stale fence cannot record outcome")
        if row[0] != "dispatched":
            raise InvalidStateError("task must be dispatched to record outcome")
        effect = connection.execute(
            "SELECT state FROM effect WHERE id = ? AND task = ?",
            (effect_id, task_id),
        ).fetchone()
        if effect is None:
            raise NotFoundError("effect does not exist for task")
        if effect[0] != "dispatched":
            raise InvalidStateError("effect must be dispatched to record outcome")

        # Update task.state BEFORE effect.state to satisfy 0003 triggers.
        connection.execute(
            "UPDATE task SET state = ?, lease_ms = NULL WHERE id = ? AND fence = ?",
            (outcome, task_id, fence),
        )
        connection.execute(
            "UPDATE effect SET state = ?, receipt_ref = COALESCE(?, receipt_ref) "
            "WHERE id = ? AND task = ? AND state = 'dispatched'",
            (outcome, receipt_ref, effect_id, task_id),
        )
        connection.execute(
            "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
            (now_ms, task_id),
        )
        event_map = {
            "verified": ("task.verified", "ok"),
            "unknown": ("effect.unknown", "uncertain"),
            "failed": ("task.failed", "unavailable"),
        }
        kind, code = event_map[outcome]
        return _append_event(
            connection,
            task_id=task_id,
            origin=row[2],
            kind=kind,
            time_ms=now_ms,
            code=code,
            policy_version=row[3],
        )


def recover_on_start(connection: sqlite3.Connection, *, now_ms: int) -> dict[str, list[str]]:
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    reclaimed: list[str] = []
    marked_unknown: list[str] = []

    with immediate_transaction(connection):
        leased_rows = connection.execute(
            "SELECT id FROM task "
            "WHERE state = 'leased' AND lease_ms IS NOT NULL AND lease_ms <= ? "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM effect WHERE effect.task = task.id "
            "  AND effect.state IN ('dispatched', 'unknown', 'verified')"
            ")",
            (now_ms,),
        ).fetchall()
        for (task_id,) in leased_rows:
            connection.execute(
                "UPDATE task SET state = 'ready', lease_ms = NULL, fence = fence + 1 "
                "WHERE id = ? AND state = 'leased'",
                (task_id,),
            )
            connection.execute(
                "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
                (now_ms, task_id),
            )
            reclaimed.append(task_id)

        dispatched_rows = connection.execute(
            "SELECT t.id, t.device, r.policy_version FROM task AS t "
            "JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.state = 'dispatched' AND (t.lease_ms IS NULL OR t.lease_ms <= ?)",
            (now_ms,),
        ).fetchall()
        for task_id, device_id, policy_version in dispatched_rows:
            # Never revert a dispatched task to ready; transition to unknown.
            connection.execute(
                "UPDATE task SET state = 'unknown', lease_ms = NULL, fence = fence + 1 "
                "WHERE id = ? AND state = 'dispatched'",
                (task_id,),
            )
            connection.execute(
                "UPDATE effect SET state = 'unknown' WHERE task = ? AND state = 'dispatched'",
                (task_id,),
            )
            connection.execute(
                "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
                (now_ms, task_id),
            )
            _append_event(
                connection,
                task_id=task_id,
                origin=device_id,
                kind="effect.unknown",
                time_ms=now_ms,
                code="uncertain",
                policy_version=policy_version,
            )
            marked_unknown.append(task_id)

    return {"reclaimed": reclaimed, "marked_unknown": marked_unknown}


def reconcile_unknown(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    effect_id: str,
    resolved_state: str,
    receipt_ref: str | None,
    now_ms: int,
) -> tuple[str, int]:
    task_id = _require_str(task_id, "task_id")
    effect_id = _require_str(effect_id, "effect_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    if resolved_state not in ("verified", "failed"):
        raise ValueError("resolved_state must be 'verified' or 'failed'")
    if resolved_state == "verified":
        receipt_ref = _require_str(receipt_ref, "receipt_ref")
    elif receipt_ref is not None:
        receipt_ref = _require_str(receipt_ref, "receipt_ref")

    with immediate_transaction(connection):
        row = connection.execute(
            "SELECT t.state, t.device, r.policy_version "
            "FROM task AS t JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("task does not exist")
        if row[0] != "unknown":
            raise InvalidStateError("only an unknown task can be reconciled")
        effect = connection.execute(
            "SELECT state FROM effect WHERE id = ? AND task = ?",
            (effect_id, task_id),
        ).fetchone()
        if effect is None:
            raise NotFoundError("effect does not exist for task")
        if effect[0] != "unknown":
            raise InvalidStateError("only an unknown effect can be reconciled")
        if resolved_state == "verified":
            sibling = connection.execute(
                "SELECT 1 FROM effect WHERE task = ? AND id <> ? "
                "AND state IN ('dispatched', 'unknown') LIMIT 1",
                (task_id, effect_id),
            ).fetchone()
            if sibling is not None:
                raise InvalidStateError(
                    "cannot mark task verified while a sibling effect remains dispatched or unknown"
                )

        connection.execute(
            "UPDATE task SET state = ?, fence = fence + 1 WHERE id = ? AND state = 'unknown'",
            (resolved_state, task_id),
        )
        connection.execute(
            "UPDATE effect SET state = ?, receipt_ref = COALESCE(?, receipt_ref) "
            "WHERE id = ? AND task = ? AND state = 'unknown'",
            (resolved_state, receipt_ref, effect_id, task_id),
        )
        connection.execute(
            "UPDATE task_request SET updated_ms = ? WHERE task_id = ?",
            (now_ms, task_id),
        )
        kind, code = (
            ("task.verified", "ok") if resolved_state == "verified" else ("task.failed", "unverified")
        )
        return _append_event(
            connection,
            task_id=task_id,
            origin=row[1],
            kind=kind,
            time_ms=now_ms,
            code=code,
            policy_version=row[2],
        )


def cancel_task(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    device_id: str,
    now_ms: int,
) -> dict[str, Any]:
    task_id = _require_str(task_id, "task_id")
    device_id = _require_str(device_id, "device_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)

    with immediate_transaction(connection):
        _require_active_device(connection, device_id)
        row = connection.execute(
            "SELECT t.state, t.device, r.policy_version "
            "FROM task AS t JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.id = ?",
            (task_id,),
        ).fetchone()
        if row is None or row[1] != device_id:
            raise NotFoundError("task not found for device")
        state = row[0]
        if state == "cancelled":
            return {"task_id": task_id, "state": "cancelled", "replayed": True}
        if state in _POST_DISPATCH_STATES or _has_post_dispatch_effect(connection, task_id):
            raise AlreadyDispatchedError("cannot cancel task after effect dispatch")
        if state in ("failed", "expired"):
            raise InvalidStateError(f"cannot cancel task in state {state!r}")

        connection.execute(
            "UPDATE task SET state = 'cancelled', lease_ms = NULL, fence = fence + 1 "
            "WHERE id = ?",
            (task_id,),
        )
        connection.execute(
            "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
            (now_ms, task_id),
        )
        _, cursor = _append_event(
            connection,
            task_id=task_id,
            origin=device_id,
            kind="task.cancelled",
            time_ms=now_ms,
            code="cancelled",
            policy_version=row[2],
        )
        return {"task_id": task_id, "state": "cancelled", "replayed": False, "cursor": cursor}


def decide_approval(
    connection: sqlite3.Connection,
    *,
    approval_id: str,
    device_id: str,
    decision: str,
    digest: str,
    assertion_ref: str,
    policy_version: int,
    now_ms: int,
) -> dict[str, Any]:
    approval_id = _require_str(approval_id, "approval_id")
    device_id = _require_str(device_id, "device_id")
    digest = _require_str(digest, "digest")
    assertion_ref = _require_str(assertion_ref, "assertion_ref")
    policy_version = _require_int(policy_version, "policy_version", min_value=1)
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    if decision not in ("approve", "deny"):
        raise ValueError("decision must be 'approve' or 'deny'")

    with immediate_transaction(connection):
        stopped, current_policy, _ = _control_state(connection)
        device_policy = _require_active_device(connection, device_id)
        row = connection.execute(
            "SELECT a.task, a.digest, a.version, a.expires_ms, a.used_ms, "
            "t.device, t.state, t.deadline_ms, r.policy_version "
            "FROM approval AS a "
            "JOIN task AS t ON t.id = a.task "
            "JOIN task_request AS r ON r.task_id = t.id "
            "WHERE a.id = ?",
            (approval_id,),
        ).fetchone()
        if row is None or row[5] != device_id:
            raise NotFoundError("approval not found for device")
        if decision == "approve" and stopped == 1:
            raise StoppedError("cannot approve while control plane is stopped")
        if row[4] is not None:
            raise ApprovalConflictError("approval was already decided")
        if now_ms >= row[3]:
            raise ApprovalConflictError("approval has expired")
        if now_ms >= row[7]:
            raise ApprovalConflictError("task deadline has expired")
        if row[1] != digest:
            raise ApprovalConflictError("approval digest mismatch")
        if (
            row[2] != policy_version
            or current_policy != policy_version
            or device_policy != policy_version
        ):
            raise ApprovalConflictError("approval policy_version is stale")
        if row[6] != "waiting":
            raise ApprovalConflictError("task is no longer waiting for approval")
        used_assertion = connection.execute(
            "SELECT 1 FROM approval_decision WHERE assertion_ref = ? LIMIT 1",
            (assertion_ref,),
        ).fetchone()
        if used_assertion is not None:
            raise ApprovalConflictError("assertion_ref was already used")

        connection.execute(
            "INSERT INTO approval_decision(approval_id, device, decision, digest, assertion_ref, decided_ms) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (approval_id, device_id, decision, digest, assertion_ref, now_ms),
        )
        connection.execute(
            "UPDATE approval SET used_ms = ? WHERE id = ? AND used_ms IS NULL",
            (now_ms, approval_id),
        )
        if decision == "approve":
            connection.execute(
                "UPDATE task SET state = 'approved', fence = fence + 1 "
                "WHERE id = ? AND state = 'waiting'",
                (row[0],),
            )
            connection.execute(
                "UPDATE task_request SET updated_ms = ? WHERE task_id = ?",
                (now_ms, row[0]),
            )
            return {"approval_id": approval_id, "task_id": row[0], "state": "approved"}

        connection.execute(
            "UPDATE task SET state = 'cancelled', fence = fence + 1 "
            "WHERE id = ? AND state = 'waiting'",
            (row[0],),
        )
        connection.execute(
            "UPDATE task_request SET updated_ms = ? WHERE task_id = ?",
            (now_ms, row[0]),
        )
        _, cursor = _append_event(
            connection,
            task_id=row[0],
            origin=device_id,
            kind="task.cancelled",
            time_ms=now_ms,
            code="approval",
            policy_version=row[8],
        )
        return {
            "approval_id": approval_id,
            "task_id": row[0],
            "state": "cancelled",
            "cursor": cursor,
        }


def trigger_stop(
    connection: sqlite3.Connection,
    *,
    reason: str,
    now_ms: int,
    actor: str = "system",
) -> dict[str, Any]:
    reason = _require_str(reason, "reason")
    actor = _require_str(actor, "actor")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)

    with immediate_transaction(connection):
        connection.execute(
            "UPDATE control_state SET stopped = 1, stopped_ms = ?, stop_reason = ? WHERE id = 1",
            (now_ms, reason),
        )
        # Revoke pre-stop waiting and approved tasks so they cannot resume automatically.
        to_cancel = connection.execute(
            "SELECT t.id, t.device, r.policy_version FROM task AS t "
            "JOIN task_request AS r ON r.task_id = t.id "
            "WHERE t.state IN ('waiting', 'approved') "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM effect AS e WHERE e.task = t.id "
            "  AND e.state IN ('dispatched', 'unknown', 'verified')"
            ")"
        ).fetchall()
        for task_id, device_id, policy_version in to_cancel:
            connection.execute(
                "UPDATE task SET state = 'cancelled', lease_ms = NULL, fence = fence + 1 "
                "WHERE id = ?",
                (task_id,),
            )
            connection.execute(
                "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
                (now_ms, task_id),
            )
            _append_event(
                connection,
                task_id=task_id,
                origin=device_id,
                kind="task.cancelled",
                time_ms=now_ms,
                code="cancelled",
                policy_version=policy_version,
            )

        releasable = connection.execute(
            "SELECT id FROM task WHERE state = 'leased' "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM effect WHERE effect.task = task.id "
            "  AND effect.state IN ('dispatched', 'unknown', 'verified')"
            ")"
        ).fetchall()
        released_ids = {row[0] for row in releasable}
        for (task_id,) in releasable:
            connection.execute(
                "UPDATE task SET state = 'ready', lease_ms = NULL, fence = fence + 1 "
                "WHERE id = ? AND state = 'leased'",
                (task_id,),
            )
            connection.execute(
                "UPDATE task_request SET lease_owner = NULL, updated_ms = ? WHERE task_id = ?",
                (now_ms, task_id),
            )

        remaining = connection.execute(
            "SELECT id FROM task WHERE state IN ('leased', 'approved')"
        ).fetchall()
        fenced_count = len(released_ids) + len(to_cancel)
        for (task_id,) in remaining:
            if task_id in released_ids:
                continue
            connection.execute("UPDATE task SET fence = fence + 1 WHERE id = ?", (task_id,))
            fenced_count += 1

        connection.execute(
            "INSERT INTO control_state_audit(action, actor, reason, at_ms) "
            "VALUES ('stop', ?, ?, ?)",
            (actor, reason, now_ms),
        )
        return {
            "stopped": True,
            "stopped_ms": now_ms,
            "actor": actor,
            "reason": reason,
            "released_tasks": len(released_ids),
            "cancelled_tasks": len(to_cancel),
            "fenced_tasks": fenced_count,
        }


def resume_after_stop(
    connection: sqlite3.Connection,
    *,
    now_ms: int,
    actor: str = "owner",
    reason: str = "manual_restart",
) -> dict[str, Any]:
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    actor = _require_str(actor, "actor")
    reason = _require_str(reason, "reason")
    with immediate_transaction(connection):
        connection.execute(
            "UPDATE control_state SET stopped = 0, stopped_ms = NULL, stop_reason = NULL "
            "WHERE id = 1"
        )
        connection.execute(
            "INSERT INTO control_state_audit(action, actor, reason, at_ms) "
            "VALUES ('resume', ?, ?, ?)",
            (actor, reason, now_ms),
        )
    return {"stopped": False, "resumed_ms": now_ms, "actor": actor, "reason": reason}


def read_events_after(
    connection: sqlite3.Connection,
    *,
    device_id: str,
    after_cursor: int,
    limit: int = 100,
) -> dict[str, Any]:
    device_id = _require_str(device_id, "device_id")
    after_cursor = _require_int(after_cursor, "after_cursor", min_value=0)
    limit = _require_int(limit, "limit", min_value=1)
    if limit > 1000:
        raise ValueError("limit must be in 1..1000")

    _require_active_device(connection, device_id)
    _, _, next_cursor = _control_state(connection)
    latest_cursor = next_cursor - 1
    gap = after_cursor > latest_cursor
    rows = connection.execute(
        "SELECT el.cursor, e.id, e.task, e.seq, el.origin, e.kind, e.time_ms, "
        "e.reason_code, el.policy_version "
        "FROM event_log AS el "
        "JOIN event AS e ON e.id = el.event_id "
        "JOIN task AS t ON t.id = e.task "
        "WHERE t.device = ? AND el.cursor > ? "
        "ORDER BY el.cursor ASC LIMIT ?",
        (device_id, after_cursor, limit),
    ).fetchall()
    events = [
        {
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
        for row in rows
    ]
    last_cursor = rows[-1][0] if rows else after_cursor
    return {
        "events": events,
        "cursor": last_cursor,
        "latest_cursor": latest_cursor,
        "gap": gap,
    }


def get_task(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    device_id: str,
) -> dict[str, Any]:
    task_id = _require_str(task_id, "task_id")
    device_id = _require_str(device_id, "device_id")
    _require_active_device(connection, device_id)
    row = connection.execute(
        "SELECT t.id, t.device, t.op, t.state, t.priority, t.created_ms, t.deadline_ms, "
        "t.lease_ms, t.fence, r.policy_version, r.target, r.args_ref, r.updated_ms "
        "FROM task AS t JOIN task_request AS r ON r.task_id = t.id "
        "WHERE t.id = ?",
        (task_id,),
    ).fetchone()
    if row is None or row[1] != device_id:
        raise NotFoundError("task not found for device")
    return {
        "id": row[0],
        "state": row[3],
        "policy_version": row[9],
        "op": row[2],
        "priority": row[4],
        "created_ms": row[5],
        "deadline_ms": row[6],
        "lease_ms": row[7],
        "fence": row[8],
        "target": row[10],
        "args_ref": row[11],
        "updated_ms": row[12],
    }


def get_health(connection: sqlite3.Connection) -> dict[str, Any]:
    stopped, policy_version, next_cursor = _control_state(connection)
    counts = dict(
        connection.execute("SELECT state, COUNT(*) FROM task GROUP BY state").fetchall()
    )
    return {
        "stopped": bool(stopped),
        "policy_version": policy_version,
        "latest_cursor": next_cursor - 1,
        "counts_by_state": counts,
    }
