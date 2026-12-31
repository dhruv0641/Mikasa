import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from brain.memory import (
    TombstoneRecord,
    configure_memory_connection,
    export_tombstones,
    get_memory,
    register_source,
    revoke_memory,
    search_memory,
    write_memory,
)
from brain.storage import apply_migrations
from ops.backup_restore import (
    MANIFEST_SCHEMA_VERSION,
    ManifestValidationError,
    SnapshotIntegrityError,
    UnsafePathError,
    create_snapshot,
    verify_and_restore,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / "reference" / "kit" / "contracts" / "schema.sql"
MIGRATIONS_DIR = ROOT / "migrations"


def _seed_db(db_path: Path, *, now_ms: int) -> tuple[str, str]:
    conn = sqlite3.connect(str(db_path))
    try:
        configure_memory_connection(conn)
        conn.executescript(SCHEMA_SQL.read_text(encoding="utf-8"))
        apply_migrations(conn, MIGRATIONS_DIR)
        register_source(
            conn,
            source_id="src-synthetic-1",
            observed_ms=now_ms,
            allow_store=True,
            scope="private",
            purpose="memory",
        )
        kept = write_memory(
            conn,
            source_id="src-synthetic-1",
            kind="semantic",
            subject_ref="user:synthetic",
            predicate="favorite_beverage",
            value="masala chai",
            display_text="Synthetic marker prefers masala chai",
            now_ms=now_ms,
            memory_id="mem-keep-1",
            confidence="confirmed",
        )
        doomed = write_memory(
            conn,
            source_id="src-synthetic-1",
            kind="semantic",
            subject_ref="user:synthetic",
            predicate="secret_marker",
            value="canary-token-delete-me",
            display_text="Synthetic canary marker delete-me-after-snapshot",
            now_ms=now_ms,
            memory_id="mem-delete-1",
            confidence="confirmed",
        )
        return kept.record.id, doomed.record.id
    finally:
        conn.close()


class BackupRestoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 1_800_000_000_000
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.base = Path(self.tmpdir.name)
        self.src_db = self.base / "live.sqlite3"
        self.snap_dir = self.base / "snapshots"
        self.kept_id, self.deleted_id = _seed_db(self.src_db, now_ms=self.now)

    def test_roundtrip_restore_replays_tombstones_and_blocks_resurrection(self) -> None:
        manifest = create_snapshot(self.src_db, self.snap_dir, now_ms=self.now + 10)
        self.assertIsNotNone(manifest.snapshot_path)
        self.assertIsNotNone(manifest.manifest_path)
        self.assertFalse(manifest.encrypted)
        self.assertEqual(manifest.schema_version, MANIFEST_SCHEMA_VERSION)
        self.assertIn("0006", manifest.schema_migrations)
        self.assertEqual(manifest.tombstone_count, 0)

        # Manifest must not contain raw personal/synthetic memory text or absolute paths.
        manifest_text = manifest.manifest_path.read_text(encoding="utf-8")
        self.assertNotIn("canary-token-delete-me", manifest_text)
        self.assertNotIn("masala chai", manifest_text)
        self.assertNotIn(str(self.base), manifest_text)

        # Delete memory AFTER snapshot and export tombstones.
        conn = sqlite3.connect(str(self.src_db))
        try:
            configure_memory_connection(conn)
            revoke_memory(
                conn,
                self.deleted_id,
                reason_code="user_delete",
                now_ms=self.now + 20,
            )
            tombstones = export_tombstones(conn)
        finally:
            conn.close()
        self.assertEqual(len(tombstones), 1)

        restore_target = self.base / "restored" / "mikasa.sqlite3"
        report = verify_and_restore(
            manifest.snapshot_path,
            manifest.manifest_path,
            restore_target,
            tombstones,
            now_ms=self.now + 30,
        )
        self.assertEqual(report.integrity_check, "ok")
        self.assertEqual(report.memory_restore_state, "ready")
        self.assertEqual(report.snapshot_sha256, manifest.sha256)
        self.assertEqual(report.schema_migrations, manifest.schema_migrations)
        self.assertEqual(report.replay.applied_tombstones, 1)
        self.assertEqual(report.replay.memories_withdrawn, 1)

        rconn = sqlite3.connect(str(restore_target))
        try:
            configure_memory_connection(rconn)
            self.assertEqual(rconn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(
                rconn.execute("SELECT state FROM memory_restore_state WHERE id = 1").fetchone()[0],
                "ready",
            )
            self.assertIsNotNone(get_memory(rconn, self.kept_id, now_ms=self.now + 40))
            self.assertIsNone(get_memory(rconn, self.deleted_id, now_ms=self.now + 40))
            self.assertEqual(
                search_memory(rconn, "canary", now_ms=self.now + 40),
                [],
            )
            fts_deleted = rconn.execute(
                "SELECT COUNT(*) FROM memory_fts WHERE memory_id = ?",
                (self.deleted_id,),
            ).fetchone()[0]
            self.assertEqual(fts_deleted, 0)
        finally:
            rconn.close()

    def test_tampered_snapshot_aborts_before_creating_restore_target(self) -> None:
        manifest = create_snapshot(self.src_db, self.snap_dir, now_ms=self.now + 10)
        tampered = self.base / manifest.snapshot_name
        data = bytearray(manifest.snapshot_path.read_bytes())
        data[len(data) // 2] ^= 0xFF
        tampered.write_bytes(bytes(data))

        restore_target = self.base / "must-not-exist.sqlite3"
        with self.assertRaises(SnapshotIntegrityError):
            verify_and_restore(
                tampered,
                manifest.manifest_path,
                restore_target,
                [],
                now_ms=self.now + 20,
            )
        self.assertFalse(restore_target.exists())

    def test_refuses_to_overwrite_existing_restore_target(self) -> None:
        manifest = create_snapshot(self.src_db, self.snap_dir, now_ms=self.now + 10)
        restore_target = self.base / "existing.sqlite3"
        restore_target.write_bytes(b"original-sentinel-bytes")

        with self.assertRaises(FileExistsError):
            verify_and_restore(
                manifest.snapshot_path,
                manifest.manifest_path,
                restore_target,
                [],
                now_ms=self.now + 20,
            )
        self.assertEqual(restore_target.read_bytes(), b"original-sentinel-bytes")

    def test_rejects_path_traversal_and_invalid_manifest(self) -> None:
        manifest = create_snapshot(self.src_db, self.snap_dir, now_ms=self.now + 10)

        with self.assertRaises(UnsafePathError):
            create_snapshot(self.src_db, self.snap_dir / ".." / "escape", now_ms=self.now + 11)

        with self.assertRaises(UnsafePathError):
            verify_and_restore(
                manifest.snapshot_path,
                manifest.manifest_path,
                self.base / ".." / "escape.sqlite3",
                [],
                now_ms=self.now + 12,
            )

        bad_name_manifest = self.base / "bad_name.manifest.json"
        payload = json.loads(manifest.manifest_path.read_text(encoding="utf-8"))
        payload["snapshot_name"] = "../evil.sqlite3"
        bad_name_manifest.write_text(json.dumps(payload), encoding="utf-8")
        restore_target = self.base / "never-created.sqlite3"
        with self.assertRaises(UnsafePathError):
            verify_and_restore(
                manifest.snapshot_path,
                bad_name_manifest,
                restore_target,
                [],
                now_ms=self.now + 13,
            )
        self.assertFalse(restore_target.exists())

        bad_sha_manifest = self.base / "bad_sha.manifest.json"
        payload = json.loads(manifest.manifest_path.read_text(encoding="utf-8"))
        payload["sha256"] = "not-a-sha256"
        bad_sha_manifest.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(ManifestValidationError):
            verify_and_restore(
                manifest.snapshot_path,
                bad_sha_manifest,
                restore_target,
                [],
                now_ms=self.now + 14,
            )
        self.assertFalse(restore_target.exists())

        extra_key_manifest = self.base / "extra_key.manifest.json"
        payload = json.loads(manifest.manifest_path.read_text(encoding="utf-8"))
        payload["unexpected"] = "nope"
        extra_key_manifest.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(ManifestValidationError):
            verify_and_restore(
                manifest.snapshot_path,
                extra_key_manifest,
                restore_target,
                [],
                now_ms=self.now + 15,
            )
        self.assertFalse(restore_target.exists())

        # Reject encrypted=True on unencrypted stdlib restore path.
        enc_manifest = self.base / "enc.manifest.json"
        payload = json.loads(manifest.manifest_path.read_text(encoding="utf-8"))
        payload["encrypted"] = True
        enc_manifest.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(SnapshotIntegrityError):
            verify_and_restore(
                manifest.snapshot_path,
                enc_manifest,
                restore_target,
                [],
                now_ms=self.now + 16,
            )
        self.assertFalse(restore_target.exists())

        # Reject tampered tombstone_digest against snapshot internals.
        bad_tomb_manifest = self.base / "bad_tomb.manifest.json"
        payload = json.loads(manifest.manifest_path.read_text(encoding="utf-8"))
        payload["tombstone_digest"] = "0" * 64
        bad_tomb_manifest.write_text(json.dumps(payload), encoding="utf-8")
        tomb_target = self.base / "quarantined-bad-tomb.sqlite3"
        with self.assertRaises(SnapshotIntegrityError):
            verify_and_restore(
                manifest.snapshot_path,
                bad_tomb_manifest,
                tomb_target,
                [],
                now_ms=self.now + 17,
            )

    def test_post_copy_verification_failure_leaves_db_quarantined(self) -> None:
        manifest = create_snapshot(self.src_db, self.snap_dir, now_ms=self.now + 10)
        restore_target = self.base / "quarantined.sqlite3"
        bad_tombstone = TombstoneRecord(
            tombstone_id="tomb-invalid-1",
            entity_kind="invalid_kind",
            target_id=self.deleted_id,
            source_id="src-synthetic-1",
            revision=1,
            reason_code="bad_input",
            at_ms=self.now + 20,
        )
        with self.assertRaises(Exception):
            verify_and_restore(
                manifest.snapshot_path,
                manifest.manifest_path,
                restore_target,
                [bad_tombstone],
                now_ms=self.now + 30,
            )
        self.assertTrue(restore_target.exists())
        conn = sqlite3.connect(str(restore_target))
        try:
            state = conn.execute(
                "SELECT state FROM memory_restore_state WHERE id = 1"
            ).fetchone()[0]
            self.assertEqual(state, "quarantined")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
