from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unicodedata
import unittest

from brain.memory import (
    ConflictStateError,
    DEFAULT_RETENTION_MS,
    MAX_CITATIONS,
    MS_PER_DAY,
    RestoreQuarantinedError,
    RestoreVerificationError,
    RightsDeniedError,
    TombstoneRecord,
    TombstonedError,
    WorkingBuffer,
    build_fts_query,
    configure_memory_connection,
    correct_memory,
    export_tombstones,
    get_lineage,
    get_memory,
    list_conflicts,
    mark_restored_quarantined,
    purge_expired,
    register_source,
    replay_tombstones,
    revoke_memory,
    revoke_source,
    search_memory,
    write_memory,
)
from brain.storage import apply_migrations

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / "reference" / "kit" / "contracts" / "schema.sql"
MIGRATIONS_DIR = ROOT / "migrations"


def _make_db(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    configure_memory_connection(conn)
    conn.executescript(SCHEMA_SQL.read_text(encoding="utf-8"))
    apply_migrations(conn, MIGRATIONS_DIR)
    return conn


class MemoryLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 1_800_000_000_000
        self.conn = _make_db()
        self.addCleanup(self.conn.close)

    # 1. Migration compatibility & connection pragmas
    def test_migration_idempotent_and_pragmas(self) -> None:
        apply_migrations(self.conn, MIGRATIONS_DIR)
        journal = self.conn.execute("PRAGMA journal_mode").fetchone()[0]
        secure = self.conn.execute("PRAGMA secure_delete").fetchone()[0]
        fk = self.conn.execute("PRAGMA foreign_keys").fetchone()[0]
        # :memory: always reports 'memory'; file-backed DB verifies 'delete'.
        self.assertEqual(journal.lower(), "memory")
        self.assertEqual(secure, 1)
        self.assertEqual(fk, 1)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "file.db"
            file_conn = _make_db(db_path)
            try:
                file_journal = file_conn.execute("PRAGMA journal_mode").fetchone()[0]
                self.assertEqual(file_journal.lower(), "delete")
            finally:
                file_conn.close()

        applied = self.conn.execute(
            "SELECT version FROM schema_migration ORDER BY version"
        ).fetchall()
        self.assertIn(("0006",), applied)

    # 2. All 7 memory kinds (working volatile; 6 durable with §12 TTL defaults)
    def test_working_buffer_and_durable_kinds(self) -> None:
        buf = WorkingBuffer(max_items=2)
        buf.append(turn_id="t1", role="user", text="first", created_ms=self.now)
        buf.append(turn_id="t2", role="assistant", text="second", created_ms=self.now + 1)
        buf.append(turn_id="t3", role="user", text="third", created_ms=self.now + 2)
        self.assertEqual([e.turn_id for e in buf.items()], ["t2", "t3"])

        with self.assertRaises(RightsDeniedError):
            buf.append(
                turn_id="t4",
                role="user",
                text="raw-audio-marker",
                created_ms=self.now + 3,
                modality="raw_audio",
            )
        with self.assertRaises(RightsDeniedError):
            buf.append(
                turn_id="t5",
                role="user",
                text="raw-screen-marker",
                created_ms=self.now + 4,
                modality="raw_screen",
            )
        buf.clear()
        self.assertEqual(len(buf), 0)

        register_source(self.conn, source_id="src-kinds", observed_ms=self.now, allow_store=True)
        with self.assertRaises(RightsDeniedError):
            write_memory(
                self.conn,
                source_id="src-kinds",
                kind="working",
                subject_ref="user",
                predicate="temp",
                value="v",
                display_text="should fail",
                now_ms=self.now,
            )

        expected_ttls = {
            "short_term": MS_PER_DAY,
            "episodic": 30 * MS_PER_DAY,
            "long_term": 365 * MS_PER_DAY,
            "semantic": 365 * MS_PER_DAY,
            "preference": 365 * MS_PER_DAY,
            "procedural": 365 * MS_PER_DAY,
        }
        self.assertEqual(DEFAULT_RETENTION_MS, expected_ttls)

        for kind, ttl in expected_ttls.items():
            res = write_memory(
                self.conn,
                source_id="src-kinds",
                kind=kind,
                subject_ref="user",
                predicate=f"pred-{kind}",
                value=f"val-{kind}",
                display_text=f"note for {kind}",
                now_ms=self.now,
                preference_origin="explicit" if kind == "preference" else None,
            )
            self.assertEqual(res.record.expires_ms, self.now + ttl)
            self.assertEqual(res.record.kind, kind)

    # 3. SEC-02 adversarial rights enforcement (direct SQL + API)
    def test_sec02_direct_sql_and_api_enforcement(self) -> None:
        register_source(
            self.conn, source_id="src-denied", observed_ms=self.now, allow_store=False
        )
        register_source(
            self.conn,
            source_id="src-ok",
            observed_ms=self.now,
            allow_store=True,
            expires_ms=self.now + 10_000,
        )
        register_source(
            self.conn,
            source_id="src-device",
            observed_ms=self.now,
            allow_store=True,
            scope="device_only",
        )

        # Direct insert denied when allow_store=0.
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO memory VALUES ('m-bad', 'src-denied', 'semantic', 'u', 'f', 'active', 0.5, NULL, NULL)"
            )
        self.conn.rollback()

        # Valid memory via API.
        m1 = write_memory(
            self.conn,
            source_id="src-ok",
            kind="semantic",
            subject_ref="user",
            predicate="city",
            value="Ahmedabad",
            display_text="Lives in Ahmedabad",
            now_ms=self.now,
            confidence="confirmed",
        ).record

        # Cannot widen scope of device_only source to private/public.
        with self.assertRaises(RightsDeniedError):
            write_memory(
                self.conn,
                source_id="src-device",
                kind="semantic",
                subject_ref="user",
                predicate="token",
                value="secret",
                display_text="device secret",
                scope="private",
                now_ms=self.now,
            )

        # Direct UPDATE repointing source_id to denied source is blocked.
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "UPDATE memory SET source_id = 'src-denied' WHERE id = ?", (m1.id,)
            )

        # Direct self-cycle supersedes update is blocked.
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "UPDATE memory SET supersedes = id WHERE id = ?", (m1.id,)
            )

        # memory_meta.memory_id is immutable.
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "UPDATE memory_meta SET memory_id = 'other-id' WHERE memory_id = ?", (m1.id,)
            )

        # Direct DELETE on source with child memories is blocked (no silent cascade).
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM source WHERE id = 'src-ok'")

        # Direct INSERT into memory_meta for a denied/withdrawn memory is blocked.
        self.conn.execute("UPDATE memory SET status = 'withdrawn' WHERE id = ?", (m1.id,))
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM memory_fts WHERE memory_id = ?", (m1.id,)
            ).fetchone()[0],
            0,
        )
        # Cannot revive withdrawn memory back to active.
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE memory SET status = 'active' WHERE id = ?", (m1.id,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "UPDATE memory_meta SET display_text = 'tampered' WHERE memory_id = ?",
                (m1.id,),
            )

        # Direct memory_meta revocation blocks repoint/reactivation and timestamp tampering.
        self.conn.execute(
            "UPDATE memory_meta SET revoked_ms = ? WHERE memory_id = ?",
            (self.now + 400, m1.id),
        )
        for col in ("observed_ms", "created_ms", "updated_ms"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute(
                    f"UPDATE memory_meta SET {col} = ? WHERE memory_id = ?",
                    (self.now + 401, m1.id),
                )
        self.conn.commit()
        register_source(
            self.conn,
            source_id="src-other",
            observed_ms=self.now,
            allow_store=True,
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "UPDATE memory SET source_id = 'src-other' WHERE id = ?", (m1.id,)
            )

        # Direct source revocation is one-way and cannot re-enable allow_store.
        self.conn.execute(
            "UPDATE source SET revoked_ms = ?, allow_store = 0 WHERE id = 'src-ok'",
            (self.now + 500,),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE source SET revoked_ms = NULL WHERE id = 'src-ok'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE source SET allow_store = 1 WHERE id = 'src-ok'")

        # Rogue direct INSERT into memory_fts is never returned by search_memory().
        self.conn.execute(
            "INSERT INTO memory_fts(memory_id, subject_ref, display_text, aliases_text) "
            "VALUES ('rogue-id', 'user', 'rogue-secret-token', '')"
        )
        self.assertEqual(
            search_memory(self.conn, "rogue-secret-token", now_ms=self.now), []
        )
        self.conn.commit()

        # Expiry enforced on reads even before sweep.
        register_source(
            self.conn,
            source_id="src-exp",
            observed_ms=self.now,
            allow_store=True,
            expires_ms=self.now + 5000,
        )
        exp_mem = write_memory(
            self.conn,
            source_id="src-exp",
            kind="short_term",
            subject_ref="user",
            predicate="reminder",
            value="bring id",
            display_text="bring id card",
            now_ms=self.now,
            expires_ms=self.now + 2000,
        ).record
        self.assertIsNotNone(get_memory(self.conn, exp_mem.id, now_ms=self.now + 1999))
        self.assertIsNone(get_memory(self.conn, exp_mem.id, now_ms=self.now + 2000))
        self.assertEqual(purge_expired(self.conn, now_ms=self.now + 2000), 1)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM memory_fts WHERE memory_id = ?", (exp_mem.id,)
            ).fetchone()[0],
            0,
        )

    # 4. Lexical FTS5 retrieval: Gujarati marks, aliases, pre-rank filters, sanitization, cap
    def test_fts5_gujarati_prerank_and_sanitization(self) -> None:
        register_source(self.conn, source_id="s-priv", observed_ms=self.now, allow_store=True, scope="private")
        register_source(self.conn, source_id="s-dev", observed_ms=self.now, allow_store=True, scope="device_only")

        guj_text = unicodedata.normalize("NFD", "કાલે સવારે સાત વાગ્યે alarm મૂકી દે")
        write_memory(
            self.conn,
            source_id="s-priv",
            kind="episodic",
            subject_ref="alarm",
            predicate="utterance",
            value="gujarati alarm",
            display_text=guj_text,
            aliases_text="kaale savaare saat vaagye alarm",
            now_ms=self.now,
            confidence="confirmed",
        )
        # Forbidden high-BM25 device_only memory containing exact keyword repeated.
        write_memory(
            self.conn,
            source_id="s-dev",
            kind="semantic",
            subject_ref="secret",
            predicate="note",
            value="secret alpha",
            display_text="alpha alpha alpha alpha FORBIDDEN_DEVICE_MARKER",
            now_ms=self.now,
            confidence="confirmed",
        )
        # Five allowed records to confirm dedup + MAX_CITATIONS = 4.
        for i in range(5):
            write_memory(
                self.conn,
                source_id="s-priv",
                kind="semantic",
                subject_ref=f"item-{i}",
                predicate="label",
                value=f"alpha value {i}",
                display_text=f"alpha entry number {i}",
                now_ms=self.now,
                confidence="confirmed",
            )

        # Positive Gujarati NFC match + transliterated alias match.
        self.assertEqual(len(search_memory(self.conn, "કાલે", now_ms=self.now)), 1)
        self.assertEqual(len(search_memory(self.conn, "savaare", now_ms=self.now)), 1)
        # Negative vowel-mark control: must NOT falsely match કાલે!
        self.assertEqual(search_memory(self.conn, "કિલે", now_ms=self.now), [])
        self.assertEqual(search_memory(self.conn, "કોલે", now_ms=self.now), [])
        # Prefix query finds મૂકી from મૂક.
        self.assertEqual(len(search_memory(self.conn, "મૂક", now_ms=self.now, prefix=True)), 1)

        # >20 high-BM25 forbidden device_only rows must not displace allowed hits.
        for i in range(25):
            write_memory(
                self.conn,
                source_id="s-dev",
                kind="semantic",
                subject_ref=f"secret-{i}",
                predicate="note",
                value=f"secret alpha {i}",
                display_text=f"alpha alpha alpha alpha FORBIDDEN_EXTRA_MARKER_{i}",
                now_ms=self.now,
                confidence="confirmed",
            )

        # Pre-rank filter excludes all 26 device_only high-BM25 hits and returns full 4 allowed hits.
        hits = search_memory(self.conn, "alpha", now_ms=self.now, limit=10)
        self.assertEqual(len(hits), MAX_CITATIONS)
        self.assertTrue(all("FORBIDDEN_" not in h.display_text for h in hits))

        # Explicit device_only scope can see its own record.
        dev_hits = search_memory(
            self.conn, "FORBIDDEN_DEVICE_MARKER", now_ms=self.now, allowed_scopes=("device_only",)
        )
        self.assertEqual(len(dev_hits), 1)

        # Query sanitizer quotes FTS5 operators as harmless literal terms.
        expr = build_fts_query('"alpha" NEAR/2 (beta * OR NOT gamma)')
        self.assertIsNotNone(expr)
        for clause in expr.split(" AND "):
            self.assertTrue(clause.startswith('"') and clause.endswith('"'))
        self.assertEqual(
            search_memory(self.conn, '"alpha" AND (NOT "secret"*)', now_ms=self.now),
            [],
        )
        self.assertEqual(
            search_memory(self.conn, '"alpha" entry', now_ms=self.now)[0].scope,
            "private",
        )

    # 5. Correction (supersedes chain + lineage redaction) and conflict/dispute visibility
    def test_supersedes_lineage_and_conflicts(self) -> None:
        register_source(self.conn, source_id="s-corr", observed_ms=self.now, allow_store=True)

        # Duplicate tuple refreshes provenance without duplicating search result.
        w1 = write_memory(
            self.conn,
            source_id="s-corr",
            kind="semantic",
            subject_ref="desk",
            predicate="location",
            value="Floor 2",
            display_text="Desk is on Floor 2",
            now_ms=self.now,
            confidence="confirmed",
        )
        w2 = write_memory(
            self.conn,
            source_id="s-corr",
            kind="semantic",
            subject_ref="desk",
            predicate="location",
            value="  floor 2 ",
            display_text="Desk is on Floor 2",
            now_ms=self.now + 1000,
            confidence="corroborated",
        )
        self.assertTrue(w2.deduplicated)
        self.assertEqual(w2.record.id, w1.record.id)
        self.assertEqual(w2.record.observed_ms, self.now + 1000)

        # Explicit user correction supersedes old row and clears old FTS text.
        corr = correct_memory(
            self.conn,
            memory_id=w1.record.id,
            source_id="s-corr",
            value="Floor 4",
            display_text="Desk moved to Floor 4",
            now_ms=self.now + 2000,
        )
        self.assertEqual(corr.superseded_id, w1.record.id)
        self.assertEqual(corr.record.version, 2)
        self.assertEqual(search_memory(self.conn, "Floor 2", now_ms=self.now + 2000), [])
        self.assertEqual(len(search_memory(self.conn, "Floor 4", now_ms=self.now + 2000)), 1)

        with self.assertRaises(ConflictStateError):
            correct_memory(
                self.conn,
                memory_id=w1.record.id,
                source_id="s-corr",
                value="Floor 5",
                display_text="bad supersede",
                now_ms=self.now + 3000,
            )

        lineage = get_lineage(self.conn, corr.record.id, now_ms=self.now + 2000)
        self.assertEqual(len(lineage), 2)
        self.assertFalse(lineage[0].redacted)
        self.assertTrue(lineage[1].redacted)
        self.assertIsNone(lineage[1].display_text)

        # Preference: explicit supersedes inferred.
        p_inf = write_memory(
            self.conn,
            source_id="s-corr",
            kind="preference",
            subject_ref="user",
            predicate="voice_speed",
            value="slow",
            display_text="Prefers slow speech",
            now_ms=self.now,
            preference_origin="inferred",
            confidence="tentative",
        ).record
        p_exp = write_memory(
            self.conn,
            source_id="s-corr",
            kind="preference",
            subject_ref="user",
            predicate="voice_speed",
            value="normal",
            display_text="Prefers normal speech",
            now_ms=self.now + 1000,
            preference_origin="explicit",
        )
        self.assertEqual(p_exp.superseded_id, p_inf.id)
        self.assertEqual(p_exp.record.status, "active")
        self.assertEqual(p_exp.record.confidence, "confirmed")

        # Factual conflict marks both disputed & hides from require_confirmed=True.
        f1 = write_memory(
            self.conn,
            source_id="s-corr",
            kind="semantic",
            subject_ref="office",
            predicate="open_time",
            value="09:00",
            display_text="Office opens at 09:00",
            now_ms=self.now,
            confidence="confirmed",
        ).record
        f2 = write_memory(
            self.conn,
            source_id="s-corr",
            kind="semantic",
            subject_ref="office",
            predicate="open_time",
            value="10:00",
            display_text="Office opens at 10:00",
            now_ms=self.now + 500,
            confidence="corroborated",
        )
        self.assertEqual(f2.conflicted_ids, (f1.id,))
        conflicts = list_conflicts(self.conn, now_ms=self.now + 500, subject_ref="office")
        self.assertEqual({c.id for c in conflicts}, {f1.id, f2.record.id})
        self.assertEqual(
            search_memory(self.conn, "Office opens", now_ms=self.now + 500, require_confirmed=True),
            [],
        )

    # 6. Revocation: read-block first, derivative purge, tombstone, zero synthetic marker leak
    def test_revocation_purges_derivatives_and_redacts_audit(self) -> None:
        secret = "SYNTH_MARKER_DO_NOT_LEAK_9f3a"
        register_source(self.conn, source_id="src-rev", observed_ms=self.now, allow_store=True)
        m = write_memory(
            self.conn,
            source_id="src-rev",
            kind="episodic",
            subject_ref="note",
            predicate="body",
            value=secret,
            display_text=f"Private note {secret}",
            now_ms=self.now,
            confidence="confirmed",
        ).record
        # Simulate learning candidate in training/export stage referencing the source.
        self.conn.execute(
            "INSERT INTO learning(id, source_id, stage, cursor_ref, retry_ms, attempts, lease_ms, fingerprint) "
            "VALUES ('lrn-1', 'src-rev', 'dataset_export', NULL, NULL, 0, NULL, 'fp-1')"
        )
        # Ensure revocation works even when control plane is stopped.
        self.conn.execute(
            "UPDATE control_state SET stopped = 1, stopped_ms = ?, stop_reason = 'test' WHERE id = 1",
            (self.now + 10,),
        )
        self.conn.commit()

        report = revoke_source(
            self.conn,
            "src-rev",
            reason_code="user_delete",
            now_ms=self.now + 100,
            offline_replicas_pending=1,
        )
        self.assertEqual(report.memories_withdrawn, 1)
        self.assertEqual(report.fts_deleted, 1)
        self.assertEqual(report.learning_deleted, 1)
        self.assertEqual(report.tombstones_written, 2)
        self.assertEqual(report.offline_replicas_pending, 1)
        self.assertTrue(report.adapter_quarantine_required)

        self.assertIsNone(get_memory(self.conn, m.id, now_ms=self.now + 100))
        self.assertEqual(search_memory(self.conn, secret, now_ms=self.now + 100), [])
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0], 0
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM learning").fetchone()[0], 0
        )

        # Synthetic marker must not appear in redacted revocation log or tombstone ledger.
        log_row = repr(
            self.conn.execute("SELECT * FROM memory_revocation_log").fetchall()
        )
        tomb_row = repr(export_tombstones(self.conn))
        self.assertNotIn(secret, log_row)
        self.assertNotIn(secret, tomb_row)

        # Audit and tombstone entries are immutable.
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM memory_revocation_log")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM tombstone_entry")
        self.conn.rollback()

        # Standalone revoke_memory report + redaction + idempotency.
        single_secret = "SYNTH_STANDALONE_SECRET_7c21"
        register_source(self.conn, source_id="src-solo", observed_ms=self.now, allow_store=True)
        solo_mem = write_memory(
            self.conn,
            source_id="src-solo",
            kind="semantic",
            subject_ref="note",
            predicate="solo",
            value=single_secret,
            display_text=f"Solo {single_secret}",
            now_ms=self.now,
            confidence="confirmed",
        ).record
        solo_report = revoke_memory(
            self.conn,
            solo_mem.id,
            reason_code="user_forget",
            now_ms=self.now + 300,
            offline_replicas_pending=2,
        )
        self.assertEqual(solo_report.target_kind, "memory")
        self.assertEqual(solo_report.memories_withdrawn, 1)
        self.assertEqual(solo_report.fts_deleted, 1)
        self.assertEqual(solo_report.tombstones_written, 1)
        self.assertEqual(solo_report.offline_replicas_pending, 2)
        self.assertFalse(solo_report.adapter_quarantine_required)
        # Second revoke_memory call succeeds idempotently without violating timestamp immutability.
        solo_repeat = revoke_memory(
            self.conn,
            solo_mem.id,
            reason_code="user_forget",
            now_ms=self.now + 400,
        )
        self.assertEqual(solo_repeat.memories_withdrawn, 0)
        self.assertEqual(solo_repeat.tombstones_written, 0)
        solo_log_row = repr(
            self.conn.execute(
                "SELECT * FROM memory_revocation_log WHERE id = ?",
                (solo_report.log_id,),
            ).fetchall()
        )
        self.assertNotIn(single_secret, solo_log_row)

        # Cannot re-insert tombstoned memory or register tombstoned source.
        with self.assertRaises(TombstonedError):
            register_source(self.conn, source_id="src-rev", observed_ms=self.now + 200, allow_store=True)

    # 7. Offline restore tombstone replay prevents resurrection
    def test_offline_restore_tombstone_replay_prevents_resurrection(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            live_path = Path(tmpdir) / "live.db"
            snap_path = Path(tmpdir) / "snapshot.db"
            restored_path = Path(tmpdir) / "restored.db"

            live = _make_db(live_path)
            try:
                register_source(live, source_id="src-live", observed_ms=self.now, allow_store=True)
                register_source(live, source_id="src-keep", observed_ms=self.now, allow_store=True)
                m_del = write_memory(
                    live,
                    source_id="src-live",
                    kind="semantic",
                    subject_ref="contact",
                    predicate="phone",
                    value="SYNTH_DELETED_VALUE",
                    display_text="Deleted contact SYNTH_DELETED_VALUE",
                    now_ms=self.now,
                    confidence="confirmed",
                ).record
                m_keep = write_memory(
                    live,
                    source_id="src-keep",
                    kind="semantic",
                    subject_ref="hobby",
                    predicate="sport",
                    value="badminton",
                    display_text="Plays badminton",
                    now_ms=self.now,
                    confidence="confirmed",
                ).record
                m_single = write_memory(
                    live,
                    source_id="src-keep",
                    kind="semantic",
                    subject_ref="note",
                    predicate="code",
                    value="SYNTH_SINGLE_DEL",
                    display_text="Single deleted note SYNTH_SINGLE_DEL",
                    now_ms=self.now,
                    confidence="confirmed",
                ).record
                live.execute(
                    "INSERT INTO learning(id, source_id, stage, cursor_ref, retry_ms, attempts, lease_ms, fingerprint) "
                    "VALUES ('lrn-del', 'src-live', 'extract', NULL, NULL, 0, NULL, 'fp-del')"
                )
                live.commit()

                # Take clean pre-deletion backup snapshot.
                with closing(sqlite3.connect(str(snap_path))) as snap:
                    live.backup(snap)

                # Delete source & individual memory on live DB, export tombstones.
                revoke_source(live, "src-live", reason_code="erasure", now_ms=self.now + 500)
                revoke_memory(live, m_single.id, reason_code="user_forget", now_ms=self.now + 600)
                ledger = export_tombstones(live)
                self.assertGreaterEqual(len(ledger), 3)
            finally:
                live.close()

            # Restore old snapshot to a fresh DB.
            with (
                closing(sqlite3.connect(str(snap_path))) as snap,
                closing(sqlite3.connect(str(restored_path))) as dst,
            ):
                snap.backup(dst)

            restored = sqlite3.connect(str(restored_path))
            try:
                configure_memory_connection(restored)
                # Quarantine blocks ALL reads before tombstone replay.
                mark_restored_quarantined(restored)
                with self.assertRaises(RestoreQuarantinedError):
                    search_memory(restored, "SYNTH_DELETED_VALUE", now_ms=self.now + 700)
                with self.assertRaises(RestoreQuarantinedError):
                    get_memory(restored, m_keep.id, now_ms=self.now + 700)

                # Inject an orphaned FTS entry to confirm replay scrubs it too.
                restored.execute(
                    "INSERT INTO memory_fts(memory_id, subject_ref, display_text, aliases_text) "
                    "VALUES ('orphan-fts', 'x', 'ORPHAN_SCRUB_TEST', '')"
                )
                restored.commit()

                replay = replay_tombstones(restored, ledger, now_ms=self.now + 800)
                self.assertEqual(replay.state, "ready")
                self.assertEqual(replay.learning_deleted, 1)
                self.assertGreaterEqual(replay.fts_deleted, 1)

                # Deleted rows cannot resurrect; kept row remains readable.
                self.assertIsNone(get_memory(restored, m_del.id, now_ms=self.now + 800))
                self.assertIsNone(get_memory(restored, m_single.id, now_ms=self.now + 800))
                self.assertEqual(
                    search_memory(restored, "SYNTH_DELETED_VALUE", now_ms=self.now + 800), []
                )
                self.assertEqual(
                    search_memory(restored, "SYNTH_SINGLE_DEL", now_ms=self.now + 800), []
                )
                self.assertEqual(
                    search_memory(restored, "ORPHAN_SCRUB_TEST", now_ms=self.now + 800), []
                )
                self.assertIsNotNone(get_memory(restored, m_keep.id, now_ms=self.now + 800))
                self.assertEqual(
                    len(search_memory(restored, "badminton", now_ms=self.now + 800)), 1
                )

                # Re-inserting tombstoned IDs directly in SQL fails with IntegrityError.
                with self.assertRaises(sqlite3.IntegrityError):
                    restored.execute(
                        "INSERT INTO memory VALUES (?, 'src-keep', 'semantic', 'x', 'y', 'active', 1.0, NULL, NULL)",
                        (m_single.id,),
                    )
                with self.assertRaises(sqlite3.IntegrityError):
                    restored.execute(
                        "INSERT INTO memory VALUES ('m-new', 'src-live', 'semantic', 'x', 'y', 'active', 1.0, NULL, NULL)"
                    )
            finally:
                restored.close()

    def test_replay_failure_leaves_store_quarantined_and_rejects_empty_source_id(self) -> None:
        register_source(self.conn, source_id="src-q", observed_ms=self.now, allow_store=True)
        m = write_memory(
            self.conn,
            source_id="src-q",
            kind="semantic",
            subject_ref="u",
            predicate="k",
            value="v",
            display_text="valid entry",
            now_ms=self.now,
            confidence="confirmed",
        ).record
        self.assertEqual(
            self.conn.execute("SELECT state FROM memory_restore_state WHERE id = 1").fetchone()[0],
            "ready",
        )

        # Empty source_id rejected AND store stays fail-closed quarantined without prior mark_restored_quarantined.
        bad_source = TombstoneRecord(
            tombstone_id="t-empty-src",
            entity_kind="memory",
            target_id=m.id,
            source_id="",
            revision=1,
            reason_code="erasure",
            at_ms=self.now + 10,
        )
        with self.assertRaises(ValueError):
            replay_tombstones(self.conn, [bad_source], now_ms=self.now + 20)
        self.assertEqual(
            self.conn.execute("SELECT state FROM memory_restore_state WHERE id = 1").fetchone()[0],
            "quarantined",
        )
        with self.assertRaises(RestoreQuarantinedError):
            get_memory(self.conn, m.id, now_ms=self.now + 20)

        # Invalid entity_kind also keeps store quarantined.
        bad_kind = TombstoneRecord(
            tombstone_id="t-bad-kind",
            entity_kind="invalid",
            target_id=m.id,
            source_id=None,
            revision=2,
            reason_code="erasure",
            at_ms=self.now + 30,
        )
        with self.assertRaises(RestoreVerificationError):
            replay_tombstones(self.conn, [bad_kind], now_ms=self.now + 40)
        self.assertEqual(
            self.conn.execute("SELECT state FROM memory_restore_state WHERE id = 1").fetchone()[0],
            "quarantined",
        )


if __name__ == "__main__":
    unittest.main()
