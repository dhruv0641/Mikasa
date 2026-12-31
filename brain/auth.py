"""Authentication boundary and M1 synthetic local adapter."""

from collections.abc import Mapping
from dataclasses import dataclass
import hmac
import re
import sqlite3
from typing import Protocol

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_MAX_HEADER_LEN = 512
_AUTH_FAILED_MSG = "authentication failed"


class AuthError(Exception):
    """Generic non-leaking authentication failure."""

    def __init__(self, message: str = _AUTH_FAILED_MSG) -> None:
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class Principal:
    device_id: str
    session_id: str
    policy_version: int


class AuthPort(Protocol):
    def authenticate(
        self,
        headers: Mapping[str, str],
        conn: sqlite3.Connection,
    ) -> Principal: ...


def _is_valid_token(value: object) -> bool:
    return (
        type(value) is str
        and 0 < len(value) <= _MAX_HEADER_LEN
        and value == value.strip()
        and _CTRL_RE.search(value) is None
    )


def _extract_headers(headers: Mapping[str, str]) -> dict[str, str]:
    if not isinstance(headers, Mapping):
        raise AuthError()
    normalized: dict[str, str] = {}
    for key, value in headers.items():
        if (
            type(key) is not str
            or type(value) is not str
            or not key
            or not key.isascii()
            or key != key.strip()
            or _CTRL_RE.search(key) is not None
        ):
            raise AuthError()
        low = key.lower()
        if low in normalized:
            raise AuthError()
        normalized[low] = value
    return normalized


class SyntheticLocalAuthAdapter:
    """M1 test-only bearer adapter. Disabled by default."""

    def __init__(
        self,
        tokens: Mapping[str, tuple[str, str]] | None = None,
        *,
        allow_synthetic_auth: bool = False,
    ) -> None:
        if type(allow_synthetic_auth) is not bool:
            raise TypeError("allow_synthetic_auth must be a bool")
        self._allow_synthetic_auth = allow_synthetic_auth
        entries: list[tuple[bytes, str, str]] = []
        if tokens is not None:
            if not isinstance(tokens, Mapping):
                raise TypeError("tokens must be a mapping of token -> (device_id, session_id)")
            for token, binding in tokens.items():
                if (
                    not _is_valid_token(token)
                    or type(binding) is not tuple
                    or len(binding) != 2
                    or not _is_valid_token(binding[0])
                    or not _is_valid_token(binding[1])
                ):
                    raise ValueError("invalid synthetic token binding")
                entries.append((token.encode("utf-8"), binding[0], binding[1]))
        self._tokens = tuple(entries)

    def __repr__(self) -> str:
        return (
            f"SyntheticLocalAuthAdapter("
            f"allow_synthetic_auth={self._allow_synthetic_auth!r}, "
            f"token_count={len(self._tokens)})"
        )

    def authenticate(
        self,
        headers: Mapping[str, str],
        conn: sqlite3.Connection,
    ) -> Principal:
        if self._allow_synthetic_auth is not True:
            raise AuthError()
        if not isinstance(conn, sqlite3.Connection):
            raise AuthError()

        norm = _extract_headers(headers)
        device_id = norm.get("x-mikasa-device-id")
        auth_header = norm.get("authorization")
        if not _is_valid_token(device_id) or not _is_valid_token(auth_header):
            raise AuthError()

        parts = auth_header.split(" ")
        if len(parts) != 2 or parts[0].lower() != "bearer" or not _is_valid_token(parts[1]):
            raise AuthError()
        candidate_bytes = parts[1].encode("utf-8")
        device_bytes = device_id.encode("utf-8")

        # Compare against every entry without early exit to avoid index timing leaks.
        matched_device: str | None = None
        matched_session: str | None = None
        for stored_token, bound_device, bound_session in self._tokens:
            if hmac.compare_digest(candidate_bytes, stored_token):
                matched_device = bound_device
                matched_session = bound_session

        if matched_device is None or matched_session is None:
            raise AuthError()
        if not hmac.compare_digest(device_bytes, matched_device.encode("utf-8")):
            raise AuthError()

        row = conn.execute(
            "SELECT revoked_ms, policy_version FROM device WHERE id = ?",
            (matched_device,),
        ).fetchone()
        if row is None:
            raise AuthError()
        revoked_ms, policy_version = row
        if revoked_ms is not None or type(policy_version) is not int or policy_version < 1:
            raise AuthError()

        return Principal(
            device_id=matched_device,
            session_id=matched_session,
            policy_version=policy_version,
        )


class MtlsDeviceAuthAdapter:
    """Production-boundary AuthPort backed by pinned CA mTLS device certificate verification.

    Expects the TLS terminator (same-host reverse proxy / mTLS listener) to pass
    the verified peer certificate PEM via ``peer_cert_pem`` or a trusted
    internal header mapping entry. Never trusts unverified client-supplied
    ``X-Mikasa-Device-Id`` alone. Fails closed if ``cryptography`` is absent,
    cert validation fails, device is missing/revoked, or policy version is invalid.
    """

    def __init__(
        self,
        ca_cert_pem: bytes,
        *,
        revoked_fingerprints: frozenset[str] = frozenset(),
        cert_header_name: str = "x-mikasa-peer-cert-pem",
        allow_proxy_cert_header: bool = False,
    ) -> None:
        if type(ca_cert_pem) is not bytes or not ca_cert_pem:
            raise ValueError("ca_cert_pem must be non-empty bytes")
        if type(cert_header_name) is not str or not cert_header_name.strip():
            raise ValueError("cert_header_name must be a non-empty string")
        if type(allow_proxy_cert_header) is not bool:
            raise TypeError("allow_proxy_cert_header must be a bool")
        self._ca_cert_pem = ca_cert_pem
        self._revoked_fingerprints = frozenset(fp.strip().lower() for fp in revoked_fingerprints)
        self._cert_header = cert_header_name.strip().lower()
        self._allow_proxy_cert_header = allow_proxy_cert_header

    def authenticate(
        self,
        headers: Mapping[str, str],
        conn: sqlite3.Connection,
    ) -> Principal:
        if self._allow_proxy_cert_header is not True:
            raise AuthError()
        if not isinstance(conn, sqlite3.Connection):
            raise AuthError()
        norm = _extract_headers(headers)
        device_id = norm.get("x-mikasa-device-id")
        session_id = norm.get("x-mikasa-session-id")
        cert_pem_raw = norm.get(self._cert_header)
        if not _is_valid_token(device_id) or not _is_valid_token(session_id):
            raise AuthError()
        if (
            type(cert_pem_raw) is not str
            or not cert_pem_raw.strip()
            or len(cert_pem_raw) > 16_384
            or not cert_pem_raw.isascii()
        ):
            raise AuthError()
        # Normalize escaped newlines passed by some loopback TLS terminators.
        normalized_pem = cert_pem_raw.replace("\\n", "\n")
        if any(ord(ch) < 32 and ch not in ("\n", "\r") or ord(ch) == 127 for ch in normalized_pem):
            raise AuthError()
        cert_pem = normalized_pem.encode("ascii")

        from brain.crypto_vault import CryptoVaultError, verify_device_mtls_cert

        try:
            fingerprint = verify_device_mtls_cert(
                self._ca_cert_pem,
                cert_pem,
                expected_device_id=device_id,  # type: ignore[arg-type]
                revoked_fingerprints=self._revoked_fingerprints,
            )
        except CryptoVaultError as exc:
            raise AuthError() from exc

        row = conn.execute(
            "SELECT key_ref, revoked_ms, policy_version FROM device WHERE id = ?",
            (device_id,),
        ).fetchone()
        if row is None:
            raise AuthError()
        key_ref, revoked_ms, policy_version = row
        if revoked_ms is not None or type(policy_version) is not int or policy_version < 1:
            raise AuthError()
        if type(key_ref) is not str:
            raise AuthError()
        key_ref_bytes = key_ref.lower().encode("utf-8")
        fp_bytes = fingerprint.encode("ascii")
        if not (
            hmac.compare_digest(key_ref_bytes, fp_bytes)
            or hmac.compare_digest(key_ref_bytes, b"sha256:" + fp_bytes)
        ):
            raise AuthError()

        return Principal(
            device_id=device_id,  # type: ignore[arg-type]
            session_id=session_id,  # type: ignore[arg-type]
            policy_version=policy_version,
        )
