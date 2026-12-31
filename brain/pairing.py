"""Local device pairing, short-lived revocable session, and 2FA challenge contract.

Pure stdlib implementation for M4/SEC-03. Uses one-time cryptographic challenges,
HMAC-SHA256 verification (constant-time), short revocable sessions, and explicit
2FA proof verification for enrollment, administration, and recovery.

WARNING: Real production transport still requires mutual TLS (mTLS) with
OS-protected hardware/keystore per-device keys (Android Keystore / Windows DPAPI).
This module enforces the pairing and session state machine locally.
"""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import hmac
import re
import secrets

DEFAULT_CHALLENGE_TTL_MS = 60_000
DEFAULT_SESSION_TTL_MS = 900_000  # 15 minutes
MAX_SESSION_TTL_MS = 3_600_000  # 1 hour max
MAX_2FA_PROOF_TTL_MS = 60_000
MAX_CHALLENGES_PER_DEVICE = 8
MAX_SESSIONS_PER_DEVICE = 8
MAX_RAW_TOKEN_LEN = 256
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class PairingError(Exception):
    """Base error for pairing, session, or 2FA proof failures."""


def _require_id(value: object, field: str) -> str:
    if type(value) is not str or not value or value != value.strip() or len(value) > 128:
        raise ValueError(f"{field} must be a non-empty bounded identifier")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field} must not contain control characters")
    return value


def _require_int(value: object, field: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{field} must be an int >= {minimum}")
    return value


@dataclass(frozen=True, slots=True)
class PairingChallenge:
    challenge_id: str
    device_id: str
    nonce_hex: str
    issued_ms: int
    expires_ms: int


@dataclass(frozen=True, slots=True)
class DeviceSession:
    session_id: str
    device_id: str
    token_hash: str
    policy_version: int
    issued_ms: int
    expires_ms: int
    revoked: bool = False


class LocalPairingService:
    """In-memory single-use challenge and short revocable session manager."""

    def __init__(self, *, master_secret: bytes | None = None) -> None:
        if master_secret is not None:
            if type(master_secret) is not bytes or len(master_secret) < 32:
                raise ValueError("master_secret must be at least 32 bytes")
            self._secret = master_secret
        else:
            self._secret = secrets.token_bytes(32)
        self._challenges: dict[str, PairingChallenge] = {}
        self._used_challenges: dict[str, int] = {}
        self._sessions: dict[str, DeviceSession] = {}
        self._revoked_devices: set[str] = set()

    def _prune(self, now_ms: int) -> None:
        expired_cids = [cid for cid, ch in self._challenges.items() if now_ms >= ch.expires_ms]
        for cid in expired_cids:
            self._challenges.pop(cid, None)
        expired_used = [cid for cid, exp in self._used_challenges.items() if now_ms >= exp]
        for cid in expired_used:
            self._used_challenges.pop(cid, None)
        expired_sids = [sid for sid, sess in self._sessions.items() if now_ms >= sess.expires_ms]
        for sid in expired_sids:
            self._sessions.pop(sid, None)

    def issue_challenge(
        self,
        device_id: str,
        *,
        now_ms: int,
        ttl_ms: int = DEFAULT_CHALLENGE_TTL_MS,
    ) -> PairingChallenge:
        dev = _require_id(device_id, "device_id")
        now = _require_int(now_ms, "now_ms")
        ttl = _require_int(ttl_ms, "ttl_ms", minimum=1)
        if ttl > DEFAULT_CHALLENGE_TTL_MS:
            raise ValueError("challenge ttl_ms exceeds maximum 60000 ms")
        if dev in self._revoked_devices:
            raise PairingError("device is revoked")

        self._prune(now)
        active_for_dev = sum(1 for ch in self._challenges.values() if ch.device_id == dev)
        if active_for_dev >= MAX_CHALLENGES_PER_DEVICE:
            raise PairingError("too many active pairing challenges for device")

        cid = secrets.token_hex(16)
        nonce = secrets.token_hex(32)
        challenge = PairingChallenge(
            challenge_id=cid,
            device_id=dev,
            nonce_hex=nonce,
            issued_ms=now,
            expires_ms=now + ttl,
        )
        self._challenges[cid] = challenge
        return challenge

    def verify_pairing_and_issue_session(
        self,
        challenge_id: str,
        device_id: str,
        response_mac_hex: str,
        *,
        device_key_material: bytes,
        two_factor_verified: bool,
        policy_version: int,
        now_ms: int,
        session_ttl_ms: int = DEFAULT_SESSION_TTL_MS,
    ) -> tuple[DeviceSession, str]:
        """Verify one-time challenge + 2FA proof and issue a short revocable session."""
        cid = _require_id(challenge_id, "challenge_id")
        dev = _require_id(device_id, "device_id")
        now = _require_int(now_ms, "now_ms")
        pv = _require_int(policy_version, "policy_version", minimum=1)
        ttl = _require_int(session_ttl_ms, "session_ttl_ms", minimum=1)
        if ttl > MAX_SESSION_TTL_MS:
            raise ValueError("session_ttl_ms exceeds maximum 3600000 ms")
        if two_factor_verified is not True:
            raise PairingError("2FA proof is mandatory for device enrollment")
        if type(device_key_material) is not bytes or len(device_key_material) < 32:
            raise PairingError("device key material must be at least 32 bytes")
        if type(response_mac_hex) is not str or _HEX64_RE.fullmatch(response_mac_hex.lower()) is None:
            raise PairingError("malformed challenge response")
        if dev in self._revoked_devices:
            raise PairingError("device is revoked")
        self._prune(now)
        if cid in self._used_challenges:
            raise PairingError("challenge already used")
        challenge = self._challenges.pop(cid, None)
        if challenge is None or challenge.device_id != dev:
            raise PairingError("unknown or mismatched challenge")
        self._used_challenges[cid] = challenge.expires_ms
        if now < challenge.issued_ms:
            raise PairingError("clock moved backwards relative to challenge")
        if now >= challenge.expires_ms:
            raise PairingError("challenge expired")

        expected = hmac.new(
            device_key_material,
            f"{cid}:{dev}:{challenge.nonce_hex}".encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, response_mac_hex.lower()):
            raise PairingError("invalid challenge proof")

        active_sessions = sum(
            1 for s in self._sessions.values() if s.device_id == dev and not s.revoked
        )
        if active_sessions >= MAX_SESSIONS_PER_DEVICE:
            raise PairingError("too many active sessions for device")

        raw_token = secrets.token_urlsafe(32)
        token_hash = self._hash_token(raw_token)
        session = DeviceSession(
            session_id=secrets.token_hex(16),
            device_id=dev,
            token_hash=token_hash,
            policy_version=pv,
            issued_ms=now,
            expires_ms=now + ttl,
            revoked=False,
        )
        self._sessions[session.session_id] = session
        return session, raw_token

    def _hash_token(self, raw_token: str) -> str:
        return hmac.new(self._secret, raw_token.encode("utf-8"), hashlib.sha256).hexdigest()

    def validate_session(
        self,
        session_id: str,
        device_id: str,
        raw_token: str,
        *,
        expected_policy_version: int,
        now_ms: int,
    ) -> DeviceSession:
        sid = _require_id(session_id, "session_id")
        dev = _require_id(device_id, "device_id")
        now = _require_int(now_ms, "now_ms")
        epv = _require_int(expected_policy_version, "expected_policy_version", minimum=1)
        if type(raw_token) is not str or not raw_token or len(raw_token) > MAX_RAW_TOKEN_LEN:
            raise PairingError("missing or oversized session token")
        if dev in self._revoked_devices:
            raise PairingError("device is revoked")
        session = self._sessions.get(sid)
        if session is None or session.revoked or session.device_id != dev:
            raise PairingError("invalid or revoked session")
        if now < session.issued_ms:
            raise PairingError("clock moved backwards relative to session")
        if now >= session.expires_ms:
            raise PairingError("session expired")
        if session.policy_version != epv:
            raise PairingError("session policy version is stale")
        presented_hash = self._hash_token(raw_token)
        if not hmac.compare_digest(session.token_hash, presented_hash):
            raise PairingError("invalid session token")
        return session

    def revoke_session(self, session_id: str) -> None:
        sid = _require_id(session_id, "session_id")
        existing = self._sessions.get(sid)
        if existing is None or existing.revoked:
            return
        self._sessions[sid] = DeviceSession(
            session_id=existing.session_id,
            device_id=existing.device_id,
            token_hash=existing.token_hash,
            policy_version=existing.policy_version,
            issued_ms=existing.issued_ms,
            expires_ms=existing.expires_ms,
            revoked=True,
        )

    def revoke_device(self, device_id: str) -> int:
        """Permanently revoke a device, its pending challenges, and all active sessions."""
        dev = _require_id(device_id, "device_id")
        self._revoked_devices.add(dev)
        pending_cids = [cid for cid, ch in self._challenges.items() if ch.device_id == dev]
        for cid in pending_cids:
            self._challenges.pop(cid, None)
        revoked_count = 0
        for sid, session in list(self._sessions.items()):
            if session.device_id == dev and not session.revoked:
                self.revoke_session(sid)
                revoked_count += 1
        return revoked_count


def require_owner_2fa_proof(
    action: str,
    proof: Mapping[str, object] | None,
    *,
    expected_device_id: str,
    now_ms: int,
    used_refs: set[str] | None = None,
) -> None:
    """Validate structured owner 2FA proof (voice alone grants nothing)."""
    _require_id(action, "action")
    _require_id(expected_device_id, "expected_device_id")
    now = _require_int(now_ms, "now_ms")
    if not isinstance(proof, Mapping):
        raise PairingError("2FA proof required")
    if proof.get("method") not in ("biometric", "hardware_key", "totp"):
        raise PairingError("voice or unverified factor cannot satisfy 2FA")
    if proof.get("verified") is not True:
        raise PairingError("2FA proof not verified")
    if proof.get("device_id") != expected_device_id:
        raise PairingError("2FA proof device mismatch")
    if proof.get("action") != action:
        raise PairingError("2FA proof action mismatch")
    expires_ms = proof.get("expires_ms")
    if type(expires_ms) is not int or now >= expires_ms:
        raise PairingError("2FA proof expired")
    if (expires_ms - now) > MAX_2FA_PROOF_TTL_MS:
        raise PairingError("2FA proof TTL exceeds maximum 60000 ms")
    if used_refs is not None:
        proof_ref = proof.get("assertion_ref")
        if type(proof_ref) is not str or not proof_ref or proof_ref in used_refs:
            raise PairingError("2FA assertion_ref missing or already used")
        used_refs.add(proof_ref)
