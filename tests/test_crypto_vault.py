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


if __name__ == "__main__":
    unittest.main()
