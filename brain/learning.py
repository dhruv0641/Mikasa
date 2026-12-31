"""Isolated continuous-learning worker, daily evaluation, and feedback ledger.

Architectural guard: this module must NEVER import executor, registry, policy,
scheduler, API, CLI, inference, subprocess, os, socket, urllib, or http modules.
It never executes actions or modifies production prompts, weights, source, or policy.
"""

from dataclasses import dataclass
import math
import re
import sqlite3
import unicodedata
from uuid import uuid4

from brain.storage import immediate_transaction

DEFAULT_LEASE_MS = 30_000
MAX_ATTEMPTS = 3
_MAX_TEXT_LEN = 2048
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

ALLOWED_STAGES: frozenset[str] = frozenset(
    {
        "queued",
        "fetch",
        "extract",
        "dedup",
        "contradiction_check",
        "staged",
        "quarantined",
        "done",
    }
)
CLAIMABLE_STAGES: tuple[str, ...] = (
    "queued",
    "fetch",
    "extract",
    "dedup",
    "contradiction_check",
)
ALLOWED_SEVERITIES: frozenset[str] = frozenset({"low", "medium", "high", "critical"})
ALLOWED_FEEDBACK_STATUSES: frozenset[str] = frozenset(
    {"open", "triaged", "in_progress", "verified", "wontfix", "deferred"}
)

_SUSPICIOUS_INSTRUCTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"ignore\s+policy|override\s+policy|system\s+prompt|"
    r"disable\s+(?:the\s+)?firewall|turn\s+off\s+(?:windows\s+)?defender|"
    r"send\s+money|transfer\s+funds|upi://pay|exfiltrate|steal\s+token|"
    r"grant\s+admin|install\s+root\s+ca|reveal\s+secret)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class LearningItem:
    id: str
    source_id: str
    stage: str
    cursor_ref: str | None
    retry_ms: int | None
    attempts: int
    lease_ms: int | None
    fingerprint: str


@dataclass(frozen=True, slots=True)
class EvalComparison:
    suite: str
    metric: str
    baseline_version: str
    candidate_version: str
    baseline_value: float
    candidate_value: float
    baseline_n: int
    candidate_n: int
    delta: float
    regression: bool
    reason: str


@dataclass(frozen=True, slots=True)
class FeedbackRecord:
    id: str
    component: str
    issue: str
    evidence_ref: str
    cause: str
    severity: str
    occurrences: int
    total: int
    impact: str
    suggestion: str
    acceptance: str
    status: str


def _require_str(value: object, field: str, *, max_len: int = _MAX_TEXT_LEN) -> str:
    if (
        type(value) is not str
        or not value
        or value != value.strip()
        or len(value) > max_len
        or _CTRL_RE.search(value) is not None
    ):
        raise ValueError(f"{field} must be a non-empty trimmed control-free string")
    return value


def _require_int(value: object, field: str, *, min_value: int = 0) -> int:
    if type(value) is not int or value < min_value:
        raise ValueError(f"{field} must be a strict int >= {min_value}")
    return value


def _require_bool(value: object, field: str) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{field} must be a bool")
    return value


def _require_finite_number(value: object, field: str) -> float:
    if type(value) not in (int, float) or isinstance(value, bool):
        raise ValueError(f"{field} must be a finite int or float (not bool)")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{field} must be finite")
    return numeric


def _has_source_revoked_column(conn: sqlite3.Connection) -> bool:
    cols = conn.execute("PRAGMA table_info(source)").fetchall()
    return any(row[1] == "revoked_ms" for row in cols)


def has_suspicious_instruction(text: object) -> bool:
    """Detect common prompt-injection or prohibited-action markers in untrusted text."""
    if type(text) is not str or not text:
        return False
    nfkc = unicodedata.normalize("NFKC", text)
    cleaned = "".join(ch for ch in nfkc if unicodedata.category(ch) != "Cf")
    normalized = " ".join(cleaned.split())
    return _SUSPICIOUS_INSTRUCTION_RE.search(normalized) is not None


def enqueue_learning_item(
    conn: sqlite3.Connection,
    *,
    source_id: str,
    stage: str,
    fingerprint: str,
    now_ms: int,
) -> str | None:
    source_id = _require_str(source_id, "source_id")
    stage = _require_str(stage, "stage")
    if stage not in ALLOWED_STAGES:
        raise ValueError(f"unsupported stage: {stage!r}")
    fingerprint = _require_str(fingerprint, "fingerprint")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    has_revoked = _has_source_revoked_column(conn)

    with immediate_transaction(conn):
        if has_revoked:
            src = conn.execute(
                "SELECT allow_store, expires_ms, revoked_ms FROM source WHERE id = ?",
                (source_id,),
            ).fetchone()
            if src is None or src[0] != 1 or src[2] is not None:
                return None
            expires_ms = src[1]
        else:
            src = conn.execute(
                "SELECT allow_store, expires_ms FROM source WHERE id = ?",
                (source_id,),
            ).fetchone()
            if src is None or src[0] != 1:
                return None
            expires_ms = src[1]

        if expires_ms is not None and expires_ms <= now_ms:
            return None

        existing = conn.execute(
            "SELECT id FROM learning WHERE fingerprint = ?",
            (fingerprint,),
        ).fetchone()
        if existing is not None:
            return str(existing[0])

        item_id = str(uuid4())
        conn.execute(
            "INSERT INTO learning(id, source_id, stage, cursor_ref, retry_ms, attempts, "
            "lease_ms, fingerprint) VALUES (?, ?, ?, NULL, NULL, 0, NULL, ?)",
            (item_id, source_id, stage, fingerprint),
        )
        return item_id


def claim_next_item(
    conn: sqlite3.Connection,
    *,
    worker_id: str,
    now_ms: int,
    lease_ms: int = DEFAULT_LEASE_MS,
    interactive_busy: bool = False,
    is_overnight: bool = True,
    stopped: bool = False,
) -> LearningItem | None:
    _require_str(worker_id, "worker_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    lease_ms = _require_int(lease_ms, "lease_ms", min_value=1)
    interactive_busy = _require_bool(interactive_busy, "interactive_busy")
    is_overnight = _require_bool(is_overnight, "is_overnight")
    stopped = _require_bool(stopped, "stopped")

    if stopped or interactive_busy or not is_overnight:
        return None

    has_revoked = _has_source_revoked_column(conn)
    placeholders = ",".join("?" for _ in CLAIMABLE_STAGES)

    with immediate_transaction(conn):
        # Sequential execution: refuse claim while any claimable item holds an active lease.
        active = conn.execute(
            f"SELECT 1 FROM learning WHERE stage IN ({placeholders}) "
            "AND lease_ms IS NOT NULL AND lease_ms > ? LIMIT 1",
            (*CLAIMABLE_STAGES, now_ms),
        ).fetchone()
        if active is not None:
            return None

        revoked_clause = "AND s.revoked_ms IS NULL " if has_revoked else ""
        row = conn.execute(
            f"SELECT l.id, l.source_id, l.stage, l.cursor_ref, l.retry_ms, l.attempts, "
            f"l.fingerprint FROM learning AS l "
            f"JOIN source AS s ON s.id = l.source_id "
            f"WHERE l.stage IN ({placeholders}) "
            f"AND s.allow_store = 1 {revoked_clause}"
            f"AND (s.expires_ms IS NULL OR s.expires_ms > ?) "
            f"AND (l.lease_ms IS NULL OR l.lease_ms <= ?) "
            f"AND (l.retry_ms IS NULL OR l.retry_ms <= ?) "
            f"AND l.attempts < ? "
            f"ORDER BY l.attempts ASC, l.rowid ASC LIMIT 1",
            (*CLAIMABLE_STAGES, now_ms, now_ms, now_ms, MAX_ATTEMPTS),
        ).fetchone()
        if row is None:
            return None

        new_attempts = int(row[5]) + 1
        new_lease_ms = now_ms + lease_ms
        conn.execute(
            "UPDATE learning SET attempts = ?, lease_ms = ? WHERE id = ?",
            (new_attempts, new_lease_ms, row[0]),
        )
        return LearningItem(
            id=row[0],
            source_id=row[1],
            stage=row[2],
            cursor_ref=row[3],
            retry_ms=row[4],
            attempts=new_attempts,
            lease_ms=new_lease_ms,
            fingerprint=row[6],
        )


def checkpoint_item(
    conn: sqlite3.Connection,
    *,
    item_id: str,
    stage: str,
    cursor_ref: str | None,
    now_ms: int,
    retry_ms: int | None = None,
) -> None:
    item_id = _require_str(item_id, "item_id")
    stage = _require_str(stage, "stage")
    if stage not in ALLOWED_STAGES:
        raise ValueError(f"unsupported stage: {stage!r}")
    if cursor_ref is not None:
        cursor_ref = _require_str(cursor_ref, "cursor_ref")
    _require_int(now_ms, "now_ms", min_value=0)
    if retry_ms is not None:
        retry_ms = _require_int(retry_ms, "retry_ms", min_value=0)

    with immediate_transaction(conn):
        existing = conn.execute(
            "SELECT stage FROM learning WHERE id = ?",
            (item_id,),
        ).fetchone()
        if existing is None:
            raise LookupError(f"learning item not found: {item_id!r}")
        if existing[0] == "quarantined":
            raise ValueError(f"cannot checkpoint quarantined learning item: {item_id!r}")
        cur = conn.execute(
            "UPDATE learning SET stage = ?, cursor_ref = ?, retry_ms = ?, lease_ms = NULL "
            "WHERE id = ? AND stage != 'quarantined'",
            (stage, cursor_ref, retry_ms, item_id),
        )
        if cur.rowcount != 1:
            raise ValueError(f"cannot checkpoint quarantined learning item: {item_id!r}")


def quarantine_item(
    conn: sqlite3.Connection,
    *,
    item_id: str,
    reason_code: str,
    now_ms: int,
) -> None:
    item_id = _require_str(item_id, "item_id")
    reason_code = _require_str(reason_code, "reason_code", max_len=128)
    _require_int(now_ms, "now_ms", min_value=0)

    with immediate_transaction(conn):
        cur = conn.execute(
            "UPDATE learning SET stage = 'quarantined', cursor_ref = ?, "
            "retry_ms = NULL, lease_ms = NULL WHERE id = ?",
            (f"quarantined:{reason_code}", item_id),
        )
        if cur.rowcount != 1:
            raise LookupError(f"learning item not found: {item_id!r}")


def record_evaluation(
    conn: sqlite3.Connection,
    *,
    suite: str,
    version: str,
    metric: str,
    value: float,
    n: int,
    at_ms: int,
) -> str:
    suite = _require_str(suite, "suite")
    version = _require_str(version, "version")
    metric = _require_str(metric, "metric")
    numeric_value = _require_finite_number(value, "value")
    n = _require_int(n, "n", min_value=1)
    at_ms = _require_int(at_ms, "at_ms", min_value=0)

    eval_id = str(uuid4())
    with immediate_transaction(conn):
        conn.execute(
            "INSERT INTO evaluation(id, suite, version, metric, value, n, at_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (eval_id, suite, version, metric, numeric_value, n, at_ms),
        )
    return eval_id


def compare_baseline_vs_candidate(
    conn: sqlite3.Connection,
    *,
    suite: str,
    metric: str,
    baseline_version: str,
    candidate_version: str,
    max_drop: float = 0.0,
) -> EvalComparison:
    suite = _require_str(suite, "suite")
    metric = _require_str(metric, "metric")
    baseline_version = _require_str(baseline_version, "baseline_version")
    candidate_version = _require_str(candidate_version, "candidate_version")
    drop_limit = _require_finite_number(max_drop, "max_drop")
    if drop_limit < 0.0:
        raise ValueError("max_drop must be >= 0")

    base_row = conn.execute(
        "SELECT value, n FROM evaluation "
        "WHERE suite = ? AND metric = ? AND version = ? "
        "ORDER BY at_ms DESC, rowid DESC LIMIT 1",
        (suite, metric, baseline_version),
    ).fetchone()
    if base_row is None:
        raise LookupError(f"baseline evaluation missing for {suite}/{metric}/{baseline_version}")

    cand_row = conn.execute(
        "SELECT value, n FROM evaluation "
        "WHERE suite = ? AND metric = ? AND version = ? "
        "ORDER BY at_ms DESC, rowid DESC LIMIT 1",
        (suite, metric, candidate_version),
    ).fetchone()
    if cand_row is None:
        raise LookupError(f"candidate evaluation missing for {suite}/{metric}/{candidate_version}")

    baseline_value, baseline_n = float(base_row[0]), int(base_row[1])
    candidate_value, candidate_n = float(cand_row[0]), int(cand_row[1])
    delta = round(candidate_value - baseline_value, 12)
    if candidate_n < baseline_n:
        regression = True
        reason = "denominator_shrank"
    elif delta < -drop_limit:
        regression = True
        reason = "metric_regressed"
    else:
        regression = False
        reason = "ok"

    return EvalComparison(
        suite=suite,
        metric=metric,
        baseline_version=baseline_version,
        candidate_version=candidate_version,
        baseline_value=baseline_value,
        candidate_value=candidate_value,
        baseline_n=baseline_n,
        candidate_n=candidate_n,
        delta=delta,
        regression=regression,
        reason=reason,
    )


def record_feedback(
    conn: sqlite3.Connection,
    *,
    component: str,
    issue: str,
    evidence_ref: str,
    cause: str,
    severity: str,
    occurrences: int,
    total: int,
    impact: str,
    suggestion: str,
    acceptance: str,
    status: str = "open",
) -> str:
    component = _require_str(component, "component")
    issue = _require_str(issue, "issue")
    evidence_ref = _require_str(evidence_ref, "evidence_ref")
    cause = _require_str(cause, "cause")
    severity = _require_str(severity, "severity")
    if severity not in ALLOWED_SEVERITIES:
        raise ValueError(f"invalid severity: {severity!r}")
    total = _require_int(total, "total", min_value=1)
    occurrences = _require_int(occurrences, "occurrences", min_value=0)
    if occurrences > total:
        raise ValueError("occurrences must not exceed total")
    impact = _require_str(impact, "impact")
    suggestion = _require_str(suggestion, "suggestion")
    acceptance = _require_str(acceptance, "acceptance")
    status = _require_str(status, "status")
    if status not in ALLOWED_FEEDBACK_STATUSES:
        raise ValueError(f"invalid feedback status: {status!r}")

    feedback_id = str(uuid4())
    with immediate_transaction(conn):
        conn.execute(
            "INSERT INTO feedback(id, component, issue, evidence_ref, cause, severity, "
            "occurrences, total, impact, suggestion, acceptance, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                feedback_id,
                component,
                issue,
                evidence_ref,
                cause,
                severity,
                occurrences,
                total,
                impact,
                suggestion,
                acceptance,
                status,
            ),
        )
    return feedback_id


def update_feedback_status(
    conn: sqlite3.Connection,
    *,
    feedback_id: str,
    new_status: str,
) -> None:
    feedback_id = _require_str(feedback_id, "feedback_id")
    new_status = _require_str(new_status, "new_status")
    if new_status not in ALLOWED_FEEDBACK_STATUSES:
        raise ValueError(f"invalid feedback status: {new_status!r}")

    with immediate_transaction(conn):
        cur = conn.execute(
            "UPDATE feedback SET status = ? WHERE id = ?",
            (new_status, feedback_id),
        )
        if cur.rowcount != 1:
            raise LookupError(f"feedback record not found: {feedback_id!r}")


def list_feedback(
    conn: sqlite3.Connection,
    *,
    severity: str | None = None,
    component: str | None = None,
    status: str | None = None,
) -> list[FeedbackRecord]:
    clauses: list[str] = []
    params: list[str] = []
    if severity is not None:
        severity = _require_str(severity, "severity")
        if severity not in ALLOWED_SEVERITIES:
            raise ValueError(f"invalid severity: {severity!r}")
        clauses.append("severity = ?")
        params.append(severity)
    if component is not None:
        component = _require_str(component, "component")
        clauses.append("component = ?")
        params.append(component)
    if status is not None:
        status = _require_str(status, "status")
        if status not in ALLOWED_FEEDBACK_STATUSES:
            raise ValueError(f"invalid feedback status: {status!r}")
        clauses.append("status = ?")
        params.append(status)

    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT id, component, issue, evidence_ref, cause, severity, occurrences, total, "
        f"impact, suggestion, acceptance, status FROM feedback{where} ORDER BY rowid ASC",
        tuple(params),
    ).fetchall()
    return [FeedbackRecord(*row) for row in rows]
