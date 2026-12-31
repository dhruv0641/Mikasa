from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from brain.crypto_vault import (
    CryptoVaultError,
    WindowsDpapiKeystore,
    decrypt_bytes,
    encrypt_bytes,
    generate_key_bytes,
    generate_local_ca,
    has_cryptography,
    has_sqlcipher,
    has_windows_dpapi,
    issue_device_cert,
    open_encrypted_sqlite,
    verify_device_mtls_cert,
)


class CryptoVaultTests(unittest.TestCase):
    @unittest.skipUnless(has_windows_dpapi(), "Windows DPAPI unavailable")
    def test_windows_dpapi_roundtrip_and_purpose_binding(self):
        ks = WindowsDpapiKeystore()
        key = generate_key_bytes()
        blob = ks.protect(key, purpose="sqlcipher-db-key")
        self.assertNotEqual(blob, key)
        self.assertEqual(ks.unprotect(blob, purpose="sqlcipher-db-key"), key)
        with self.assertRaises(CryptoVaultError):
            ks.unprotect(blob, purpose="wrong-purpose")

    @unittest.skipUnless(has_cryptography(), "cryptography not installed in this interpreter")
    def test_aes_gcm_roundtrip_and_tamper_rejection(self):
        key = generate_key_bytes()
        env = encrypt_bytes(b"synthetic secret payload", key, aad=b"snapshot-1")
        self.assertEqual(decrypt_bytes(env, key, aad=b"snapshot-1"), b"synthetic secret payload")

        with self.assertRaises(CryptoVaultError):
            decrypt_bytes(env, key, aad=b"snapshot-2")
        with self.assertRaises(CryptoVaultError):
            decrypt_bytes(env, generate_key_bytes(), aad=b"snapshot-1")
        tampered = bytearray(env)
        tampered[-1] ^= 0x01
        with self.assertRaises(CryptoVaultError):
            decrypt_bytes(bytes(tampered), key, aad=b"snapshot-1")

    @unittest.skipUnless(has_cryptography(), "cryptography not installed in this interpreter")
    def test_mtls_ca_and_device_cert_verification(self):
        ca = generate_local_ca()
        other_ca = generate_local_ca(common_name="Untrusted CA")
        dev = issue_device_cert(ca, device_id="oneplus-12-synthetic", valid_days=30)

        fp = verify_device_mtls_cert(ca.cert_pem, dev.cert_pem, expected_device_id="oneplus-12-synthetic")
        self.assertEqual(fp, dev.fingerprint_sha256)

        with self.assertRaises(CryptoVaultError):
            verify_device_mtls_cert(other_ca.cert_pem, dev.cert_pem, expected_device_id="oneplus-12-synthetic")
        with self.assertRaises(CryptoVaultError):
            verify_device_mtls_cert(ca.cert_pem, dev.cert_pem, expected_device_id="wrong-device")
        with self.assertRaises(CryptoVaultError):
            verify_device_mtls_cert(
                ca.cert_pem,
                dev.cert_pem,
                expected_device_id="oneplus-12-synthetic",
                now_utc=datetime.now(timezone.utc) + timedelta(days=365),
            )
        # CA cert itself must not pass as a device client cert.
        with self.assertRaises(CryptoVaultError):
            verify_device_mtls_cert(ca.cert_pem, ca.cert_pem, expected_device_id="MIKASA Local Device CA")
        # Revoked fingerprint must fail closed.
        with self.assertRaises(CryptoVaultError):
            verify_device_mtls_cert(
                ca.cert_pem,
                dev.cert_pem,
                expected_device_id="oneplus-12-synthetic",
                revoked_fingerprints={dev.fingerprint_sha256},
            )
        # Naive datetime rejected.
        with self.assertRaises(CryptoVaultError):
            verify_device_mtls_cert(
                ca.cert_pem,
                dev.cert_pem,
                expected_device_id="oneplus-12-synthetic",
                now_utc=datetime(2026, 12, 31),
            )
        # Non-CA cert passed as pinned CA rejected.
        with self.assertRaises(CryptoVaultError):
            verify_device_mtls_cert(
                dev.cert_pem,
                dev.cert_pem,
                expected_device_id="oneplus-12-synthetic",
            )

    @unittest.skipUnless(has_sqlcipher(), "sqlcipher3 not installed in this interpreter")
    def test_sqlcipher_encrypts_at_rest_supports_gujarati_fts5_and_rejects_wrong_key(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "enc.sqlite3"
            key = generate_key_bytes()
            conn = open_encrypted_sqlite(db_path, key)
            conn.execute(
                """CREATE VIRTUAL TABLE mem USING fts5(txt, tokenize="unicode61 remove_diacritics 0 categories 'L* N* M*'")"""
            )
            conn.execute("INSERT INTO mem VALUES (?)", ("કાલે સવારે સાત વાગ્યે એલાર્મ",))
            conn.commit()
            conn.close()

            raw_bytes = db_path.read_bytes()
            # Plaintext marker must NOT appear on disk.
            self.assertNotIn("એલાર્મ".encode("utf-8"), raw_bytes)
            self.assertNotIn(b"SQLite format 3", raw_bytes)

            wrong = generate_key_bytes()
            with self.assertRaises(CryptoVaultError):
                open_encrypted_sqlite(db_path, wrong)

            reopen = open_encrypted_sqlite(db_path, key)
            try:
                hit = reopen.execute("SELECT txt FROM mem WHERE mem MATCH ?", ('"કાલે"',)).fetchall()
                miss = reopen.execute("SELECT txt FROM mem WHERE mem MATCH ?", ('"કિલે"',)).fetchall()
                self.assertEqual(len(hit), 1)
                self.assertEqual(miss, [])
            finally:
                reopen.close()

    @unittest.skipUnless(has_cryptography(), "cryptography not installed in this interpreter")
    def test_mtls_device_auth_adapter_and_encrypted_snapshot_restore(self):
        import sqlite3
        from brain.auth import AuthError, MtlsDeviceAuthAdapter
        from brain.memory import configure_memory_connection, export_tombstones, get_memory, register_source, revoke_memory, write_memory
        from brain.storage import apply_migrations
        from ops.backup_restore import create_encrypted_snapshot, verify_and_restore_encrypted

        # 1. MtlsDeviceAuthAdapter roundtrip + fail-closed checks
        ca = generate_local_ca()
        dev = issue_device_cert(ca, device_id="oneplus-12-mtls", valid_days=30)
        # Disabled by default (fail-closed unless explicit trusted proxy opt-in).
        default_adapter = MtlsDeviceAuthAdapter(ca.cert_pem)
        adapter = MtlsDeviceAuthAdapter(ca.cert_pem, allow_proxy_cert_header=True)
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        root = Path(__file__).resolve().parents[1]
        conn.executescript((root / "reference" / "kit" / "contracts" / "schema.sql").read_text(encoding="utf-8"))
        apply_migrations(conn, root / "migrations")
        conn.execute(
            "INSERT INTO device (id, key_ref, revoked_ms, policy_version) VALUES (?, ?, NULL, ?)",
            ("oneplus-12-mtls", f"sha256:{dev.fingerprint_sha256}", 2),
        )
        conn.commit()
        cert_hdr = dev.cert_pem.decode("ascii").replace("\n", "\\n")
        with self.assertRaises(AuthError):
            default_adapter.authenticate(
                {"X-Mikasa-Device-Id": "oneplus-12-mtls", "X-Mikasa-Session-Id": "sess-1", "X-Mikasa-Peer-Cert-Pem": cert_hdr},
                conn,
            )
        principal = adapter.authenticate(
            {
                "X-Mikasa-Device-Id": "oneplus-12-mtls",
                "X-Mikasa-Session-Id": "sess-1",
                "X-Mikasa-Peer-Cert-Pem": cert_hdr,
            },
            conn,
        )
        self.assertEqual(principal.device_id, "oneplus-12-mtls")
        self.assertEqual(principal.policy_version, 2)

        # Re-issued cert for same device_id with different fingerprint fails key_ref pin.
        other_cert = issue_device_cert(ca, device_id="oneplus-12-mtls", valid_days=30)
        other_hdr = other_cert.cert_pem.decode("ascii").replace("\n", "\\n")
        with self.assertRaises(AuthError):
            adapter.authenticate(
                {"X-Mikasa-Device-Id": "oneplus-12-mtls", "X-Mikasa-Session-Id": "s", "X-Mikasa-Peer-Cert-Pem": other_hdr},
                conn,
            )

        # Wrong device ID or missing cert fails closed.
        with self.assertRaises(AuthError):
            adapter.authenticate(
                {"X-Mikasa-Device-Id": "other-dev", "X-Mikasa-Session-Id": "s", "X-Mikasa-Peer-Cert-Pem": cert_hdr},
                conn,
            )
        with self.assertRaises(AuthError):
            adapter.authenticate({"X-Mikasa-Device-Id": "oneplus-12-mtls", "X-Mikasa-Session-Id": "s"}, conn)
        # Revoked fingerprint fails closed (even when provided in uppercase hex).
        revoked_adapter = MtlsDeviceAuthAdapter(
            ca.cert_pem,
            revoked_fingerprints=frozenset({dev.fingerprint_sha256.upper()}),
            allow_proxy_cert_header=True,
        )
        with self.assertRaises(AuthError):
            revoked_adapter.authenticate(
                {"X-Mikasa-Device-Id": "oneplus-12-mtls", "X-Mikasa-Session-Id": "s", "X-Mikasa-Peer-Cert-Pem": cert_hdr},
                conn,
            )

        # 2. Encrypted snapshot & restore roundtrip (zero plaintext leftover)
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src_db = base / "src.sqlite3"
            snap_dir = base / "snaps"
            sconn = sqlite3.connect(str(src_db))
            configure_memory_connection(sconn)
            sconn.executescript((root / "reference" / "kit" / "contracts" / "schema.sql").read_text(encoding="utf-8"))
            apply_migrations(sconn, root / "migrations")
            register_source(sconn, source_id="src-1", observed_ms=1000, allow_store=True, scope="private", purpose="memory")
            kept = write_memory(
                sconn, source_id="src-1", kind="semantic", subject_ref="u:1",
                predicate="p1", value="kept-val", display_text="kept-secret-text",
                now_ms=1000, memory_id="m-keep", confidence="confirmed",
            )
            doomed = write_memory(
                sconn, source_id="src-1", kind="semantic", subject_ref="u:1",
                predicate="p2", value="canary-secret", display_text="canary-secret-text",
                now_ms=1000, memory_id="m-del", confidence="confirmed",
            )
            sconn.commit()
            sconn.close()

            key = generate_key_bytes()
            enc_manifest = create_encrypted_snapshot(src_db, snap_dir, key, now_ms=2000)
            self.assertTrue(enc_manifest.encrypted)
            # Only .enc and .enc.manifest.json remain (no plaintext snapshot).
            remaining = sorted(p.name for p in snap_dir.iterdir())
            self.assertEqual(len(remaining), 2)
            raw_enc = enc_manifest.snapshot_path.read_bytes()
            self.assertNotIn(b"SQLite format 3", raw_enc)
            self.assertNotIn(b"canary-secret", raw_enc)

            # Delete doomed record after snapshot.
            sconn = sqlite3.connect(str(src_db))
            configure_memory_connection(sconn)
            revoke_memory(sconn, doomed.record.id, reason_code="user_delete", now_ms=3000)
            tombs = export_tombstones(sconn)
            sconn.close()

            # Wrong key fails closed without creating restore_target.
            restored_bad = base / "bad.sqlite3"
            with self.assertRaises(CryptoVaultError):
                verify_and_restore_encrypted(
                    enc_manifest.snapshot_path, enc_manifest.manifest_path,
                    restored_bad, tombs, generate_key_bytes(), now_ms=4000,
                )
            self.assertFalse(restored_bad.exists())

            # Valid key restores cleanly and replays tombstones.
            restored_ok = base / "ok.sqlite3"
            report = verify_and_restore_encrypted(
                enc_manifest.snapshot_path, enc_manifest.manifest_path,
                restored_ok, tombs, key, now_ms=4000,
            )
            self.assertEqual(report.memory_restore_state, "ready")
            rconn = sqlite3.connect(str(restored_ok))
            configure_memory_connection(rconn)
            self.assertIsNotNone(get_memory(rconn, kept.record.id, now_ms=5000))
            self.assertIsNone(get_memory(rconn, doomed.record.id, now_ms=5000))
            rconn.close()


if __name__ == "__main__":
    unittest.main()
