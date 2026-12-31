from collections import deque
from dataclasses import dataclass
import sqlite3
import unicodedata
from uuid import uuid4

from brain.storage import immediate_transaction

MS_PER_HOUR = 3_600_000
MS_PER_DAY = 86_400_000

DURABLE_KINDS = frozenset(
    {"short_term", "long_term", "semantic", "episodic", "preference", "procedural"}
)
ALL_MEMORY_KINDS = DURABLE_KINDS | {"working"}
VALID_SCOPES = frozenset({"private", "public", "device_only"})
DEFAULT_READ_SCOPES = ("private", "public")
VALID_STATUSES = frozenset({"candidate", "active", "disputed", "expired", "withdrawn"})
DEFAULT_READ_STATUSES = ("active", "disputed")
VALID_CONFIDENCE = frozenset({"confirmed", "corroborated", "tentative", "disputed"})
CONFIRMED_CONFIDENCE = ("confirmed", "corroborated")
VALID_PREFERENCE_ORIGINS = frozenset({"explicit", "inferred"})

DEFAULT_RETENTION_MS: dict[str, int] = {
    "short_term": MS_PER_DAY,
    "episodic": 30 * MS_PER_DAY,
    "long_term": 365 * MS_PER_DAY,
    "semantic": 365 * MS_PER_DAY,
    "preference": 365 * MS_PER_DAY,
    "procedural": 365 * MS_PER_DAY,
}

_WORKING_ALLOWED_MODALITIES = frozenset({"text", "summary", "slot"})
_TRAINING_STAGE_MARKERS = ("train", "export", "adapter", "lora", "qlora", "dataset")
_MAX_FTS_TERMS = 16
_MAX_CANDIDATES = 20
MAX_CITATIONS = 4


class MemoryErrorBase(Exception):
    pass


class RightsDeniedError(MemoryErrorBase):
    pass


class TombstonedError(MemoryErrorBase):
    pass


class RestoreQuarantinedError(MemoryErrorBase):
    pass


class RestoreVerificationError(MemoryErrorBase):
    pass


class NotFoundError(MemoryErrorBase):
    pass


class ConflictStateError(MemoryErrorBase):
    pass


@dataclass(frozen=True, slots=True)
class WorkingEntry:
    turn_id: str
    role: str
    text: str
    modality: str
    created_ms: int


class WorkingBuffer:
    """Ephemeral, session-scoped ring buffer. Never persisted to SQLite."""

    def __init__(self, max_items: int = 16) -> None:
        if type(max_items) is not int or max_items < 1:
            raise ValueError("max_items must be a positive int")
        self._max_items = max_items
        self._entries: deque[WorkingEntry] = deque(maxlen=max_items)

    def append(
        self,
        *,
        turn_id: str,
        role: str,
        text: str,
        created_ms: int,
        modality: str = "text",
    ) -> WorkingEntry:
        turn_id = _require_id(turn_id, "turn_id")
        role = _require_id(role, "role")
        created_ms = _require_int(created_ms, "created_ms", min_value=0)
        if modality not in _WORKING_ALLOWED_MODALITIES:
            raise RightsDeniedError(f"working memory rejects modality: {modality!r}")
        normalized = _normalize_text(text, "text")
        entry = WorkingEntry(
            turn_id=turn_id,
            role=role,
            text=normalized,
            modality=modality,
            created_ms=created_ms,
        )
        self._entries.append(entry)
        return entry

    def items(self) -> tuple[WorkingEntry, ...]:
        return tuple(self._entries)

    def clear(self) -> None:
        self._entries.clear()

    def __len__(self) -> int:
        return len(self._entries)


@dataclass(frozen=True, slots=True)
class MemoryRecord:
    id: str
    source_id: str
    kind: str
    scope: str
    subject_ref: str
    fact_ref: str
    status: str
    confidence: str
    preference_origin: str | None
    predicate: str
    normalized_value: str
    display_text: str
    aliases_text: str
    version: int
    supersedes: str | None
    score: float | None
    valid_from_ms: int
    valid_to_ms: int | None
    expires_ms: int | None
    observed_ms: int
    created_ms: int
    updated_ms: int
    disputed: bool = False
    rank: float | None = None


@dataclass(frozen=True, slots=True)
class WriteResult:
    record: MemoryRecord
    deduplicated: bool = False
    superseded_id: str | None = None
    conflicted_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LineageNode:
    id: str
    status: str
    supersedes: str | None
    version: int | None
    display_text: str | None
    redacted: bool


@dataclass(frozen=True, slots=True)
class TombstoneRecord:
    tombstone_id: str
    entity_kind: str
    target_id: str
    source_id: str | None
    revision: int
    reason_code: str
    at_ms: int


@dataclass(frozen=True, slots=True)
class RevocationReport:
    log_id: str
    target_kind: str
    target_id: str
    reason_code: str
    memories_withdrawn: int
    fts_deleted: int
    learning_deleted: int
    tombstones_written: int
    offline_replicas_pending: int
    adapter_quarantine_required: bool
    at_ms: int


@dataclass(frozen=True, slots=True)
class ReplayReport:
    applied_tombstones: int
    sources_revoked: int
    memories_withdrawn: int
    fts_deleted: int
    learning_deleted: int
    last_replay_revision: int
    state: str


def configure_memory_connection(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.execute("PRAGMA secure_delete = ON")
    # SQLite 3.45.1 lacks the 3.51.3 WAL-reset fix cited in MIKASA §08.
    connection.execute("PRAGMA journal_mode = DELETE")


def _require_id(value: object, field: str) -> str:
    if type(value) is not str or not value or value != value.strip():
        raise ValueError(f"{field} must be a non-empty trimmed string")
    return value


def _require_int(value: object, field: str, *, min_value: int = 0) -> int:
    if type(value) is not int or value < min_value:
        raise ValueError(f"{field} must be a strict int >= {min_value}")
    return value


def _normalize_text(value: object, field: str, *, allow_empty: bool = False) -> str:
    if type(value) is not str:
        raise ValueError(f"{field} must be a string")
    normalized = unicodedata.normalize("NFC", value).strip()
    if not allow_empty and not normalized:
        raise ValueError(f"{field} must not be empty")
    return normalized


def _normalize_value(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _require_scope(scope: str) -> str:
    if scope not in VALID_SCOPES:
        raise ValueError(f"unsupported scope: {scope!r}")
    return scope


def _require_durable_kind(kind: str) -> str:
    if kind == "working":
        raise RightsDeniedError("working memory must stay in WorkingBuffer, not SQLite")
    if kind not in DURABLE_KINDS:
        raise ValueError(f"unsupported memory kind: {kind!r}")
    return kind


def _require_confidence(confidence: str) -> str:
    if confidence not in VALID_CONFIDENCE:
        raise ValueError(f"unsupported confidence: {confidence!r}")
    return confidence


def _require_preference_origin(kind: str, origin: str | None) -> str | None:
    if kind == "preference":
        if origin not in VALID_PREFERENCE_ORIGINS:
            raise ValueError("preference memory requires preference_origin ('explicit' or 'inferred')")
        return origin
    if origin is not None:
        raise ValueError("preference_origin is valid only for preference memory")
    return None


def _require_restore_ready(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT state FROM memory_restore_state WHERE id = 1"
    ).fetchone()
    if row is None or row[0] != "ready":
        raise RestoreQuarantinedError("memory store is quarantined pending tombstone replay")


def _next_revision(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT COALESCE(MAX(revision), 0) + 1 FROM tombstone"
    ).fetchone()
    return int(row[0])


def _validate_source_writable(
    connection: sqlite3.Connection,
    source_id: str,
    *,
    now_ms: int,
) -> tuple[str, int | None]:
    tomb = connection.execute(
        "SELECT 1 FROM tombstone_entry WHERE entity_kind = 'source' AND target_id = ? LIMIT 1",
        (source_id,),
    ).fetchone()
    if tomb is not None:
        raise TombstonedError("source is tombstoned")

    row = connection.execute(
        "SELECT allow_store, revoked_ms, expires_ms, scope FROM source WHERE id = ?",
        (source_id,),
    ).fetchone()
    if row is None:
        raise RightsDeniedError("source does not exist")
    if row[0] != 1:
        raise RightsDeniedError("source allow_store is denied")
    if row[1] is not None:
        raise RightsDeniedError("source is revoked")
    if row[2] is not None and row[2] <= now_ms:
        raise RightsDeniedError("source is expired")
    return row[3], row[2]


def _check_memory_not_tombstoned(connection: sqlite3.Connection, memory_id: str) -> None:
    row = connection.execute(
        "SELECT 1 FROM tombstone_entry WHERE entity_kind = 'memory' AND target_id = ? LIMIT 1",
        (memory_id,),
    ).fetchone()
    if row is not None:
        raise TombstonedError("memory is tombstoned")


def _tokenize_fts_query(query: str) -> list[str]:
    normalized = unicodedata.normalize("NFC", query)
    tokens: list[str] = []
    current: list[str] = []
    for ch in normalized:
        if unicodedata.category(ch)[0] in ("L", "N", "M"):
            current.append(ch)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))

    deduped: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        key = token.casefold()
        if key not in seen:
            seen.add(key)
            deduped.append(token)
            if len(deduped) >= _MAX_FTS_TERMS:
                break
    return deduped


def build_fts_query(
    query: str,
    *,
    prefix: bool = False,
    match_any: bool = False,
) -> str | None:
    tokens = _tokenize_fts_query(query)
    if not tokens:
        return None
    parts: list[str] = []
    for token in tokens:
        escaped = token.replace('"', '""')
        parts.append(f'"{escaped}"*' if prefix else f'"{escaped}"')
    joiner = " OR " if match_any else " AND "
    return joiner.join(parts)


def _row_to_record(row: tuple, *, rank: float | None = None) -> MemoryRecord:
    return MemoryRecord(
        id=row[0],
        source_id=row[1],
        kind=row[2],
        scope=row[3],
        subject_ref=row[4],
        fact_ref=row[5],
        status=row[6],
        confidence=row[7],
        preference_origin=row[8],
        predicate=row[9],
        normalized_value=row[10],
        display_text=row[11],
        aliases_text=row[12],
        version=row[13],
        supersedes=row[14],
        score=row[15],
        valid_from_ms=row[16],
        valid_to_ms=row[17],
        expires_ms=row[18],
        observed_ms=row[19],
        created_ms=row[20],
        updated_ms=row[21],
        disputed=(row[6] == "disputed" or row[7] == "disputed"),
        rank=rank,
    )


_RECORD_SELECT = (
    "SELECT m.id, m.source_id, mm.kind, mm.scope, m.subject_ref, m.fact_ref, "
    "m.status, mm.confidence, mm.preference_origin, mm.predicate, "
    "mm.normalized_value, mm.display_text, mm.aliases_text, mm.version, "
    "m.supersedes, m.score, mm.valid_from_ms, mm.valid_to_ms, m.expires_ms, "
    "mm.observed_ms, mm.created_ms, mm.updated_ms "
)


def register_source(
    connection: sqlite3.Connection,
    *,
    source_id: str,
    observed_ms: int,
    allow_store: bool,
    allow_train: bool = False,
    scope: str = "private",
    purpose: str = "memory",
    origin_ref: str | None = None,
    expires_ms: int | None = None,
    now_ms: int | None = None,
) -> str:
    source_id = _require_id(source_id, "source_id")
    observed_ms = _require_int(observed_ms, "observed_ms", min_value=0)
    scope = _require_scope(scope)
    purpose = _normalize_text(purpose, "purpose")
    if origin_ref is not None:
        origin_ref = _normalize_text(origin_ref, "origin_ref")
    if expires_ms is not None:
        expires_ms = _require_int(expires_ms, "expires_ms", min_value=1)
    updated_ms = observed_ms if now_ms is None else _require_int(now_ms, "now_ms", min_value=0)
    if type(allow_store) is not bool or type(allow_train) is not bool:
        raise ValueError("allow_store and allow_train must be bool")

    with immediate_transaction(connection):
        tomb = connection.execute(
            "SELECT 1 FROM tombstone_entry WHERE entity_kind = 'source' AND target_id = ? LIMIT 1",
            (source_id,),
        ).fetchone()
        if tomb is not None:
            raise TombstonedError("cannot register a tombstoned source_id")
        connection.execute(
            "INSERT INTO source(id, origin_ref, observed_ms, allow_store, allow_train, "
            "expires_ms, revoked_ms, scope, purpose, updated_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)",
            (
                source_id,
                origin_ref,
                observed_ms,
                1 if allow_store else 0,
                1 if allow_train else 0,
                expires_ms,
                scope,
                purpose,
                updated_ms,
            ),
        )
    return source_id


def _effective_expiry(
    *,
    kind: str,
    now_ms: int,
    requested_expires_ms: int | None,
    source_expires_ms: int | None,
) -> int:
    default_exp = now_ms + DEFAULT_RETENTION_MS[kind]
    candidates = [default_exp]
    if requested_expires_ms is not None:
        candidates.append(_require_int(requested_expires_ms, "expires_ms", min_value=1))
    if source_expires_ms is not None:
        candidates.append(source_expires_ms)
    effective = min(candidates)
    if effective <= now_ms:
        raise RightsDeniedError("effective expiry is not in the future")
    return effective


def _find_overlapping_records(
    connection: sqlite3.Connection,
    *,
    scope: str,
    subject_ref: str,
    predicate: str,
    valid_from_ms: int,
    valid_to_ms: int | None,
    now_ms: int,
    exclude_id: str | None = None,
) -> list[tuple]:
    params: list[object] = [scope, subject_ref, predicate, now_ms, now_ms]
    sql = (
        "SELECT m.id, m.status, mm.kind, mm.confidence, mm.preference_origin, "
        "mm.normalized_value, mm.valid_from_ms, mm.valid_to_ms, mm.observed_ms, mm.version "
        "FROM memory AS m "
        "JOIN memory_meta AS mm ON mm.memory_id = m.id "
        "JOIN source AS s ON s.id = m.source_id "
        "WHERE mm.scope = ? "
        "AND m.subject_ref = ? "
        "AND mm.predicate = ? "
        "AND m.status IN ('active', 'disputed') "
        "AND s.allow_store = 1 "
        "AND s.revoked_ms IS NULL "
        "AND (s.expires_ms IS NULL OR s.expires_ms > ?) "
        "AND mm.revoked_ms IS NULL "
        "AND (m.expires_ms IS NULL OR m.expires_ms > ?) "
        "AND NOT EXISTS ("
        "    SELECT 1 FROM tombstone_entry AS te "
        "    WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
        "       OR (te.entity_kind = 'source' AND te.target_id = m.source_id)"
        ")"
    )
    if valid_to_ms is not None:
        sql += " AND mm.valid_from_ms < ?"
        params.append(valid_to_ms)
    sql += " AND (mm.valid_to_ms IS NULL OR mm.valid_to_ms > ?)"
    params.append(valid_from_ms)
    if exclude_id is not None:
        sql += " AND m.id <> ?"
        params.append(exclude_id)
    return connection.execute(sql, params).fetchall()


def _fetch_record_by_id(connection: sqlite3.Connection, memory_id: str) -> MemoryRecord:
    row = connection.execute(
        _RECORD_SELECT
        + "FROM memory AS m "
        "JOIN memory_meta AS mm ON mm.memory_id = m.id "
        "WHERE m.id = ?",
        (memory_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError("memory not found")
    return _row_to_record(row)


def write_memory(
    connection: sqlite3.Connection,
    *,
    source_id: str,
    kind: str,
    subject_ref: str,
    predicate: str,
    value: str,
    display_text: str,
    now_ms: int,
    memory_id: str | None = None,
    fact_ref: str | None = None,
    aliases_text: str = "",
    scope: str | None = None,
    confidence: str = "tentative",
    preference_origin: str | None = None,
    status: str = "active",
    score: float | None = None,
    valid_from_ms: int | None = None,
    valid_to_ms: int | None = None,
    observed_ms: int | None = None,
    expires_ms: int | None = None,
) -> WriteResult:
    source_id = _require_id(source_id, "source_id")
    kind = _require_durable_kind(kind)
    subject_ref = _normalize_text(subject_ref, "subject_ref")
    predicate = _normalize_text(predicate, "predicate")
    normalized_value = _normalize_value(_normalize_text(value, "value"))
    display_text = _normalize_text(display_text, "display_text")
    aliases_text = _normalize_text(aliases_text, "aliases_text", allow_empty=True)
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    confidence = _require_confidence(confidence)
    preference_origin = _require_preference_origin(kind, preference_origin)
    if status not in ("candidate", "active"):
        raise ValueError("new memory status must be 'candidate' or 'active'")
    if score is not None and (isinstance(score, bool) or not 0.0 <= float(score) <= 1.0):
        raise ValueError("score must be between 0 and 1")
    v_from = now_ms if valid_from_ms is None else _require_int(valid_from_ms, "valid_from_ms", min_value=0)
    if valid_to_ms is not None:
        valid_to_ms = _require_int(valid_to_ms, "valid_to_ms", min_value=1)
        if valid_to_ms <= v_from:
            raise ValueError("valid_to_ms must be greater than valid_from_ms")
    obs = now_ms if observed_ms is None else _require_int(observed_ms, "observed_ms", min_value=0)
    mem_id = str(uuid4()) if memory_id is None else _require_id(memory_id, "memory_id")
    f_ref = mem_id if fact_ref is None else _require_id(fact_ref, "fact_ref")

    with immediate_transaction(connection):
        _require_restore_ready(connection)
        source_scope, source_expires = _validate_source_writable(connection, source_id, now_ms=now_ms)
        _check_memory_not_tombstoned(connection, mem_id)

        if scope is None:
            resolved_scope = source_scope
        else:
            resolved_scope = _require_scope(scope)
            # Most restrictive scope wins: never widen device_only/private source into public.
            rank = {"public": 0, "private": 1, "device_only": 2}
            if rank[resolved_scope] < rank[source_scope]:
                raise RightsDeniedError("cannot widen source scope on memory write")

        effective_expires = _effective_expiry(
            kind=kind,
            now_ms=now_ms,
            requested_expires_ms=expires_ms,
            source_expires_ms=source_expires,
        )

        superseded_id: str | None = None
        conflicted_ids: list[str] = []
        write_status = status
        write_confidence = confidence
        write_version = 1

        if status == "active":
            overlapping = _find_overlapping_records(
                connection,
                scope=resolved_scope,
                subject_ref=subject_ref,
                predicate=predicate,
                valid_from_ms=v_from,
                valid_to_ms=valid_to_ms,
                now_ms=now_ms,
            )
            for row in overlapping:
                row_id, row_status, row_kind, _row_conf, row_pref_origin, row_val, _vf, _vt, row_obs, row_ver = row
                if row_val == normalized_value:
                    new_obs = max(row_obs, obs)
                    connection.execute(
                        "UPDATE memory_meta SET observed_ms = ?, updated_ms = ? WHERE memory_id = ?",
                        (new_obs, now_ms, row_id),
                    )
                    return WriteResult(
                        record=_fetch_record_by_id(connection, row_id),
                        deduplicated=True,
                    )

            for row in overlapping:
                row_id, _row_status, row_kind, _row_conf, row_pref_origin, _row_val, _vf, _vt, _row_obs, row_ver = row
                if (
                    kind == "preference"
                    and preference_origin == "explicit"
                    and row_kind == "preference"
                    and row_pref_origin == "inferred"
                ):
                    superseded_id = row_id
                    write_version = max(write_version, row_ver + 1)
                    write_confidence = "confirmed"
                    connection.execute(
                        "UPDATE memory SET status = 'withdrawn' WHERE id = ?",
                        (row_id,),
                    )
                else:
                    conflicted_ids.append(row_id)

            if conflicted_ids:
                write_status = "disputed"
                write_confidence = "disputed"
                for cid in conflicted_ids:
                    connection.execute(
                        "UPDATE memory SET status = 'disputed' WHERE id = ?",
                        (cid,),
                    )
                    connection.execute(
                        "UPDATE memory_meta SET confidence = 'disputed', updated_ms = ? "
                        "WHERE memory_id = ?",
                        (now_ms, cid),
                    )

        connection.execute(
            "INSERT INTO memory(id, source_id, kind, subject_ref, fact_ref, status, score, supersedes, expires_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                mem_id,
                source_id,
                kind,
                subject_ref,
                f_ref,
                write_status,
                None if score is None else float(score),
                superseded_id,
                effective_expires,
            ),
        )
        connection.execute(
            "INSERT INTO memory_meta(memory_id, kind, scope, predicate, normalized_value, "
            "display_text, aliases_text, confidence, preference_origin, version, "
            "valid_from_ms, valid_to_ms, observed_ms, created_ms, updated_ms, revoked_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
            (
                mem_id,
                kind,
                resolved_scope,
                predicate,
                normalized_value,
                display_text,
                aliases_text,
                write_confidence,
                preference_origin,
                write_version,
                v_from,
                valid_to_ms,
                obs,
                now_ms,
                now_ms,
            ),
        )
        return WriteResult(
            record=_fetch_record_by_id(connection, mem_id),
            deduplicated=False,
            superseded_id=superseded_id,
            conflicted_ids=tuple(conflicted_ids),
        )


def correct_memory(
    connection: sqlite3.Connection,
    *,
    memory_id: str,
    source_id: str,
    value: str,
    display_text: str,
    now_ms: int,
    new_memory_id: str | None = None,
    aliases_text: str | None = None,
    confidence: str = "confirmed",
    preference_origin: str | None = None,
    expires_ms: int | None = None,
) -> WriteResult:
    memory_id = _require_id(memory_id, "memory_id")
    source_id = _require_id(source_id, "source_id")
    normalized_value = _normalize_value(_normalize_text(value, "value"))
    display_text = _normalize_text(display_text, "display_text")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    confidence = _require_confidence(confidence)
    new_id = str(uuid4()) if new_memory_id is None else _require_id(new_memory_id, "new_memory_id")

    with immediate_transaction(connection):
        _require_restore_ready(connection)
        _check_memory_not_tombstoned(connection, memory_id)
        _check_memory_not_tombstoned(connection, new_id)
        source_scope, source_expires = _validate_source_writable(connection, source_id, now_ms=now_ms)

        old = connection.execute(
            "SELECT m.id, m.status, m.subject_ref, m.fact_ref, m.score, "
            "mm.kind, mm.scope, mm.predicate, mm.aliases_text, mm.preference_origin, "
            "mm.version, mm.valid_from_ms, mm.valid_to_ms, mm.revoked_ms "
            "FROM memory AS m "
            "JOIN memory_meta AS mm ON mm.memory_id = m.id "
            "WHERE m.id = ?",
            (memory_id,),
        ).fetchone()
        if old is None:
            raise NotFoundError("memory to correct does not exist")
        if old[1] in ("withdrawn", "expired") or old[13] is not None:
            raise ConflictStateError("cannot supersede a withdrawn or expired memory")

        old_kind = old[5]
        old_scope = old[6]
        rank = {"public": 0, "private": 1, "device_only": 2}
        if rank[old_scope] < rank[source_scope]:
            raise RightsDeniedError("correction source cannot widen scope")
        resolved_origin = (
            _require_preference_origin(old_kind, preference_origin if preference_origin is not None else "explicit")
            if old_kind == "preference"
            else _require_preference_origin(old_kind, preference_origin)
        )
        new_aliases = (
            old[8]
            if aliases_text is None
            else _normalize_text(aliases_text, "aliases_text", allow_empty=True)
        )
        effective_expires = _effective_expiry(
            kind=old_kind,
            now_ms=now_ms,
            requested_expires_ms=expires_ms,
            source_expires_ms=source_expires,
        )

        # Insert new row first, then withdraw superseded row (auto-clears its FTS entry).
        connection.execute(
            "INSERT INTO memory(id, source_id, kind, subject_ref, fact_ref, status, score, supersedes, expires_ms) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (new_id, source_id, old_kind, old[2], old[3], old[4], memory_id, effective_expires),
        )
        connection.execute(
            "INSERT INTO memory_meta(memory_id, kind, scope, predicate, normalized_value, "
            "display_text, aliases_text, confidence, preference_origin, version, "
            "valid_from_ms, valid_to_ms, observed_ms, created_ms, updated_ms, revoked_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
            (
                new_id,
                old_kind,
                old_scope,
                old[7],
                normalized_value,
                display_text,
                new_aliases,
                confidence,
                resolved_origin,
                old[10] + 1,
                old[11],
                old[12],
                now_ms,
                now_ms,
                now_ms,
            ),
        )
        connection.execute(
            "UPDATE memory SET status = 'withdrawn' WHERE id = ?",
            (memory_id,),
        )
        return WriteResult(
            record=_fetch_record_by_id(connection, new_id),
            superseded_id=memory_id,
        )


def get_memory(
    connection: sqlite3.Connection,
    memory_id: str,
    *,
    now_ms: int,
    allowed_scopes: tuple[str, ...] = DEFAULT_READ_SCOPES,
    allowed_statuses: tuple[str, ...] = DEFAULT_READ_STATUSES,
    require_confirmed: bool = False,
) -> MemoryRecord | None:
    memory_id = _require_id(memory_id, "memory_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    if not allowed_scopes or not allowed_statuses:
        return None
    for s in allowed_scopes:
        _require_scope(s)
    for st in allowed_statuses:
        if st not in VALID_STATUSES:
            raise ValueError(f"unsupported status: {st!r}")

    _require_restore_ready(connection)

    scope_ph = ",".join("?" for _ in allowed_scopes)
    status_ph = ",".join("?" for _ in allowed_statuses)
    params: list[object] = [memory_id, *allowed_scopes, *allowed_statuses, now_ms, now_ms]
    sql = (
        _RECORD_SELECT
        + "FROM memory AS m "
        "JOIN memory_meta AS mm ON mm.memory_id = m.id "
        "JOIN source AS s ON s.id = m.source_id "
        f"WHERE m.id = ? AND mm.scope IN ({scope_ph}) AND m.status IN ({status_ph}) "
        "AND s.allow_store = 1 AND s.revoked_ms IS NULL "
        "AND (s.expires_ms IS NULL OR s.expires_ms > ?) "
        "AND mm.revoked_ms IS NULL "
        "AND (m.expires_ms IS NULL OR m.expires_ms > ?) "
        "AND NOT EXISTS ("
        "    SELECT 1 FROM tombstone_entry AS te "
        "    WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
        "       OR (te.entity_kind = 'source' AND te.target_id = m.source_id)"
        ")"
    )
    if require_confirmed:
        sql += " AND m.status = 'active' AND mm.confidence IN ('confirmed', 'corroborated')"

    row = connection.execute(sql, params).fetchone()
    return None if row is None else _row_to_record(row)


def search_memory(
    connection: sqlite3.Connection,
    query: str,
    *,
    now_ms: int,
    allowed_scopes: tuple[str, ...] = DEFAULT_READ_SCOPES,
    allowed_kinds: tuple[str, ...] | None = None,
    allowed_statuses: tuple[str, ...] = DEFAULT_READ_STATUSES,
    subject_ref: str | None = None,
    require_confirmed: bool = False,
    prefix: bool = False,
    limit: int = MAX_CITATIONS,
) -> list[MemoryRecord]:
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    limit = _require_int(limit, "limit", min_value=1)
    if not allowed_scopes or not allowed_statuses:
        return []
    for s in allowed_scopes:
        _require_scope(s)
    for st in allowed_statuses:
        if st not in VALID_STATUSES:
            raise ValueError(f"unsupported status: {st!r}")
    if allowed_kinds is not None:
        if not allowed_kinds:
            return []
        for k in allowed_kinds:
            _require_durable_kind(k)

    _require_restore_ready(connection)
    match_expr = build_fts_query(query, prefix=prefix)
    if match_expr is None:
        return []

    scope_ph = ",".join("?" for _ in allowed_scopes)
    status_ph = ",".join("?" for _ in allowed_statuses)
    params: list[object] = [match_expr, *allowed_scopes, *allowed_statuses]
    where = [
        "memory_fts MATCH ?",
        f"mm.scope IN ({scope_ph})",
        f"m.status IN ({status_ph})",
    ]
    if allowed_kinds is not None:
        kind_ph = ",".join("?" for _ in allowed_kinds)
        where.append(f"mm.kind IN ({kind_ph})")
        params.extend(allowed_kinds)
    if subject_ref is not None:
        where.append("m.subject_ref = ?")
        params.append(_normalize_text(subject_ref, "subject_ref"))
    if require_confirmed:
        where.append("m.status = 'active'")
        where.append("mm.confidence IN ('confirmed', 'corroborated')")

    where.extend(
        [
            "s.allow_store = 1",
            "s.revoked_ms IS NULL",
            "(s.expires_ms IS NULL OR s.expires_ms > ?)",
            "mm.revoked_ms IS NULL",
            "(m.expires_ms IS NULL OR m.expires_ms > ?)",
            "NOT EXISTS ("
            "    SELECT 1 FROM tombstone_entry AS te "
            "    WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
            "       OR (te.entity_kind = 'source' AND te.target_id = m.source_id)"
            ")",
        ]
    )
    params.extend([now_ms, now_ms, _MAX_CANDIDATES])

    sql = (
        _RECORD_SELECT
        + ", bm25(memory_fts) AS rank "
        "FROM memory_fts AS f "
        "JOIN memory AS m ON m.id = f.memory_id "
        "JOIN memory_meta AS mm ON mm.memory_id = m.id "
        "JOIN source AS s ON s.id = m.source_id "
        f"WHERE {' AND '.join(where)} "
        "ORDER BY rank ASC, m.id ASC "
        "LIMIT ?"
    )
    rows = connection.execute(sql, params).fetchall()

    cap = min(limit, MAX_CITATIONS)
    results: list[MemoryRecord] = []
    seen_tuples: set[tuple[str, str, str]] = set()
    for row in rows:
        record = _row_to_record(row[:22], rank=float(row[22]))
        key = (record.subject_ref, record.predicate, record.normalized_value)
        if key in seen_tuples:
            continue
        seen_tuples.add(key)
        results.append(record)
        if len(results) >= cap:
            break
    return results


def list_conflicts(
    connection: sqlite3.Connection,
    *,
    now_ms: int,
    allowed_scopes: tuple[str, ...] = DEFAULT_READ_SCOPES,
    subject_ref: str | None = None,
) -> list[MemoryRecord]:
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    if not allowed_scopes:
        return []
    for s in allowed_scopes:
        _require_scope(s)
    _require_restore_ready(connection)

    scope_ph = ",".join("?" for _ in allowed_scopes)
    params: list[object] = [*allowed_scopes, now_ms, now_ms]
    sql = (
        _RECORD_SELECT
        + "FROM memory AS m "
        "JOIN memory_meta AS mm ON mm.memory_id = m.id "
        "JOIN source AS s ON s.id = m.source_id "
        f"WHERE mm.scope IN ({scope_ph}) "
        "AND (m.status = 'disputed' OR mm.confidence = 'disputed') "
        "AND m.status NOT IN ('withdrawn', 'expired') "
        "AND s.allow_store = 1 AND s.revoked_ms IS NULL "
        "AND (s.expires_ms IS NULL OR s.expires_ms > ?) "
        "AND mm.revoked_ms IS NULL "
        "AND (m.expires_ms IS NULL OR m.expires_ms > ?) "
        "AND NOT EXISTS ("
        "    SELECT 1 FROM tombstone_entry AS te "
        "    WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
        "       OR (te.entity_kind = 'source' AND te.target_id = m.source_id)"
        ")"
    )
    if subject_ref is not None:
        sql += " AND m.subject_ref = ?"
        params.append(_normalize_text(subject_ref, "subject_ref"))
    sql += " ORDER BY m.subject_ref ASC, mm.predicate ASC, mm.created_ms ASC"
    return [_row_to_record(row) for row in connection.execute(sql, params).fetchall()]


def get_lineage(
    connection: sqlite3.Connection,
    memory_id: str,
    *,
    now_ms: int,
    allowed_scopes: tuple[str, ...] = DEFAULT_READ_SCOPES,
) -> list[LineageNode]:
    memory_id = _require_id(memory_id, "memory_id")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    for s in allowed_scopes:
        _require_scope(s)
    _require_restore_ready(connection)

    nodes: list[LineageNode] = []
    visited: set[str] = set()
    current: str | None = memory_id
    while current is not None and current not in visited:
        visited.add(current)
        row = connection.execute(
            "SELECT m.id, m.status, m.supersedes, m.source_id, m.expires_ms, "
            "mm.scope, mm.version, mm.display_text, mm.revoked_ms, "
            "s.allow_store, s.revoked_ms, s.expires_ms, "
            "EXISTS(SELECT 1 FROM tombstone_entry AS te "
            "       WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
            "          OR (te.entity_kind = 'source' AND te.target_id = m.source_id)) "
            "FROM memory AS m "
            "LEFT JOIN memory_meta AS mm ON mm.memory_id = m.id "
            "JOIN source AS s ON s.id = m.source_id "
            "WHERE m.id = ?",
            (current,),
        ).fetchone()
        if row is None:
            break
        (
            m_id,
            m_status,
            m_supersedes,
            _m_source,
            m_expires,
            mm_scope,
            mm_version,
            mm_display,
            mm_revoked,
            s_allow,
            s_revoked,
            s_expires,
            is_tombstoned,
        ) = row
        visible = (
            not is_tombstoned
            and m_status in ("candidate", "active", "disputed")
            and mm_scope in allowed_scopes
            and mm_revoked is None
            and s_allow == 1
            and s_revoked is None
            and (s_expires is None or s_expires > now_ms)
            and (m_expires is None or m_expires > now_ms)
        )
        nodes.append(
            LineageNode(
                id=m_id,
                status="tombstoned" if is_tombstoned else m_status,
                supersedes=m_supersedes,
                version=mm_version if visible else None,
                display_text=mm_display if visible else None,
                redacted=not visible,
            )
        )
        current = m_supersedes
    return nodes


def _write_tombstone(
    connection: sqlite3.Connection,
    *,
    entity_kind: str,
    target_id: str,
    source_id: str | None,
    reason_code: str,
    at_ms: int,
    tombstone_id: str | None = None,
    revision: int | None = None,
) -> bool:
    existing = connection.execute(
        "SELECT 1 FROM tombstone_entry WHERE entity_kind = ? AND target_id = ? LIMIT 1",
        (entity_kind, target_id),
    ).fetchone()
    if existing is not None:
        return False
    t_id = str(uuid4()) if tombstone_id is None else tombstone_id
    rev = _next_revision(connection) if revision is None else revision
    connection.execute(
        "INSERT INTO tombstone(id, revision, at_ms) VALUES (?, ?, ?)",
        (t_id, rev, at_ms),
    )
    connection.execute(
        "INSERT INTO tombstone_entry(tombstone_id, entity_kind, target_id, source_id, "
        "revision, reason_code, at_ms) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (t_id, entity_kind, target_id, source_id, rev, reason_code, at_ms),
    )
    return True


def _purge_learning_for_source(
    connection: sqlite3.Connection,
    source_id: str,
) -> tuple[int, bool]:
    rows = connection.execute(
        "SELECT id, stage FROM learning WHERE source_id = ?",
        (source_id,),
    ).fetchall()
    if not rows:
        return 0, False
    quarantine_required = any(
        any(marker in (stage or "").casefold() for marker in _TRAINING_STAGE_MARKERS)
        for _id, stage in rows
    )
    deleted = connection.execute(
        "DELETE FROM learning WHERE source_id = ?",
        (source_id,),
    ).rowcount
    return int(deleted), quarantine_required


def revoke_memory(
    connection: sqlite3.Connection,
    memory_id: str,
    *,
    reason_code: str,
    now_ms: int,
    offline_replicas_pending: int = 0,
) -> RevocationReport:
    memory_id = _require_id(memory_id, "memory_id")
    reason_code = _normalize_text(reason_code, "reason_code")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    offline_replicas_pending = _require_int(
        offline_replicas_pending, "offline_replicas_pending", min_value=0
    )

    with immediate_transaction(connection):
        mem = connection.execute(
            "SELECT source_id, status FROM memory WHERE id = ?",
            (memory_id,),
        ).fetchone()
        if mem is None:
            raise NotFoundError("memory not found")
        source_id, prev_status = mem

        # Step 1: Read-block first.
        fts_before = connection.execute(
            "SELECT COUNT(*) FROM memory_fts WHERE memory_id = ?",
            (memory_id,),
        ).fetchone()[0]
        connection.execute(
            "UPDATE memory_meta SET revoked_ms = COALESCE(revoked_ms, ?), updated_ms = ? "
            "WHERE memory_id = ? AND revoked_ms IS NULL",
            (now_ms, now_ms, memory_id),
        )
        withdrawn = 0
        if prev_status in ("candidate", "active", "disputed"):
            withdrawn = connection.execute(
                "UPDATE memory SET status = 'withdrawn' WHERE id = ?",
                (memory_id,),
            ).rowcount
        fts_deleted = connection.execute(
            "DELETE FROM memory_fts WHERE memory_id = ?",
            (memory_id,),
        ).rowcount
        fts_count = max(int(fts_before), int(fts_deleted))

        # Step 2: Immutable tombstone creation.
        wrote = _write_tombstone(
            connection,
            entity_kind="memory",
            target_id=memory_id,
            source_id=source_id,
            reason_code=reason_code,
            at_ms=now_ms,
        )
        tombstones_written = 1 if wrote else 0

        # Step 3: Verify FTS is completely cleared.
        fts_remaining = connection.execute(
            "SELECT COUNT(*) FROM memory_fts WHERE memory_id = ?",
            (memory_id,),
        ).fetchone()[0]
        if fts_remaining != 0:
            raise RestoreVerificationError("failed to purge memory from FTS index")

        # Step 4: Redacted audit entry (opaque IDs and counts only).
        log_id = str(uuid4())
        connection.execute(
            "INSERT INTO memory_revocation_log("
            "id, target_kind, target_id, reason_code, memories_withdrawn, fts_deleted, "
            "learning_deleted, tombstones_written, offline_replicas_pending, "
            "adapter_quarantine_required, at_ms) "
            "VALUES (?, 'memory', ?, ?, ?, ?, 0, ?, ?, 0, ?)",
            (
                log_id,
                memory_id,
                reason_code,
                int(withdrawn),
                fts_count,
                tombstones_written,
                offline_replicas_pending,
                now_ms,
            ),
        )
        return RevocationReport(
            log_id=log_id,
            target_kind="memory",
            target_id=memory_id,
            reason_code=reason_code,
            memories_withdrawn=int(withdrawn),
            fts_deleted=fts_count,
            learning_deleted=0,
            tombstones_written=tombstones_written,
            offline_replicas_pending=offline_replicas_pending,
            adapter_quarantine_required=False,
            at_ms=now_ms,
        )


def revoke_source(
    connection: sqlite3.Connection,
    source_id: str,
    *,
    reason_code: str,
    now_ms: int,
    offline_replicas_pending: int = 0,
) -> RevocationReport:
    source_id = _require_id(source_id, "source_id")
    reason_code = _normalize_text(reason_code, "reason_code")
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    offline_replicas_pending = _require_int(
        offline_replicas_pending, "offline_replicas_pending", min_value=0
    )

    with immediate_transaction(connection):
        src = connection.execute(
            "SELECT id FROM source WHERE id = ?",
            (source_id,),
        ).fetchone()
        if src is None:
            raise NotFoundError("source not found")

        child_rows = connection.execute(
            "SELECT id, status FROM memory WHERE source_id = ?",
            (source_id,),
        ).fetchall()
        child_ids = [r[0] for r in child_rows]
        active_children = sum(1 for _id, st in child_rows if st in ("candidate", "active", "disputed"))
        fts_before = 0
        if child_ids:
            ph = ",".join("?" for _ in child_ids)
            fts_before = connection.execute(
                f"SELECT COUNT(*) FROM memory_fts WHERE memory_id IN ({ph})",
                child_ids,
            ).fetchone()[0]

        # Step 1: Read-block first (trigger cascades withdrawal + FTS delete).
        connection.execute(
            "UPDATE source SET allow_store = 0, revoked_ms = COALESCE(revoked_ms, ?), "
            "updated_ms = ? WHERE id = ?",
            (now_ms, now_ms, source_id),
        )

        # Step 2: Immutable tombstones for source and every child memory.
        tombstones_written = 0
        if _write_tombstone(
            connection,
            entity_kind="source",
            target_id=source_id,
            source_id=source_id,
            reason_code=reason_code,
            at_ms=now_ms,
        ):
            tombstones_written += 1
        for child_id in child_ids:
            if _write_tombstone(
                connection,
                entity_kind="memory",
                target_id=child_id,
                source_id=source_id,
                reason_code=reason_code,
                at_ms=now_ms,
            ):
                tombstones_written += 1

        # Step 3: Purge derivatives (learning rows + explicit FTS scrub check).
        learning_deleted, adapter_quarantine = _purge_learning_for_source(connection, source_id)
        if child_ids:
            ph = ",".join("?" for _ in child_ids)
            fts_extra = connection.execute(
                f"DELETE FROM memory_fts WHERE memory_id IN ({ph})",
                child_ids,
            ).rowcount
            fts_remaining = connection.execute(
                f"SELECT COUNT(*) FROM memory_fts WHERE memory_id IN ({ph})",
                child_ids,
            ).fetchone()[0]
            if fts_remaining != 0:
                raise RestoreVerificationError("failed to purge child memories from FTS index")
        else:
            fts_extra = 0
        fts_count = max(int(fts_before), int(fts_extra))

        # Step 4: Redacted audit log.
        log_id = str(uuid4())
        connection.execute(
            "INSERT INTO memory_revocation_log("
            "id, target_kind, target_id, reason_code, memories_withdrawn, fts_deleted, "
            "learning_deleted, tombstones_written, offline_replicas_pending, "
            "adapter_quarantine_required, at_ms) "
            "VALUES (?, 'source', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                log_id,
                source_id,
                reason_code,
                active_children,
                fts_count,
                learning_deleted,
                tombstones_written,
                offline_replicas_pending,
                1 if adapter_quarantine else 0,
                now_ms,
            ),
        )
        return RevocationReport(
            log_id=log_id,
            target_kind="source",
            target_id=source_id,
            reason_code=reason_code,
            memories_withdrawn=active_children,
            fts_deleted=fts_count,
            learning_deleted=learning_deleted,
            tombstones_written=tombstones_written,
            offline_replicas_pending=offline_replicas_pending,
            adapter_quarantine_required=adapter_quarantine,
            at_ms=now_ms,
        )


def purge_expired(connection: sqlite3.Connection, *, now_ms: int) -> int:
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    with immediate_transaction(connection):
        rows = connection.execute(
            "SELECT m.id FROM memory AS m "
            "JOIN source AS s ON s.id = m.source_id "
            "WHERE m.status IN ('candidate', 'active', 'disputed') "
            "AND ((m.expires_ms IS NOT NULL AND m.expires_ms <= ?) "
            "     OR (s.expires_ms IS NOT NULL AND s.expires_ms <= ?))",
            (now_ms, now_ms),
        ).fetchall()
        for (mem_id,) in rows:
            connection.execute(
                "UPDATE memory SET status = 'expired' WHERE id = ?",
                (mem_id,),
            )
            connection.execute(
                "DELETE FROM memory_fts WHERE memory_id = ?",
                (mem_id,),
            )
        return len(rows)


def export_tombstones(connection: sqlite3.Connection) -> list[TombstoneRecord]:
    rows = connection.execute(
        "SELECT tombstone_id, entity_kind, target_id, source_id, revision, reason_code, at_ms "
        "FROM tombstone_entry ORDER BY revision ASC, tombstone_id ASC"
    ).fetchall()
    return [
        TombstoneRecord(
            tombstone_id=r[0],
            entity_kind=r[1],
            target_id=r[2],
            source_id=r[3],
            revision=r[4],
            reason_code=r[5],
            at_ms=r[6],
        )
        for r in rows
    ]


def mark_restored_quarantined(connection: sqlite3.Connection) -> None:
    with immediate_transaction(connection):
        connection.execute(
            "UPDATE memory_restore_state SET state = 'quarantined' WHERE id = 1"
        )


def replay_tombstones(
    connection: sqlite3.Connection,
    records: list[TombstoneRecord] | tuple[TombstoneRecord, ...],
    *,
    now_ms: int,
) -> ReplayReport:
    now_ms = _require_int(now_ms, "now_ms", min_value=0)
    applied = 0
    sources_revoked = 0
    memories_withdrawn = 0
    fts_deleted = 0
    learning_deleted = 0
    max_revision = 0

    # Commit fail-closed quarantine BEFORE the replay transaction so any error
    # during replay leaves the store quarantined rather than rolled back to 'ready'.
    with immediate_transaction(connection):
        connection.execute(
            "UPDATE memory_restore_state SET state = 'quarantined' WHERE id = 1"
        )

    with immediate_transaction(connection):
        ordered = sorted(records, key=lambda r: (r.revision, r.tombstone_id))
        for rec in ordered:
            if rec.entity_kind not in ("source", "memory"):
                raise RestoreVerificationError(f"invalid tombstone entity_kind: {rec.entity_kind!r}")
            max_revision = max(max_revision, _require_int(rec.revision, "revision", min_value=1))
            t_id = _require_id(rec.tombstone_id, "tombstone_id")
            target_id = _require_id(rec.target_id, "target_id")
            source_id = None if rec.source_id is None else _require_id(rec.source_id, "source_id")
            reason_code = _normalize_text(rec.reason_code, "reason_code")
            at_ms = _require_int(rec.at_ms, "at_ms", min_value=0)

            existing = connection.execute(
                "SELECT entity_kind, target_id FROM tombstone_entry WHERE tombstone_id = ?",
                (t_id,),
            ).fetchone()
            if existing is not None:
                if existing != (rec.entity_kind, target_id):
                    raise RestoreVerificationError("tombstone_id collision with different target")
            else:
                if rec.entity_kind == "source":
                    src_exists = connection.execute(
                        "SELECT allow_store, revoked_ms FROM source WHERE id = ?",
                        (target_id,),
                    ).fetchone()
                    if src_exists is not None and (src_exists[0] != 0 or src_exists[1] is None):
                        sources_revoked += 1
                    child_active = connection.execute(
                        "SELECT COUNT(*) FROM memory WHERE source_id = ? "
                        "AND status IN ('candidate', 'active', 'disputed')",
                        (target_id,),
                    ).fetchone()[0]
                    memories_withdrawn += int(child_active)
                else:
                    mem_exists = connection.execute(
                        "SELECT status FROM memory WHERE id = ?",
                        (target_id,),
                    ).fetchone()
                    if mem_exists is not None and mem_exists[0] in ("candidate", "active", "disputed"):
                        memories_withdrawn += 1

                # Avoid collision on revision PK if local snapshot already has a different tombstone at that revision.
                rev_taken = connection.execute(
                    "SELECT 1 FROM tombstone WHERE revision = ?",
                    (rec.revision,),
                ).fetchone()
                effective_rev = _next_revision(connection) if rev_taken is not None else rec.revision
                wrote = _write_tombstone(
                    connection,
                    entity_kind=rec.entity_kind,
                    target_id=target_id,
                    source_id=source_id,
                    reason_code=reason_code,
                    at_ms=at_ms,
                    tombstone_id=t_id,
                    revision=effective_rev,
                )
                if wrote:
                    applied += 1

            # Always enforce derivative purge even if tombstone already existed in snapshot.
            if rec.entity_kind == "source":
                deleted, _quarantine = _purge_learning_for_source(connection, target_id)
                learning_deleted += deleted

        # Scrub any orphaned/rogue FTS rows not tied to a live, authorized, non-tombstoned memory.
        fts_deleted = connection.execute(
            "DELETE FROM memory_fts WHERE NOT EXISTS ("
            "    SELECT 1 FROM memory AS m "
            "    JOIN memory_meta AS mm ON mm.memory_id = m.id "
            "    JOIN source AS s ON s.id = m.source_id "
            "    WHERE m.id = memory_fts.memory_id "
            "      AND m.status IN ('candidate', 'active', 'disputed') "
            "      AND mm.revoked_ms IS NULL "
            "      AND s.allow_store = 1 "
            "      AND s.revoked_ms IS NULL "
            "      AND NOT EXISTS ("
            "          SELECT 1 FROM tombstone_entry AS te "
            "          WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
            "             OR (te.entity_kind = 'source' AND te.target_id = m.source_id)"
            "      )"
            ")"
        ).rowcount

        # Verify zero resurrected rows across memory, FTS, and learning.
        resurrected_mem = connection.execute(
            "SELECT COUNT(*) FROM memory AS m "
            "WHERE m.status IN ('candidate', 'active', 'disputed') "
            "AND EXISTS ("
            "    SELECT 1 FROM tombstone_entry AS te "
            "    WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
            "       OR (te.entity_kind = 'source' AND te.target_id = m.source_id)"
            ")"
        ).fetchone()[0]
        resurrected_fts = connection.execute(
            "SELECT COUNT(*) FROM memory_fts AS f "
            "WHERE NOT EXISTS ("
            "    SELECT 1 FROM memory AS m "
            "    JOIN memory_meta AS mm ON mm.memory_id = m.id "
            "    JOIN source AS s ON s.id = m.source_id "
            "    WHERE m.id = f.memory_id "
            "      AND m.status IN ('candidate', 'active', 'disputed') "
            "      AND mm.revoked_ms IS NULL "
            "      AND s.allow_store = 1 "
            "      AND s.revoked_ms IS NULL"
            ") OR EXISTS ("
            "    SELECT 1 FROM tombstone_entry AS te "
            "    JOIN memory AS m ON m.id = f.memory_id "
            "    WHERE (te.entity_kind = 'memory' AND te.target_id = m.id) "
            "       OR (te.entity_kind = 'source' AND te.target_id = m.source_id)"
            ")"
        ).fetchone()[0]
        resurrected_learning = connection.execute(
            "SELECT COUNT(*) FROM learning AS l "
            "WHERE EXISTS ("
            "    SELECT 1 FROM tombstone_entry AS te "
            "    WHERE te.entity_kind = 'source' AND te.target_id = l.source_id"
            ")"
        ).fetchone()[0]

        if resurrected_mem != 0 or resurrected_fts != 0 or resurrected_learning != 0:
            raise RestoreVerificationError(
                f"restore verification failed: mem={resurrected_mem}, "
                f"fts={resurrected_fts}, learning={resurrected_learning}"
            )

        current_max = connection.execute(
            "SELECT COALESCE(MAX(revision), 0) FROM tombstone_entry"
        ).fetchone()[0]
        final_rev = max(int(current_max), max_revision)
        connection.execute(
            "UPDATE memory_restore_state "
            "SET state = 'ready', last_replay_revision = ?, replayed_ms = ? "
            "WHERE id = 1",
            (final_rev, now_ms),
        )
        return ReplayReport(
            applied_tombstones=applied,
            sources_revoked=sources_revoked,
            memories_withdrawn=memories_withdrawn,
            fts_deleted=int(fts_deleted),
            learning_deleted=learning_deleted,
            last_replay_revision=final_rev,
            state="ready",
        )
