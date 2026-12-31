"""Local SQLite online backup and verified restore with mandatory tombstone replay.

WARNING: Stdlib SQLite snapshots produced by this module are UNENCRYPTED at rest.
Use synthetic fixtures only until SQLCipher and OS-protected key integration are
complete. Never place personal or production databases in unencrypted snapshot
directories.
"""

from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any
from uuid import uuid4

from brain.memory import (
    ReplayReport,
    TombstoneRecord,
    configure_memory_connection,
    export_tombstones,
    mark_restored_quarantined,
    replay_tombstones,
)

MANIFEST_SCHEMA_VERSION = 1
_CHUNK_SIZE = 1024 * 1024
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_MIGRATION_VERSION_RE = re.compile(r"^[0-9]{4}$")
_MANIFEST_KEYS = frozenset(
    {
        "schema_version",
        "snapshot_name",
        "sha256",
        "byte_size",
        "created_ms",
        "schema_migrations",
        "tombstone_count",
        "tombstone_digest",
        "encrypted",
    }
)


class BackupRestoreError(Exception):
    """Base error for backup and restore failures."""


class UnsafePathError(BackupRestoreError):
    """Raised when a path violates traversal, symlink, or basename checks."""


class ManifestValidationError(BackupRestoreError):
    """Raised when a snapshot manifest is malformed or fails schema validation."""


class SnapshotIntegrityError(BackupRestoreError):
    """Raised when snapshot checksum, integrity, schema, or restore checks fail."""


@dataclass(frozen=True, slots=True)
class SnapshotManifest:
    schema_version: int
    snapshot_name: str
    sha256: str
    byte_size: int
    created_ms: int
    schema_migrations: dict[str, str]
    tombstone_count: int
    tombstone_digest: str
    encrypted: bool = False
    manifest_path: Path | None = None
    snapshot_path: Path | None = None

    def to_manifest_dict(self) -> dict[str, Any]:
        """Serialize only redacted metadata; omit local absolute paths."""
        return {
            "schema_version": self.schema_version,
            "snapshot_name": self.snapshot_name,
            "sha256": self.sha256,
            "byte_size": self.byte_size,
            "created_ms": self.created_ms,
            "schema_migrations": dict(sorted(self.schema_migrations.items())),
            "tombstone_count": self.tombstone_count,
            "tombstone_digest": self.tombstone_digest,
            "encrypted": self.encrypted,
        }


@dataclass(frozen=True, slots=True)
class RestoreReport:
    snapshot_sha256: str
    byte_size: int
    integrity_check: str
    schema_migrations: dict[str, str]
    memory_restore_state: str
    replay: ReplayReport
    restored_ms: int


def _require_non_negative_int(value: object, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a strict non-negative int")
    return value


def _validate_path(path: object, field: str) -> Path:
    if not isinstance(path, Path):
        raise UnsafePathError(f"{field} must be a pathlib.Path")
    raw = str(path)
    if not raw or "\x00" in raw:
        raise UnsafePathError(f"{field} must be a non-empty path without NUL bytes")
    if ".." in path.parts:
        raise UnsafePathError(f"{field} must not contain path traversal segments ('..')")
    return path


def _validate_plain_filename(name: object, field: str) -> str:
    if type(name) is not str or not name or "\x00" in name:
        raise ManifestValidationError(f"{field} must be a non-empty string")
    if name in (".", "..") or "/" in name or "\\" in name or Path(name).name != name:
        raise UnsafePathError(f"{field} must be a plain filename without path separators")
    return name


def _validate_hex64(value: object, field: str) -> str:
    if type(value) is not str or not _HEX64_RE.fullmatch(value):
        raise ManifestValidationError(f"{field} must be a 64-char lowercase hex SHA-256")
    return value


def _validate_migrations_map(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ManifestValidationError("schema_migrations must be an object")
    out: dict[str, str] = {}
    for version, digest in value.items():
        if type(version) is not str or not _MIGRATION_VERSION_RE.fullmatch(version):
            raise ManifestValidationError(f"invalid schema migration version: {version!r}")
        out[version] = _validate_hex64(digest, f"schema_migrations[{version}]")
    return dict(sorted(out.items()))


def _open_exclusive_private(path: Path):
    """Create a new file exclusively with 0o600 permissions before writing bytes."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(str(path), flags, 0o600)
    try:
        return os.fdopen(fd, "wb")
    except Exception:
        os.close(fd)
        path.unlink(missing_ok=True)
        raise


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _compute_tombstone_digest(records: Sequence[TombstoneRecord]) -> str:
    canonical = [
        {
            "at_ms": rec.at_ms,
            "entity_kind": rec.entity_kind,
            "reason_code": rec.reason_code,
            "revision": rec.revision,
            "source_id": rec.source_id,
            "target_id": rec.target_id,
            "tombstone_id": rec.tombstone_id,
        }
        for rec in sorted(records, key=lambda r: (r.revision, r.tombstone_id))
    ]
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _read_schema_migrations(connection: sqlite3.Connection) -> dict[str, str]:
    try:
        rows = connection.execute(
            "SELECT version, sha256 FROM schema_migration ORDER BY version ASC"
        ).fetchall()
    except sqlite3.Error as exc:
        raise SnapshotIntegrityError("schema_migration table missing or unreadable") from exc
    return _validate_migrations_map({str(version): str(digest) for version, digest in rows})


def _check_integrity(connection: sqlite3.Connection) -> str:
    try:
        rows = connection.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.Error as exc:
        raise SnapshotIntegrityError("SQLite integrity_check failed to execute") from exc
    if rows != [("ok",)]:
        raise SnapshotIntegrityError(f"SQLite integrity_check failed: {rows!r}")
    return "ok"


def _load_manifest(manifest_path: Path) -> SnapshotManifest:
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise UnsafePathError("manifest_path must be an existing regular file")
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestValidationError("manifest is not valid UTF-8 JSON") from exc

    if not isinstance(raw, dict):
        raise ManifestValidationError("manifest root must be a JSON object")
    if set(raw.keys()) != _MANIFEST_KEYS:
        raise ManifestValidationError("manifest keys do not match expected schema")

    schema_version = raw["schema_version"]
    if type(schema_version) is not int or schema_version != MANIFEST_SCHEMA_VERSION:
        raise ManifestValidationError(f"unsupported manifest schema_version: {schema_version!r}")

    encrypted = raw["encrypted"]
    if type(encrypted) is not bool:
        raise ManifestValidationError("manifest encrypted flag must be a bool")

    return SnapshotManifest(
        schema_version=schema_version,
        snapshot_name=_validate_plain_filename(raw["snapshot_name"], "snapshot_name"),
        sha256=_validate_hex64(raw["sha256"], "sha256"),
        byte_size=_require_non_negative_int(raw["byte_size"], "byte_size"),
        created_ms=_require_non_negative_int(raw["created_ms"], "created_ms"),
        schema_migrations=_validate_migrations_map(raw["schema_migrations"]),
        tombstone_count=_require_non_negative_int(raw["tombstone_count"], "tombstone_count"),
        tombstone_digest=_validate_hex64(raw["tombstone_digest"], "tombstone_digest"),
        encrypted=encrypted,
    )


def _best_effort_quarantine(connection: sqlite3.Connection) -> None:
    try:
        if connection.in_transaction:
            connection.rollback()
        mark_restored_quarantined(connection)
    except Exception:
        pass


def create_snapshot(src_db: Path, dst_dir: Path, *, now_ms: int) -> SnapshotManifest:
    """Create a consistent unencrypted SQLite snapshot and redacted JSON manifest.

    Uses the SQLite Online Backup API (``src_conn.backup(dst_conn)``). Never
    overwrites an existing snapshot or manifest file.
    """
    src_db = _validate_path(src_db, "src_db")
    dst_dir = _validate_path(dst_dir, "dst_dir")
    now_ms = _require_non_negative_int(now_ms, "now_ms")

    if src_db.is_symlink() or not src_db.is_file():
        raise UnsafePathError("src_db must be an existing regular file")
    if dst_dir.is_symlink():
        raise UnsafePathError("dst_dir must not be a symlink")
    if dst_dir.exists() and not dst_dir.is_dir():
        raise UnsafePathError("dst_dir must be a directory")
    dst_dir.mkdir(parents=True, exist_ok=True)

    snapshot_name = f"snapshot-{now_ms}-{uuid4().hex[:12]}.sqlite3"
    snapshot_path = dst_dir / snapshot_name
    manifest_path = dst_dir / f"{snapshot_name}.manifest.json"

    if snapshot_path.exists() or snapshot_path.is_symlink():
        raise FileExistsError(f"refusing to overwrite existing snapshot: {snapshot_path.name}")
    if manifest_path.exists() or manifest_path.is_symlink():
        raise FileExistsError(f"refusing to overwrite existing manifest: {manifest_path.name}")

    # Exclusively reserve the snapshot file with 0o600 before opening it with SQLite.
    with _open_exclusive_private(snapshot_path):
        pass

    manifest_created = False
    try:
        src_uri = f"{src_db.resolve().as_uri()}?mode=ro"
        src_conn = sqlite3.connect(src_uri, uri=True)
        dst_conn = sqlite3.connect(str(snapshot_path))
        try:
            configure_memory_connection(dst_conn)
            src_conn.backup(dst_conn)
            _check_integrity(dst_conn)
            schema_migrations = _read_schema_migrations(dst_conn)
            tombstones = export_tombstones(dst_conn)
            tombstone_digest = _compute_tombstone_digest(tombstones)
        finally:
            dst_conn.close()
            src_conn.close()

        if os.name == "posix":
            os.chmod(snapshot_path, 0o600)

        sha256, byte_size = _hash_file(snapshot_path)
        manifest = SnapshotManifest(
            schema_version=MANIFEST_SCHEMA_VERSION,
            snapshot_name=snapshot_name,
            sha256=sha256,
            byte_size=byte_size,
            created_ms=now_ms,
            schema_migrations=schema_migrations,
            tombstone_count=len(tombstones),
            tombstone_digest=tombstone_digest,
            encrypted=False,
            manifest_path=manifest_path,
            snapshot_path=snapshot_path,
        )

        payload = json.dumps(
            manifest.to_manifest_dict(),
            indent=2,
            sort_keys=True,
        ).encode("utf-8") + b"\n"
        with _open_exclusive_private(manifest_path) as handle:
            manifest_created = True
            handle.write(payload)

        return manifest
    except Exception:
        if manifest_created:
            manifest_path.unlink(missing_ok=True)
        snapshot_path.unlink(missing_ok=True)
        raise


def verify_and_restore(
    snapshot_path: Path,
    manifest_path: Path,
    restore_target: Path,
    external_tombstones: Sequence[TombstoneRecord],
    *,
    now_ms: int,
) -> RestoreReport:
    """Verify snapshot checksum and manifest, restore to a new path, and replay tombstones.

    Fails closed:
    - Refuses to overwrite an existing ``restore_target``.
    - Verifies SHA-256 and byte size BEFORE creating ``restore_target``.
    - Quarantines the restored database before integrity, schema, and tombstone checks.
    - Any post-copy failure leaves ``restore_target`` quarantined and raises an error.
    """
    snapshot_path = _validate_path(snapshot_path, "snapshot_path")
    manifest_path = _validate_path(manifest_path, "manifest_path")
    restore_target = _validate_path(restore_target, "restore_target")
    now_ms = _require_non_negative_int(now_ms, "now_ms")

    if restore_target.exists() or restore_target.is_symlink():
        raise FileExistsError(f"refusing to overwrite existing restore_target: {restore_target.name}")
    if restore_target.parent.is_symlink():
        raise UnsafePathError("restore_target parent must not be a symlink")

    manifest = _load_manifest(manifest_path)
    if manifest.encrypted:
        raise SnapshotIntegrityError(
            "encrypted snapshots cannot be restored through the unencrypted stdlib path"
        )

    if snapshot_path.is_symlink() or not snapshot_path.is_file():
        raise UnsafePathError("snapshot_path must be an existing regular file")
    if snapshot_path.name != manifest.snapshot_name:
        raise SnapshotIntegrityError("snapshot filename does not match manifest snapshot_name")

    actual_sha256, actual_size = _hash_file(snapshot_path)
    if actual_size != manifest.byte_size or not hmac.compare_digest(actual_sha256, manifest.sha256):
        raise SnapshotIntegrityError("snapshot checksum or byte size does not match manifest")

    restore_target.parent.mkdir(parents=True, exist_ok=True)
    copy_digest = hashlib.sha256()
    copy_size = 0
    try:
        with snapshot_path.open("rb") as src, _open_exclusive_private(restore_target) as dst:
            while chunk := src.read(_CHUNK_SIZE):
                dst.write(chunk)
                copy_digest.update(chunk)
                copy_size += len(chunk)
    except FileExistsError:
        raise
    except Exception:
        restore_target.unlink(missing_ok=True)
        raise

    if copy_size != manifest.byte_size or not hmac.compare_digest(copy_digest.hexdigest(), manifest.sha256):
        restore_target.unlink(missing_ok=True)
        raise SnapshotIntegrityError("snapshot changed during copy; restore aborted")

    if os.name == "posix":
        os.chmod(restore_target, 0o600)

    conn = sqlite3.connect(str(restore_target))
    try:
        configure_memory_connection(conn)
        try:
            mark_restored_quarantined(conn)
        except sqlite3.Error as exc:
            raise SnapshotIntegrityError("failed to quarantine restored database") from exc

        integrity = _check_integrity(conn)
        actual_migrations = _read_schema_migrations(conn)
        if actual_migrations != manifest.schema_migrations:
            raise SnapshotIntegrityError("restored schema_migration versions do not match manifest")

        internal_tombstones = export_tombstones(conn)
        if len(internal_tombstones) != manifest.tombstone_count or not hmac.compare_digest(
            _compute_tombstone_digest(internal_tombstones), manifest.tombstone_digest
        ):
            raise SnapshotIntegrityError("restored tombstone ledger does not match manifest")

        replay = replay_tombstones(conn, tuple(external_tombstones), now_ms=now_ms)
        state_row = conn.execute(
            "SELECT state FROM memory_restore_state WHERE id = 1"
        ).fetchone()
        state = "" if state_row is None else str(state_row[0])
        if state != "ready":
            raise SnapshotIntegrityError(f"restored database did not reach ready state: {state!r}")

        post_integrity = _check_integrity(conn)
        if post_integrity != "ok":
            raise SnapshotIntegrityError("post-replay SQLite integrity_check failed")

        return RestoreReport(
            snapshot_sha256=actual_sha256,
            byte_size=actual_size,
            integrity_check=integrity,
            schema_migrations=actual_migrations,
            memory_restore_state=state,
            replay=replay,
            restored_ms=now_ms,
        )
    except Exception:
        _best_effort_quarantine(conn)
        raise
    finally:
        conn.close()


MAX_ENCRYPTED_SNAPSHOT_BYTES = 256 * 1024 * 1024  # 256 MiB cap before reading into RAM


def _snapshot_aad(snapshot_name: str, created_ms: int) -> bytes:
    return json.dumps(
        ["mikasa-snapshot-v1", snapshot_name, created_ms],
        separators=(",", ":"),
    ).encode("utf-8")


def create_encrypted_snapshot(
    src_db: Path,
    dst_dir: Path,
    key: bytes,
    *,
    now_ms: int,
    max_snapshot_bytes: int = MAX_ENCRYPTED_SNAPSHOT_BYTES,
) -> SnapshotManifest:
    """Create an AES-256-GCM encrypted SQLite snapshot and redacted manifest.

    Validates key and crypto availability up front, stages the temporary
    plaintext snapshot inside a private local ``TemporaryDirectory`` (never in
    ``dst_dir``), writes only ``.enc`` and ``.enc.manifest.json`` to ``dst_dir``.
    """
    import tempfile
    from brain.crypto_vault import KEY_LEN, BackendUnavailableError, encrypt_bytes, has_cryptography

    if type(key) is not bytes or len(key) != KEY_LEN:
        raise ValueError(f"key must be exactly {KEY_LEN} bytes")
    if not has_cryptography():
        raise BackendUnavailableError("cryptography package is required for encrypted snapshots")
    dst_dir = _validate_path(dst_dir, "dst_dir")
    if dst_dir.is_symlink():
        raise UnsafePathError("dst_dir must not be a symlink")
    dst_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mikasa-stage-") as stage_str:
        stage_dir = Path(stage_str)
        if os.name == "posix":
            os.chmod(stage_dir, 0o700)
        plain_manifest = create_snapshot(src_db, stage_dir, now_ms=now_ms)
        assert plain_manifest.snapshot_path is not None
        if plain_manifest.byte_size > max_snapshot_bytes:
            raise SnapshotIntegrityError("snapshot exceeds max_snapshot_bytes")
        enc_name = f"{plain_manifest.snapshot_name}.enc"
        enc_path = dst_dir / enc_name
        enc_manifest_path = dst_dir / f"{enc_name}.manifest.json"
        aad = _snapshot_aad(enc_name, now_ms)
        enc_created = False
        try:
            plaintext = plain_manifest.snapshot_path.read_bytes()
            ciphertext = encrypt_bytes(plaintext, key, aad=aad)
            with _open_exclusive_private(enc_path) as handle:
                enc_created = True
                handle.write(ciphertext)
            enc_sha256, enc_size = _hash_file(enc_path)
            enc_manifest = SnapshotManifest(
                schema_version=MANIFEST_SCHEMA_VERSION,
                snapshot_name=enc_name,
                sha256=enc_sha256,
                byte_size=enc_size,
                created_ms=now_ms,
                schema_migrations=plain_manifest.schema_migrations,
                tombstone_count=plain_manifest.tombstone_count,
                tombstone_digest=plain_manifest.tombstone_digest,
                encrypted=True,
                manifest_path=enc_manifest_path,
                snapshot_path=enc_path,
            )
            payload = json.dumps(
                enc_manifest.to_manifest_dict(), indent=2, sort_keys=True
            ).encode("utf-8") + b"\n"
            with _open_exclusive_private(enc_manifest_path) as handle:
                handle.write(payload)
            return enc_manifest
        except Exception:
            if enc_created:
                enc_path.unlink(missing_ok=True)
            enc_manifest_path.unlink(missing_ok=True)
            raise


def verify_and_restore_encrypted(
    snapshot_path: Path,
    manifest_path: Path,
    restore_target: Path,
    external_tombstones: Sequence[TombstoneRecord],
    key: bytes,
    *,
    now_ms: int,
    max_snapshot_bytes: int = MAX_ENCRYPTED_SNAPSHOT_BYTES,
) -> RestoreReport:
    """Verify, decrypt (AES-256-GCM), quarantine, verify integrity/tombstones, and restore."""
    from brain.crypto_vault import KEY_LEN, decrypt_bytes

    if type(key) is not bytes or len(key) != KEY_LEN:
        raise ValueError(f"key must be exactly {KEY_LEN} bytes")

    snapshot_path = _validate_path(snapshot_path, "snapshot_path")
    manifest_path = _validate_path(manifest_path, "manifest_path")
    restore_target = _validate_path(restore_target, "restore_target")
    now_ms = _require_non_negative_int(now_ms, "now_ms")

    if restore_target.exists() or restore_target.is_symlink():
        raise FileExistsError(f"refusing to overwrite existing restore_target: {restore_target.name}")
    if restore_target.parent.is_symlink():
        raise UnsafePathError("restore_target parent must not be a symlink")

    manifest = _load_manifest(manifest_path)
    if not manifest.encrypted:
        raise SnapshotIntegrityError("expected an encrypted snapshot manifest")
    if manifest.byte_size > max_snapshot_bytes:
        raise SnapshotIntegrityError("encrypted snapshot exceeds max_snapshot_bytes")
    if snapshot_path.is_symlink() or not snapshot_path.is_file():
        raise UnsafePathError("snapshot_path must be an existing regular file")
    if snapshot_path.name != manifest.snapshot_name:
        raise SnapshotIntegrityError("snapshot filename does not match manifest snapshot_name")

    actual_sha256, actual_size = _hash_file(snapshot_path)
    if actual_size != manifest.byte_size or not hmac.compare_digest(actual_sha256, manifest.sha256):
        raise SnapshotIntegrityError("encrypted snapshot checksum or size mismatch")

    ciphertext = snapshot_path.read_bytes()
    plaintext = decrypt_bytes(ciphertext, key, aad=_snapshot_aad(manifest.snapshot_name, manifest.created_ms))

    restore_target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with _open_exclusive_private(restore_target) as dst:
            dst.write(plaintext)
    except Exception:
        restore_target.unlink(missing_ok=True)
        raise

    conn = sqlite3.connect(str(restore_target))
    quarantined = False
    try:
        configure_memory_connection(conn)
        mark_restored_quarantined(conn)
        quarantined = True
        integrity = _check_integrity(conn)
        actual_migrations = _read_schema_migrations(conn)
        if actual_migrations != manifest.schema_migrations:
            raise SnapshotIntegrityError("restored schema_migration versions do not match manifest")
        internal_tombstones = export_tombstones(conn)
        if len(internal_tombstones) != manifest.tombstone_count or not hmac.compare_digest(
            _compute_tombstone_digest(internal_tombstones), manifest.tombstone_digest
        ):
            raise SnapshotIntegrityError("restored tombstone ledger does not match manifest")
        replay = replay_tombstones(conn, tuple(external_tombstones), now_ms=now_ms)
        state_row = conn.execute("SELECT state FROM memory_restore_state WHERE id = 1").fetchone()
        state = "" if state_row is None else str(state_row[0])
        if state != "ready":
            raise SnapshotIntegrityError(f"restored database did not reach ready state: {state!r}")
        if _check_integrity(conn) != "ok":
            raise SnapshotIntegrityError("post-replay SQLite integrity_check failed")
        return RestoreReport(
            snapshot_sha256=actual_sha256,
            byte_size=actual_size,
            integrity_check=integrity,
            schema_migrations=actual_migrations,
            memory_restore_state=state,
            replay=replay,
            restored_ms=now_ms,
        )
    except Exception:
        if quarantined:
            _best_effort_quarantine(conn)
        else:
            conn.close()
            restore_target.unlink(missing_ok=True)
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass
