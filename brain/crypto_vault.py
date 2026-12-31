"""Production security primitives: DPAPI OS keystore, AES-256-GCM envelopes, mTLS X.509, and SQLCipher.

Optional runtime dependencies (isolated venv or pinned production install):
- ``cryptography``: AES-256-GCM authenticated encryption and ECDSA P-256 mTLS X.509 certs.
- ``pywin32`` (``win32crypt``): Windows per-user DPAPI key wrapping.
- ``sqlcipher3``: SQLCipher encrypted SQLite with FTS5 (fails closed if unavailable).

Never hardcode private keys, certificates, or master secrets in source control.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import os
import re
import secrets
from pathlib import Path
from typing import Protocol

ENVELOPE_MAGIC = b"MKSAENC1"
NONCE_LEN = 12
KEY_LEN = 32
CRYPTPROTECT_UI_FORBIDDEN = 0x01
_PURPOSE_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class CryptoVaultError(Exception):
    """Base error for keystore, encryption, mTLS, or SQLCipher failures."""


class BackendUnavailableError(CryptoVaultError):
    """Raised when a required cryptographic backend is not installed."""


def has_cryptography() -> bool:
    try:
        import cryptography  # noqa: F401
        return True
    except ImportError:
        return False


def has_sqlcipher() -> bool:
    try:
        import sqlcipher3  # noqa: F401
        return True
    except ImportError:
        return False


def has_windows_dpapi() -> bool:
    try:
        import win32crypt  # noqa: F401
        return os.name == "nt"
    except ImportError:
        return False


def generate_key_bytes() -> bytes:
    return secrets.token_bytes(KEY_LEN)


# ---------------------------------------------------------------------------
# OS Keystore wrapping (DPAPI on Windows)
# ---------------------------------------------------------------------------

class KeystorePort(Protocol):
    def protect(self, secret: bytes, *, purpose: str) -> bytes: ...
    def unprotect(self, blob: bytes, *, purpose: str) -> bytes: ...


class WindowsDpapiKeystore:
    """Per-user Windows DPAPI wrapper via pywin32 (win32crypt)."""

    def __init__(self) -> None:
        if not has_windows_dpapi():
            raise BackendUnavailableError("Windows DPAPI (win32crypt) is unavailable on this host")

    def protect(self, secret: bytes, *, purpose: str) -> bytes:
        if type(secret) is not bytes or not secret:
            raise ValueError("secret must be non-empty bytes")
        if type(purpose) is not str or _PURPOSE_RE.fullmatch(purpose) is None:
            raise ValueError("purpose must be a bounded ASCII identifier")
        import win32crypt

        # Bind DPAPI entropy to purpose so blobs cannot be swapped across roles.
        entropy = hashlib.sha256(f"mikasa-dpapi:{purpose}".encode("utf-8")).digest()
        try:
            return win32crypt.CryptProtectData(
                secret, purpose, entropy, None, None, CRYPTPROTECT_UI_FORBIDDEN
            )
        except Exception as exc:
            raise CryptoVaultError("DPAPI protect failed") from exc

    def unprotect(self, blob: bytes, *, purpose: str) -> bytes:
        if type(blob) is not bytes or not blob:
            raise ValueError("blob must be non-empty bytes")
        if type(purpose) is not str or _PURPOSE_RE.fullmatch(purpose) is None:
            raise ValueError("purpose must be a bounded ASCII identifier")
        import win32crypt

        entropy = hashlib.sha256(f"mikasa-dpapi:{purpose}".encode("utf-8")).digest()
        try:
            return win32crypt.CryptUnprotectData(
                blob, entropy, None, None, CRYPTPROTECT_UI_FORBIDDEN
            )[1]
        except Exception as exc:
            raise CryptoVaultError("DPAPI unwrap failed") from exc


# ---------------------------------------------------------------------------
# AES-256-GCM authenticated encryption envelope (snapshots & vault payloads)
# ---------------------------------------------------------------------------

def encrypt_bytes(plaintext: bytes, key: bytes, *, aad: bytes = b"") -> bytes:
    """Encrypt bytes using AES-256-GCM with random 96-bit nonce and version header."""
    if type(plaintext) is not bytes:
        raise TypeError("plaintext must be bytes")
    if type(key) is not bytes or len(key) != KEY_LEN:
        raise ValueError(f"key must be exactly {KEY_LEN} bytes")
    if type(aad) is not bytes:
        raise TypeError("aad must be bytes")
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise BackendUnavailableError("cryptography package is required for AES-256-GCM") from exc

    nonce = secrets.token_bytes(NONCE_LEN)
    ct = AESGCM(key).encrypt(nonce, plaintext, ENVELOPE_MAGIC + aad)
    return ENVELOPE_MAGIC + nonce + ct


def decrypt_bytes(envelope: bytes, key: bytes, *, aad: bytes = b"") -> bytes:
    """Authenticate and decrypt an AES-256-GCM envelope produced by encrypt_bytes."""
    if type(envelope) is not bytes:
        raise TypeError("envelope must be bytes")
    if type(key) is not bytes or len(key) != KEY_LEN:
        raise ValueError(f"key must be exactly {KEY_LEN} bytes")
    if type(aad) is not bytes:
        raise TypeError("aad must be bytes")
    min_len = len(ENVELOPE_MAGIC) + NONCE_LEN + 16
    if len(envelope) < min_len or not envelope.startswith(ENVELOPE_MAGIC):
        raise CryptoVaultError("invalid or truncated encryption envelope")
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise BackendUnavailableError("cryptography package is required for AES-256-GCM") from exc

    nonce_start = len(ENVELOPE_MAGIC)
    nonce = envelope[nonce_start : nonce_start + NONCE_LEN]
    ct = envelope[nonce_start + NONCE_LEN :]
    try:
        return AESGCM(key).decrypt(nonce, ct, ENVELOPE_MAGIC + aad)
    except Exception as exc:
        raise CryptoVaultError("decryption or authentication failed") from exc


# ---------------------------------------------------------------------------
# mTLS X.509 certificate authority & device certificate verification
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CertBundle:
    """X.509 certificate and PKCS#8 private key PEM bytes.

    WARNING: ``key_pem`` is unencrypted in memory (PKCS#8 NoEncryption). Always
    wrap ``key_pem`` with an OS keystore (e.g. DPAPI / Android Keystore) before
    writing it to persistent storage.
    """

    cert_pem: bytes
    key_pem: bytes
    fingerprint_sha256: str


def _require_cryptography():
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
        return x509, hashes, serialization, ec, ExtendedKeyUsageOID, NameOID
    except ImportError as exc:
        raise BackendUnavailableError("cryptography package is required for mTLS X.509") from exc


def generate_local_ca(*, common_name: str = "MIKASA Local Device CA", valid_days: int = 365) -> CertBundle:
    if type(valid_days) is not int or not (1 <= valid_days <= 3650):
        raise ValueError("valid_days must be an int in 1..3650")
    x509, hashes, serialization, ec, _EKU, NameOID = _require_cryptography()

    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=valid_days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=False,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return CertBundle(cert_pem=cert_pem, key_pem=key_pem, fingerprint_sha256=cert.fingerprint(hashes.SHA256()).hex())


def issue_device_cert(
    ca: CertBundle,
    *,
    device_id: str,
    valid_days: int = 90,
) -> CertBundle:
    if type(device_id) is not str or _DEVICE_ID_RE.fullmatch(device_id) is None:
        raise ValueError("device_id must match [A-Za-z0-9._-]{1,128}")
    if type(valid_days) is not int or not (1 <= valid_days <= 365):
        raise ValueError("valid_days must be an int in 1..365")
    x509, hashes, serialization, ec, EKU, NameOID = _require_cryptography()

    ca_cert = x509.load_pem_x509_certificate(ca.cert_pem)
    ca_key = serialization.load_pem_private_key(ca.key_pem, password=None)
    dev_key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    san_uri = f"urn:mikasa:device:{device_id}"
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, device_id)]))
        .issuer_name(ca_cert.subject)
        .public_key(dev_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=valid_days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=False,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([EKU.CLIENT_AUTH]), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.UniformResourceIdentifier(san_uri)]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = dev_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return CertBundle(cert_pem=cert_pem, key_pem=key_pem, fingerprint_sha256=cert.fingerprint(hashes.SHA256()).hex())


def verify_device_mtls_cert(
    ca_cert_pem: bytes,
    device_cert_pem: bytes,
    *,
    expected_device_id: str,
    now_utc: datetime | None = None,
    revoked_fingerprints: Collection[str] = (),
    is_revoked: Callable[[str], bool] | None = None,
) -> str:
    """Verify device certificate against pinned CA, CA/leaf constraints, EKU, validity, SAN, and revocation."""
    if type(expected_device_id) is not str or _DEVICE_ID_RE.fullmatch(expected_device_id) is None:
        raise CryptoVaultError("invalid expected_device_id")
    x509, hashes, _ser, _ec, EKU, _OID = _require_cryptography()
    if now_utc is None:
        check_time = datetime.now(timezone.utc)
    else:
        if now_utc.tzinfo is None or now_utc.utcoffset() is None:
            raise CryptoVaultError("now_utc must be timezone-aware")
        check_time = now_utc.astimezone(timezone.utc)

    try:
        ca_cert = x509.load_pem_x509_certificate(ca_cert_pem)
        dev_cert = x509.load_pem_x509_certificate(device_cert_pem)
    except Exception as exc:
        raise CryptoVaultError("invalid certificate PEM") from exc

    # Verify pinned CA properties and validity window first.
    if not (ca_cert.not_valid_before_utc <= check_time <= ca_cert.not_valid_after_utc):
        raise CryptoVaultError("pinned CA certificate is expired or not yet valid")
    try:
        ca_bc = ca_cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        if not ca_bc.ca:
            raise CryptoVaultError("pinned CA certificate lacks BasicConstraints CA=True")
        ca_ku = ca_cert.extensions.get_extension_for_class(x509.KeyUsage).value
        if not ca_ku.key_cert_sign:
            raise CryptoVaultError("pinned CA certificate lacks key_cert_sign KeyUsage")
    except x509.ExtensionNotFound as exc:
        raise CryptoVaultError("pinned CA certificate missing required X.509 extension") from exc

    if dev_cert.issuer != ca_cert.subject:
        raise CryptoVaultError("certificate issuer does not match pinned CA")
    if not (dev_cert.not_valid_before_utc <= check_time <= dev_cert.not_valid_after_utc):
        raise CryptoVaultError("device certificate is expired or not yet valid")
    try:
        dev_cert.verify_directly_issued_by(ca_cert)
    except Exception as exc:
        raise CryptoVaultError("device certificate signature verification failed") from exc

    try:
        bc = dev_cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        if bc.ca:
            raise CryptoVaultError("device certificate must not be a CA")
        ku = dev_cert.extensions.get_extension_for_class(x509.KeyUsage).value
        if not ku.digital_signature:
            raise CryptoVaultError("device certificate lacks digital_signature KeyUsage")
        eku = dev_cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        if EKU.CLIENT_AUTH not in eku:
            raise CryptoVaultError("device certificate lacks clientAuth EKU")
        san = dev_cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        uris = san.get_values_for_type(x509.UniformResourceIdentifier)
        dns_names = san.get_values_for_type(x509.DNSName)
        ip_addrs = san.get_values_for_type(x509.IPAddress)
    except x509.ExtensionNotFound as exc:
        raise CryptoVaultError("device certificate missing required X.509 extension") from exc

    expected_uri = f"urn:mikasa:device:{expected_device_id}"
    if uris != [expected_uri] or dns_names or ip_addrs:
        raise CryptoVaultError("device certificate SAN must contain only the expected device URI")

    fingerprint = dev_cert.fingerprint(hashes.SHA256()).hex()
    if fingerprint in revoked_fingerprints:
        raise CryptoVaultError("device certificate is revoked")
    if is_revoked is not None and is_revoked(fingerprint):
        raise CryptoVaultError("device certificate is revoked")
    return fingerprint


# ---------------------------------------------------------------------------
# SQLCipher encrypted SQLite connection factory
# ---------------------------------------------------------------------------

def open_encrypted_sqlite(db_path: Path | str, key: bytes):
    """Open a SQLCipher-encrypted SQLite database using a raw 256-bit key.

    Fails closed if ``sqlcipher3`` is unavailable or if the key is wrong.
    Enforces rollback journaling (``DELETE``), ``secure_delete=ON``,
    ``foreign_keys=ON``, and ``cipher_memory_security=ON``.
    """
    if type(key) is not bytes or len(key) != KEY_LEN:
        raise ValueError(f"SQLCipher raw key must be exactly {KEY_LEN} bytes")
    if not isinstance(db_path, (Path, str)):
        raise ValueError("db_path must be a Path or str")
    raw_path = str(db_path)
    if not raw_path or "\x00" in raw_path or ".." in Path(raw_path).parts:
        raise CryptoVaultError("unsafe SQLCipher db_path")
    p = Path(raw_path)
    if p.is_symlink():
        raise CryptoVaultError("refusing to open symlink as SQLCipher database")
    try:
        import sqlcipher3
    except ImportError as exc:
        raise BackendUnavailableError("sqlcipher3 package is required for encrypted SQLite") from exc

    conn = sqlcipher3.connect(raw_path)
    try:
        hex_key = key.hex()
        conn.execute(f"PRAGMA key = \"x'{hex_key}'\"")
        conn.execute("PRAGMA cipher_memory_security = ON")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute("PRAGMA journal_mode = DELETE")
        # Force header decrypt immediately so wrong keys fail closed on open.
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return conn
    except Exception as exc:
        conn.close()
        raise CryptoVaultError("failed to open or decrypt SQLCipher database") from exc
