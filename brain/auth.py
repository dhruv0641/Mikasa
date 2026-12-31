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
