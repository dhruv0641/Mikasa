"""Local speech, OCR, and screen-grounding contract layer (M2/M3).

Pure in-memory contracts and synthetic test adapter. No real capture,
no disk persistence, no network, and no subprocess calls.
"""

from collections import deque
from dataclasses import dataclass
from enum import Enum
import math
import re
from typing import Final, Literal
import unicodedata

MAX_VOLATILE_FRAMES: Final[int] = 3
DEFAULT_FRAME_TTL_MS: Final[int] = 2000
DEFAULT_MAX_FRAME_BYTES: Final[int] = 8 * 1024 * 1024
DEFAULT_MAX_SNAPSHOT_AGE_MS: Final[int] = 5000
DEFAULT_MIN_CONFIDENCE: Final[float] = 0.75
SUPPORTED_LOCALES: Final[frozenset[str]] = frozenset({"gu-IN", "hi-IN", "en-IN", "mixed"})
VALID_TEXT_SOURCES: Final[frozenset[str]] = frozenset({"embedded", "ocr"})

TextSourceLiteral = Literal["embedded", "ocr"]

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_TOKEN_SPLIT_RE = re.compile(r"[\s./:\\_\-]+")

_SECURE_SURFACE_TOKENS = frozenset(
    {
        "flag_secure",
        "secure_surface",
        "lockscreen",
        "keyguard",
        "biometricprompt",
        "biometric",
    }
)
_SECURE_SURFACE_SUBSTRINGS = (
    "com.android.settings.password",
    "systemui.biometric",
    "flag_secure",
    "secure_surface",
    "lockscreen",
    "keyguard",
)

_WORK_PROFILE_TOKENS = frozenset(
    {
        "work_profile",
        "workprofile",
        "managed_profile",
        "managedprofile",
        "managedprovisioning",
        "work",
        "enterprise",
    }
)
_WORK_PROFILE_SUBSTRINGS = (
    "com.android.managedprovisioning",
    "work_profile",
    "managed_profile",
    "workprofile",
    ".work.",
)

_AUTHENTICATOR_TOKENS = frozenset(
    {
        "authenticator",
        "authenticator2",
        "authy",
        "freeotp",
        "aegis",
        "yubioath",
        "duo",
        "totp",
    }
)
_AUTHENTICATOR_SUBSTRINGS = (
    "google.android.apps.authenticator",
    "azure.authenticator",
    "freeotp",
    "yubioath",
    "authenticator",
    "authy",
    "aegis",
)

_PASSWORD_MANAGER_TOKENS = frozenset(
    {
        "password",
        "passwords",
        "passwordmanager",
        "bitwarden",
        "1password",
        "onepassword",
        "keepass",
        "keepassdx",
        "keepassxc",
        "lastpass",
        "dashlane",
        "enpass",
        "nordpass",
        "protonpass",
        "keychain",
        "credentialmanager",
        "autofill",
    }
)
_PASSWORD_MANAGER_SUBSTRINGS = (
    "bitwarden",
    "1password",
    "onepassword",
    "keepass",
    "lastpass",
    "dashlane",
    "enpass",
    "nordpass",
    "protonpass",
    "passwordmanager",
    "password_manager",
    "credentialmanager",
    "keychain",
)

_OTP_TOKENS = frozenset(
    {
        "otp",
        "hotp",
        "2fa",
        "mfa",
        "onetime",
        "verification",
    }
)
_OTP_SUBSTRINGS = (
    "one_time_password",
    "onetimepassword",
)

_BANKING_TOKENS = frozenset(
    {
        "bank",
        "banking",
        "netbanking",
        "upi",
        "paytm",
        "phonepe",
        "gpay",
        "bhim",
        "yono",
        "hdfc",
        "icici",
        "sbi",
        "axis",
        "kotak",
        "razorpay",
        "cred",
        "wallet",
        "imobile",
        "mobikwik",
        "freecharge",
        "paisa",
        "finance",
        "finserv",
        "paypal",
    }
)
_BANKING_SUBSTRINGS = (
    "netbanking",
    "mybank",
    "phonepe",
    "paytm",
    "gpay",
    "bhim",
    "upiapp",
    "razorpay",
    "mobikwik",
    "freecharge",
    "imobile",
    "banking",
)

_OTP_NOTIFICATION_RE = re.compile(
    r"(?:"
    r"\botp\b"
    r"|one[\s\-]?time[\s\-]?pass(?:word|code)"
    r"|verification\s+code"
    r"|security\s+code"
    r"|login\s+code"
    r"|auth(?:entication)?\s+code"
    r"|\b(?:2fa|mfa|totp|hotp|cvv|mpin|tpin)\b"
    r"|(?:atm|upi|card|bank)\s*pin"
    r"|passcode"
    r"|reset\s+code"
    r"|ઓટીપી"
    r"|ओटीपी"
    r"|પિન"
    r"|पिन"
    r"|પાસવર્ડ"
    r"|पासवर्ड"
    r"|કોડ"
    r"|कोड"
    r")",
    re.IGNORECASE,
)

_BANKING_NOTIFICATION_RE = re.compile(
    r"(?:"
    r"\b(?:debited|credited|spent|withdrawn|neft|rtgs|imps|ifsc|upi)\b"
    r"|\ba/c\b"
    r"|(?:account|acct|card)\s+(?:no\.?|number|ending|x{2,})"
    r"|bank\s+alert"
    r"|transaction\s+alert"
    r"|available\s+balance"
    r"|avl\.?\s*bal"
    r"|balance\s+is\s+(?:rs|inr|₹|\$)"
    r"|₹\s*\d"
    r"|બેંક"
    r"|बैंक"
    r"|ખાતું"
    r"|खाता"
    r"|વ્યવહાર"
    r"|लेनदेन"
    r")",
    re.IGNORECASE,
)


def _is_plain_int(value: object) -> bool:
    return type(value) is int


def _is_plain_bool(value: object) -> bool:
    return type(value) is bool


def _is_valid_id(value: object) -> bool:
    return (
        type(value) is str
        and bool(value)
        and value == value.strip()
        and _CTRL_RE.search(value) is None
    )


def _is_valid_confidence(value: object) -> bool:
    return (
        type(value) in (int, float)
        and math.isfinite(float(value))
        and 0.0 <= float(value) <= 1.0
    )


def _normalize_text(value: str) -> str:
    # Strip invisible Unicode format chars (Cf, e.g. ZWSP/ZWNJ/ZWJ/SHY) so bypasses fail,
    # while keeping combining marks (M*) intact for Gujarati and Hindi scripts.
    normalized = unicodedata.normalize("NFKC", value)
    stripped = "".join(ch for ch in normalized if unicodedata.category(ch) != "Cf")
    return stripped.strip().casefold()


def _normalize_app_id(value: str) -> str:
    return _normalize_text(value)


def _app_tokens(normalized_app_id: str) -> frozenset[str]:
    return frozenset(tok for tok in _TOKEN_SPLIT_RE.split(normalized_app_id) if tok)


class ExclusionReason(Enum):
    NONE = "none"
    BANKING = "banking"
    OTP = "otp"
    AUTHENTICATOR = "authenticator"
    PASSWORD_MANAGER = "password_manager"
    SECURE_SURFACE = "secure_surface"
    WORK_PROFILE = "work_profile"
    UNKNOWN_SENSITIVE = "unknown_sensitive"
    DEVICE_LOCKED = "device_locked"
    SESSION_REVOKED = "session_revoked"
    TARGET_CHANGED = "target_changed"
    MANUAL_STOP = "manual_stop"


@dataclass(frozen=True, slots=True)
class AppCheckResult:
    excluded: bool
    reason: ExclusionReason
    detail: str


@dataclass(frozen=True, slots=True)
class SessionStopResult:
    stopped: bool
    reason: ExclusionReason
    detail: str


@dataclass(frozen=True, slots=True)
class FrameMetadata:
    session_id: str
    app_id: str
    revision: int
    captured_ms: int
    byte_length: int


@dataclass(frozen=True, slots=True)
class VolatileFrame:
    session_id: str
    app_id: str
    revision: int
    captured_ms: int
    data: bytes

    def __repr__(self) -> str:
        return (
            f"VolatileFrame(session_id={self.session_id!r}, app_id={self.app_id!r}, "
            f"revision={self.revision}, captured_ms={self.captured_ms}, "
            f"byte_length={len(self.data)})"
        )


class _MutableFrameEntry:
    __slots__ = ("session_id", "app_id", "revision", "captured_ms", "data")

    def __init__(
        self,
        session_id: str,
        app_id: str,
        revision: int,
        captured_ms: int,
        data: bytes | bytearray,
    ) -> None:
        self.session_id = session_id
        self.app_id = app_id
        self.revision = revision
        self.captured_ms = captured_ms
        self.data = bytearray(data)

    def wipe(self) -> None:
        buf = self.data
        for idx in range(len(buf)):
            buf[idx] = 0
        buf.clear()
        self.session_id = ""
        self.app_id = ""
        self.revision = -1
        self.captured_ms = -1


class VolatileFrameBuffer:
    """Bounded in-memory volatile frame buffer with TTL expiry and wipe-on-clear."""

    def __init__(
        self,
        max_frames: int = MAX_VOLATILE_FRAMES,
        ttl_ms: int = DEFAULT_FRAME_TTL_MS,
        max_frame_bytes: int = DEFAULT_MAX_FRAME_BYTES,
    ) -> None:
        if not _is_plain_int(max_frames) or not (1 <= max_frames <= MAX_VOLATILE_FRAMES):
            raise ValueError(f"max_frames must be an int in 1..{MAX_VOLATILE_FRAMES}")
        if not _is_plain_int(ttl_ms) or ttl_ms <= 0:
            raise ValueError("ttl_ms must be a positive int")
        if not _is_plain_int(max_frame_bytes) or max_frame_bytes <= 0:
            raise ValueError("max_frame_bytes must be a positive int")
        self._max_frames = max_frames
        self._ttl_ms = ttl_ms
        self._max_frame_bytes = max_frame_bytes
        self._entries: deque[_MutableFrameEntry] = deque()

    @property
    def max_frames(self) -> int:
        return self._max_frames

    @property
    def ttl_ms(self) -> int:
        return self._ttl_ms

    def __len__(self) -> int:
        return len(self._entries)

    def __repr__(self) -> str:
        return (
            f"VolatileFrameBuffer(count={len(self._entries)}, "
            f"max_frames={self._max_frames}, ttl_ms={self._ttl_ms})"
        )

    def _prune_expired(self, now_ms: int) -> int:
        if not _is_plain_int(now_ms) or now_ms < 0:
            raise ValueError("now_ms must be a non-negative int")
        removed = 0
        kept: deque[_MutableFrameEntry] = deque()
        for entry in self._entries:
            age_ms = now_ms - entry.captured_ms
            if age_ms < 0 or age_ms >= self._ttl_ms:
                entry.wipe()
                removed += 1
            else:
                kept.append(entry)
        self._entries = kept
        return removed

    def push(
        self,
        session_id: str,
        app_id: str,
        revision: int,
        captured_ms: int,
        data: bytes | bytearray,
        *,
        now_ms: int,
    ) -> bool:
        """Store a bounded copy of raw frame bytes. Returns False if already expired."""
        if not _is_valid_id(session_id) or not _is_valid_id(app_id):
            raise ValueError("session_id and app_id must be valid non-empty strings")
        if not _is_plain_int(revision) or revision < 0:
            raise ValueError("revision must be a non-negative int")
        if not _is_plain_int(captured_ms) or captured_ms < 0:
            raise ValueError("captured_ms must be a non-negative int")
        if not _is_plain_int(now_ms) or now_ms < 0:
            raise ValueError("now_ms must be a non-negative int")
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("data must be bytes or bytearray")
        if len(data) > self._max_frame_bytes:
            raise ValueError("frame exceeds max_frame_bytes")

        self._prune_expired(now_ms)
        age_ms = now_ms - captured_ms
        if age_ms < 0 or age_ms >= self._ttl_ms:
            return False

        while len(self._entries) >= self._max_frames:
            evicted = self._entries.popleft()
            evicted.wipe()

        self._entries.append(
            _MutableFrameEntry(session_id, app_id, revision, captured_ms, data)
        )
        return True

    def get_latest(self, now_ms: int) -> VolatileFrame | None:
        self._prune_expired(now_ms)
        if not self._entries:
            return None
        entry = self._entries[-1]
        return VolatileFrame(
            session_id=entry.session_id,
            app_id=entry.app_id,
            revision=entry.revision,
            captured_ms=entry.captured_ms,
            data=bytes(entry.data),
        )

    def list_metadata(self, now_ms: int) -> tuple[FrameMetadata, ...]:
        self._prune_expired(now_ms)
        return tuple(
            FrameMetadata(
                session_id=entry.session_id,
                app_id=entry.app_id,
                revision=entry.revision,
                captured_ms=entry.captured_ms,
                byte_length=len(entry.data),
            )
            for entry in self._entries
        )

    def size(self, now_ms: int) -> int:
        self._prune_expired(now_ms)
        return len(self._entries)

    def clear(self) -> int:
        """Zero every buffered byte array and drop all references immediately."""
        cleared = len(self._entries)
        while self._entries:
            entry = self._entries.popleft()
            entry.wipe()
        return cleared


class ExcludedAppGuard:
    """Blocks excluded/sensitive apps and halts active capture sessions fail-closed."""

    def __init__(
        self,
        extra_excluded_apps: frozenset[str] | tuple[str, ...] = (),
        *,
        allowed_apps: frozenset[str] | tuple[str, ...] | None = None,
    ) -> None:
        if not isinstance(extra_excluded_apps, (frozenset, tuple)):
            raise TypeError("extra_excluded_apps must be a frozenset or tuple of strings")
        normalized_extra: set[str] = set()
        for app_id in extra_excluded_apps:
            if not _is_valid_id(app_id):
                raise ValueError("extra_excluded_apps entries must be valid non-empty strings")
            normalized_extra.add(_normalize_app_id(app_id))
        self._extra_excluded = frozenset(normalized_extra)

        if allowed_apps is None:
            self._allowed_apps: frozenset[str] | None = None
        else:
            if not isinstance(allowed_apps, (frozenset, tuple)):
                raise TypeError("allowed_apps must be a frozenset, tuple, or None")
            normalized_allowed: set[str] = set()
            for app_id in allowed_apps:
                if not _is_valid_id(app_id):
                    raise ValueError("allowed_apps entries must be valid non-empty strings")
                normalized_allowed.add(_normalize_app_id(app_id))
            self._allowed_apps = frozenset(normalized_allowed)

        self._active_session_id: str | None = None
        self._active_app_id: str | None = None

    @property
    def active_session_id(self) -> str | None:
        return self._active_session_id

    @property
    def active_app_id(self) -> str | None:
        return self._active_app_id

    def check_app(
        self,
        app_id: str,
        *,
        is_secure_surface: bool = False,
        is_work_profile: bool = False,
        flag_secure: bool = False,
        is_unknown_sensitive: bool = False,
    ) -> AppCheckResult:
        """Classify an app/surface for capture, OCR, or notification reading."""
        if (
            not _is_plain_bool(is_secure_surface)
            or not _is_plain_bool(is_work_profile)
            or not _is_plain_bool(flag_secure)
            or not _is_plain_bool(is_unknown_sensitive)
        ):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.UNKNOWN_SENSITIVE,
                detail="invalid surface or profile flag",
            )
        if not _is_valid_id(app_id):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.UNKNOWN_SENSITIVE,
                detail="invalid or empty app_id",
            )
        if is_unknown_sensitive:
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.UNKNOWN_SENSITIVE,
                detail="app sensitivity unknown; fail-closed",
            )
        if is_secure_surface or flag_secure:
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.SECURE_SURFACE,
                detail="secure surface (FLAG_SECURE)",
            )
        if is_work_profile:
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.WORK_PROFILE,
                detail="work profile excluded",
            )

        norm = _normalize_app_id(app_id)
        tokens = _app_tokens(norm)

        if norm in self._extra_excluded:
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.UNKNOWN_SENSITIVE,
                detail="explicitly excluded app",
            )
        if (tokens & _SECURE_SURFACE_TOKENS) or any(s in norm for s in _SECURE_SURFACE_SUBSTRINGS):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.SECURE_SURFACE,
                detail="secure surface package",
            )
        if (tokens & _WORK_PROFILE_TOKENS) or any(s in norm for s in _WORK_PROFILE_SUBSTRINGS):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.WORK_PROFILE,
                detail="work profile package",
            )
        if (tokens & _AUTHENTICATOR_TOKENS) or any(s in norm for s in _AUTHENTICATOR_SUBSTRINGS):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.AUTHENTICATOR,
                detail="authenticator app excluded",
            )
        if (tokens & _PASSWORD_MANAGER_TOKENS) or any(s in norm for s in _PASSWORD_MANAGER_SUBSTRINGS):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.PASSWORD_MANAGER,
                detail="password manager excluded",
            )
        if (tokens & _OTP_TOKENS) or any(s in norm for s in _OTP_SUBSTRINGS):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.OTP,
                detail="otp app excluded",
            )
        if (tokens & _BANKING_TOKENS) or any(s in norm for s in _BANKING_SUBSTRINGS):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.BANKING,
                detail="banking or payment app excluded",
            )
        if self._allowed_apps is not None and norm not in self._allowed_apps:
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.UNKNOWN_SENSITIVE,
                detail="app not in explicit allowlist",
            )

        return AppCheckResult(
            excluded=False,
            reason=ExclusionReason.NONE,
            detail="allowed",
        )

    def start_session(
        self,
        session_id: str,
        app_id: str,
        *,
        is_secure_surface: bool = False,
        is_work_profile: bool = False,
        flag_secure: bool = False,
        device_locked: bool = False,
        session_revoked: bool = False,
    ) -> AppCheckResult:
        """Authorize and start a single-app capture session."""
        if not _is_plain_bool(device_locked) or not _is_plain_bool(session_revoked):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.UNKNOWN_SENSITIVE,
                detail="invalid session flag",
            )
        if device_locked:
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.DEVICE_LOCKED,
                detail="device is locked",
            )
        if session_revoked:
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.SESSION_REVOKED,
                detail="session is revoked",
            )
        if not _is_valid_id(session_id):
            return AppCheckResult(
                excluded=True,
                reason=ExclusionReason.UNKNOWN_SENSITIVE,
                detail="invalid or empty session_id",
            )
        check = self.check_app(
            app_id,
            is_secure_surface=is_secure_surface,
            is_work_profile=is_work_profile,
            flag_secure=flag_secure,
        )
        if check.excluded:
            return check
        self._active_session_id = session_id
        self._active_app_id = _normalize_app_id(app_id)
        return check

    def stop_session(
        self,
        reason: ExclusionReason = ExclusionReason.MANUAL_STOP,
        *,
        frame_buffer: VolatileFrameBuffer | None = None,
    ) -> SessionStopResult:
        """Stop the active session immediately and wipe any attached frame buffer."""
        self._active_session_id = None
        self._active_app_id = None
        if frame_buffer is not None:
            frame_buffer.clear()
        return SessionStopResult(stopped=True, reason=reason, detail=f"stopped:{reason.value}")

    def check_active_session(
        self,
        session_id: str,
        app_id: str,
        *,
        device_locked: bool = False,
        session_revoked: bool = False,
        is_secure_surface: bool = False,
        is_work_profile: bool = False,
        flag_secure: bool = False,
        frame_buffer: VolatileFrameBuffer | None = None,
    ) -> SessionStopResult:
        """Verify active session invariants; stops immediately and clears buffer on breach."""
        if not _is_plain_bool(device_locked) or not _is_plain_bool(session_revoked):
            return self.stop_session(ExclusionReason.UNKNOWN_SENSITIVE, frame_buffer=frame_buffer)
        if self._active_session_id is None or self._active_app_id is None:
            if frame_buffer is not None:
                frame_buffer.clear()
            return SessionStopResult(
                stopped=True,
                reason=ExclusionReason.SESSION_REVOKED,
                detail="no active session",
            )
        if device_locked:
            return self.stop_session(ExclusionReason.DEVICE_LOCKED, frame_buffer=frame_buffer)
        if session_revoked:
            return self.stop_session(ExclusionReason.SESSION_REVOKED, frame_buffer=frame_buffer)
        check = self.check_app(
            app_id,
            is_secure_surface=is_secure_surface,
            is_work_profile=is_work_profile,
            flag_secure=flag_secure,
        )
        if check.excluded:
            return self.stop_session(check.reason, frame_buffer=frame_buffer)
        if not _is_valid_id(session_id) or session_id != self._active_session_id:
            return self.stop_session(ExclusionReason.SESSION_REVOKED, frame_buffer=frame_buffer)
        if _normalize_app_id(app_id) != self._active_app_id:
            return self.stop_session(ExclusionReason.TARGET_CHANGED, frame_buffer=frame_buffer)
        return SessionStopResult(stopped=False, reason=ExclusionReason.NONE, detail="active")


_DEFAULT_GUARD: Final[ExcludedAppGuard] = ExcludedAppGuard()


@dataclass(frozen=True, slots=True)
class BoundingBox:
    left: int
    top: int
    right: int
    bottom: int

    def __post_init__(self) -> None:
        if not (
            _is_plain_int(self.left)
            and _is_plain_int(self.top)
            and _is_plain_int(self.right)
            and _is_plain_int(self.bottom)
        ):
            raise ValueError("bounding box coordinates must be ints")
        if self.left < 0 or self.top < 0 or self.right <= self.left or self.bottom <= self.top:
            raise ValueError("invalid bounding box dimensions")


@dataclass(frozen=True, slots=True)
class TextRegion:
    text: str
    source: TextSourceLiteral
    bbox: BoundingBox | None = None
    page: int | None = None
    confidence: float = 1.0

    def __post_init__(self) -> None:
        if type(self.text) is not str:
            raise ValueError("text must be a str")
        if type(self.source) is not str or self.source not in VALID_TEXT_SOURCES:
            raise ValueError("source must be 'embedded' or 'ocr'")
        if self.bbox is not None and type(self.bbox) is not BoundingBox:
            raise ValueError("bbox must be a BoundingBox or None")
        if self.page is not None and (not _is_plain_int(self.page) or self.page < 1):
            raise ValueError("page must be a positive int or None")
        if not _is_valid_confidence(self.confidence):
            raise ValueError("confidence must be a finite float in 0.0..1.0")
        object.__setattr__(self, "confidence", float(self.confidence))


@dataclass(frozen=True, slots=True)
class GroundedElement:
    element_id: str
    label: str
    bbox: BoundingBox
    confidence: float
    source: TextSourceLiteral = "embedded"

    def __post_init__(self) -> None:
        if not _is_valid_id(self.element_id):
            raise ValueError("element_id must be a valid non-empty string")
        if type(self.label) is not str:
            raise ValueError("label must be a str")
        if type(self.bbox) is not BoundingBox:
            raise ValueError("bbox must be a BoundingBox")
        if not _is_valid_confidence(self.confidence):
            raise ValueError("confidence must be a finite float in 0.0..1.0")
        if type(self.source) is not str or self.source not in VALID_TEXT_SOURCES:
            raise ValueError("source must be 'embedded' or 'ocr'")
        object.__setattr__(self, "confidence", float(self.confidence))


@dataclass(frozen=True, slots=True)
class ScreenSnapshot:
    session_id: str
    app_id: str
    revision: int
    captured_ms: int
    text_regions: tuple[TextRegion, ...] = ()
    elements: tuple[GroundedElement, ...] = ()
    is_secure_surface: bool = False
    is_work_profile: bool = False
    flag_secure: bool = False

    def __post_init__(self) -> None:
        if not _is_valid_id(self.session_id) or not _is_valid_id(self.app_id):
            raise ValueError("session_id and app_id must be valid non-empty strings")
        if not _is_plain_int(self.revision) or self.revision < 0:
            raise ValueError("revision must be a non-negative int")
        if not _is_plain_int(self.captured_ms) or self.captured_ms < 0:
            raise ValueError("captured_ms must be a non-negative int")
        if type(self.text_regions) is not tuple or any(
            type(region) is not TextRegion for region in self.text_regions
        ):
            raise ValueError("text_regions must be a tuple of TextRegion")
        if type(self.elements) is not tuple or any(
            type(el) is not GroundedElement for el in self.elements
        ):
            raise ValueError("elements must be a tuple of GroundedElement")
        seen_ids: set[str] = set()
        for el in self.elements:
            if el.element_id in seen_ids:
                raise ValueError(f"duplicate element_id: {el.element_id}")
            seen_ids.add(el.element_id)
        if not (
            _is_plain_bool(self.is_secure_surface)
            and _is_plain_bool(self.is_work_profile)
            and _is_plain_bool(self.flag_secure)
        ):
            raise ValueError("snapshot flags must be bool")

    def text_regions_by_source(self, source: TextSourceLiteral) -> tuple[TextRegion, ...]:
        if type(source) is not str or source not in VALID_TEXT_SOURCES:
            raise ValueError("source must be 'embedded' or 'ocr'")
        return tuple(region for region in self.text_regions if region.source == source)


class GroundingStatus(Enum):
    VALID = "valid"
    EXCLUDED_APP = "excluded_app"
    STALE_REVISION = "stale_revision"
    EXPIRED_SNAPSHOT = "expired_snapshot"
    MISSING_ELEMENT = "missing_element"
    LOW_CONFIDENCE = "low_confidence"
    INVALID_INPUT = "invalid_input"


@dataclass(frozen=True, slots=True)
class GroundingValidation:
    valid: bool
    status: GroundingStatus
    needs_clarification: bool
    reason: str
    element: GroundedElement | None = None
    exclusion_reason: ExclusionReason = ExclusionReason.NONE


def validate_action_target(
    snapshot: ScreenSnapshot,
    element_id: str,
    expected_revision: int,
    now_ms: int,
    max_age_ms: int = DEFAULT_MAX_SNAPSHOT_AGE_MS,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    *,
    guard: ExcludedAppGuard | None = None,
) -> GroundingValidation:
    """Fail-closed revision, freshness, exclusion, and confidence validator."""
    if type(snapshot) is not ScreenSnapshot:
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.INVALID_INPUT,
            needs_clarification=False,
            reason="invalid snapshot",
        )
    if (
        not _is_valid_id(element_id)
        or not _is_plain_int(expected_revision)
        or expected_revision < 0
        or not _is_plain_int(now_ms)
        or now_ms < 0
        or not _is_plain_int(max_age_ms)
        or max_age_ms < 0
        or not _is_valid_confidence(min_confidence)
    ):
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.INVALID_INPUT,
            needs_clarification=False,
            reason="invalid validation arguments",
        )

    app_guard = _DEFAULT_GUARD if guard is None else guard
    if not isinstance(app_guard, ExcludedAppGuard):
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.INVALID_INPUT,
            needs_clarification=False,
            reason="invalid guard",
        )

    check = app_guard.check_app(
        snapshot.app_id,
        is_secure_surface=snapshot.is_secure_surface,
        is_work_profile=snapshot.is_work_profile,
        flag_secure=snapshot.flag_secure,
    )
    if check.excluded:
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.EXCLUDED_APP,
            needs_clarification=False,
            reason=check.detail,
            exclusion_reason=check.reason,
        )

    age_ms = now_ms - snapshot.captured_ms
    if age_ms < 0 or age_ms > max_age_ms:
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.EXPIRED_SNAPSHOT,
            needs_clarification=False,
            reason="snapshot expired or clock skewed",
        )

    if snapshot.revision != expected_revision:
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.STALE_REVISION,
            needs_clarification=False,
            reason=f"revision mismatch: got {snapshot.revision}, expected {expected_revision}",
        )

    target = next((el for el in snapshot.elements if el.element_id == element_id), None)
    if target is None:
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.MISSING_ELEMENT,
            needs_clarification=True,
            reason="element not found in snapshot",
        )

    if target.confidence < float(min_confidence):
        return GroundingValidation(
            valid=False,
            status=GroundingStatus.LOW_CONFIDENCE,
            needs_clarification=True,
            reason=f"confidence {target.confidence:.2f} below {float(min_confidence):.2f}",
        )

    return GroundingValidation(
        valid=True,
        status=GroundingStatus.VALID,
        needs_clarification=False,
        reason="target grounded",
        element=target,
    )


class NotificationDropReason(Enum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    STALE_REVISION = "stale_revision"
    EXCLUDED_APP = "excluded_app"
    SENSITIVE_CONTENT = "sensitive_content"
    INVALID_INPUT = "invalid_input"


@dataclass(frozen=True, slots=True)
class NotificationEvent:
    app_id: str
    notification_key: str
    revision: int
    received_ms: int
    title: str = ""
    body: str = ""
    is_work_profile: bool = False
    is_secure_surface: bool = False

    def __repr__(self) -> str:
        return (
            f"NotificationEvent(app_id={self.app_id!r}, "
            f"notification_key={self.notification_key!r}, "
            f"revision={self.revision}, received_ms={self.received_ms})"
        )


@dataclass(frozen=True, slots=True)
class NotificationDecision:
    accepted: bool
    reason: NotificationDropReason
    exclusion_reason: ExclusionReason = ExclusionReason.NONE
    event: NotificationEvent | None = None


class NotificationDeduplicator:
    """Deduplicates notifications per (app_id, key, revision) and drops sensitive content."""

    def __init__(
        self,
        guard: ExcludedAppGuard | None = None,
        max_entries: int = 1024,
    ) -> None:
        if guard is not None and not isinstance(guard, ExcludedAppGuard):
            raise TypeError("guard must be an ExcludedAppGuard or None")
        if not _is_plain_int(max_entries) or max_entries < 1:
            raise ValueError("max_entries must be a positive int")
        self._guard = _DEFAULT_GUARD if guard is None else guard
        self._max_entries = max_entries
        self._seen_revisions: dict[tuple[str, str], int] = {}
        self._order: deque[tuple[str, str]] = deque()

    def __len__(self) -> int:
        return len(self._seen_revisions)

    def clear(self) -> None:
        self._seen_revisions.clear()
        self._order.clear()

    def ingest(self, event: NotificationEvent) -> NotificationDecision:
        if type(event) is not NotificationEvent:
            return NotificationDecision(
                accepted=False,
                reason=NotificationDropReason.INVALID_INPUT,
            )
        if (
            not _is_valid_id(event.app_id)
            or not _is_valid_id(event.notification_key)
            or not _is_plain_int(event.revision)
            or event.revision < 0
            or not _is_plain_int(event.received_ms)
            or event.received_ms < 0
            or type(event.title) is not str
            or type(event.body) is not str
            or not _is_plain_bool(event.is_work_profile)
            or not _is_plain_bool(event.is_secure_surface)
        ):
            return NotificationDecision(
                accepted=False,
                reason=NotificationDropReason.INVALID_INPUT,
            )

        check = self._guard.check_app(
            event.app_id,
            is_secure_surface=event.is_secure_surface,
            is_work_profile=event.is_work_profile,
        )
        if check.excluded:
            return NotificationDecision(
                accepted=False,
                reason=NotificationDropReason.EXCLUDED_APP,
                exclusion_reason=check.reason,
            )

        normalized_content = _normalize_text(f"{event.title}\n{event.body}")
        if _OTP_NOTIFICATION_RE.search(normalized_content) is not None:
            return NotificationDecision(
                accepted=False,
                reason=NotificationDropReason.SENSITIVE_CONTENT,
                exclusion_reason=ExclusionReason.OTP,
            )
        if _BANKING_NOTIFICATION_RE.search(normalized_content) is not None:
            return NotificationDecision(
                accepted=False,
                reason=NotificationDropReason.SENSITIVE_CONTENT,
                exclusion_reason=ExclusionReason.BANKING,
            )

        dedup_key = (_normalize_app_id(event.app_id), event.notification_key)
        last_revision = self._seen_revisions.get(dedup_key)
        if last_revision is not None:
            if event.revision == last_revision:
                return NotificationDecision(
                    accepted=False,
                    reason=NotificationDropReason.DUPLICATE,
                )
            if event.revision < last_revision:
                return NotificationDecision(
                    accepted=False,
                    reason=NotificationDropReason.STALE_REVISION,
                )
        else:
            while len(self._seen_revisions) >= self._max_entries:
                evicted = self._order.popleft()
                self._seen_revisions.pop(evicted, None)
            self._order.append(dedup_key)

        self._seen_revisions[dedup_key] = event.revision
        return NotificationDecision(
            accepted=True,
            reason=NotificationDropReason.ACCEPTED,
            event=event,
        )


class SpeechState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    SPEAKING = "speaking"
    INTERRUPTED = "interrupted"


class SpeechTrigger(Enum):
    PUSH_TO_TALK = "push_to_talk"
    WAKE_WORD = "wake_word"
    BARGE_IN = "barge_in"


class InvalidSpeechTransition(ValueError):
    """Raised on illegal speech turn state machine transitions."""


_ALLOWED_SPEECH_TRANSITIONS: Final[dict[SpeechState, frozenset[SpeechState]]] = {
    SpeechState.IDLE: frozenset({SpeechState.LISTENING}),
    SpeechState.LISTENING: frozenset(
        {SpeechState.TRANSCRIBING, SpeechState.INTERRUPTED, SpeechState.IDLE}
    ),
    SpeechState.TRANSCRIBING: frozenset(
        {SpeechState.SPEAKING, SpeechState.INTERRUPTED, SpeechState.IDLE}
    ),
    SpeechState.SPEAKING: frozenset({SpeechState.INTERRUPTED, SpeechState.IDLE}),
    SpeechState.INTERRUPTED: frozenset({SpeechState.IDLE}),
}


def _validate_locale(locale: object) -> str:
    if type(locale) is not str or locale not in SUPPORTED_LOCALES:
        raise ValueError(f"unsupported locale: {locale!r}")
    return locale


class SpeechTurnState:
    """Push-to-talk, wake, and barge-in turn state machine.

    Hard security invariant: voice alone grants zero privileged authority.
    """

    VOICE_GRANTS_PRIVILEGED_AUTHORITY: Final[bool] = False

    def __init__(self, locale: str = "en-IN") -> None:
        self._locale = _validate_locale(locale)
        self._state = SpeechState.IDLE
        self._trigger: SpeechTrigger | None = None
        self._turn_id = 0
        self._last_transition_ms = 0

    @property
    def state(self) -> SpeechState:
        return self._state

    @property
    def locale(self) -> str:
        return self._locale

    @property
    def trigger(self) -> SpeechTrigger | None:
        return self._trigger

    @property
    def turn_id(self) -> int:
        return self._turn_id

    @property
    def last_transition_ms(self) -> int:
        return self._last_transition_ms

    @property
    def grants_privileged_authority(self) -> bool:
        return False

    def can_grant_authority(
        self,
        *,
        speaker_match: bool = False,
        wake_word_matched: bool = False,
    ) -> bool:
        """Always False: voice match or wake word never grants privileged authority."""
        _ = (speaker_match, wake_word_matched)
        return False

    def _check_time(self, now_ms: int) -> None:
        if not _is_plain_int(now_ms) or now_ms < 0:
            raise ValueError("now_ms must be a non-negative int")
        if now_ms < self._last_transition_ms:
            raise InvalidSpeechTransition("timestamp moved backwards")

    def transition(
        self,
        target: SpeechState,
        now_ms: int,
        *,
        trigger: SpeechTrigger | None = None,
        locale: str | None = None,
    ) -> SpeechState:
        if not isinstance(target, SpeechState):
            raise InvalidSpeechTransition("target must be a SpeechState")
        self._check_time(now_ms)
        if target not in _ALLOWED_SPEECH_TRANSITIONS[self._state]:
            raise InvalidSpeechTransition(
                f"cannot transition from {self._state.value} to {target.value}"
            )
        if locale is not None:
            self._locale = _validate_locale(locale)
        if target is SpeechState.LISTENING:
            if trigger not in (SpeechTrigger.PUSH_TO_TALK, SpeechTrigger.WAKE_WORD):
                raise InvalidSpeechTransition(
                    "listening requires PUSH_TO_TALK or WAKE_WORD trigger"
                )
            self._turn_id += 1
            self._trigger = trigger
        elif target is SpeechState.INTERRUPTED:
            self._trigger = SpeechTrigger.BARGE_IN
        elif target is SpeechState.IDLE:
            self._trigger = None
        self._state = target
        self._last_transition_ms = now_ms
        return self._state

    def start_listening(
        self,
        locale: str,
        trigger: SpeechTrigger,
        now_ms: int,
    ) -> SpeechState:
        return self.transition(
            SpeechState.LISTENING,
            now_ms,
            trigger=trigger,
            locale=locale,
        )

    def begin_transcribing(self, now_ms: int) -> SpeechState:
        return self.transition(SpeechState.TRANSCRIBING, now_ms)

    def update_locale(self, locale: str) -> str:
        if self._state not in (SpeechState.LISTENING, SpeechState.TRANSCRIBING):
            raise InvalidSpeechTransition("locale switch allowed only while listening or transcribing")
        self._locale = _validate_locale(locale)
        return self._locale

    def begin_speaking(self, now_ms: int) -> SpeechState:
        return self.transition(SpeechState.SPEAKING, now_ms)

    def interrupt(self, now_ms: int) -> SpeechState:
        return self.transition(SpeechState.INTERRUPTED, now_ms, trigger=SpeechTrigger.BARGE_IN)

    def finish_turn(self, now_ms: int) -> SpeechState:
        return self.transition(SpeechState.IDLE, now_ms)


class FakePerceptionAdapter:
    """Synthetic test-only adapter combining perception guards and volatile buffers."""

    is_synthetic: Final[bool] = True

    def __init__(
        self,
        *,
        guard: ExcludedAppGuard | None = None,
        frame_buffer: VolatileFrameBuffer | None = None,
        notifications: NotificationDeduplicator | None = None,
        speech: SpeechTurnState | None = None,
    ) -> None:
        self.guard = ExcludedAppGuard() if guard is None else guard
        self.frame_buffer = VolatileFrameBuffer() if frame_buffer is None else frame_buffer
        self.notifications = (
            NotificationDeduplicator(guard=self.guard)
            if notifications is None
            else notifications
        )
        self.speech = SpeechTurnState() if speech is None else speech
        self._latest_snapshot: ScreenSnapshot | None = None

    @property
    def latest_snapshot(self) -> ScreenSnapshot | None:
        return self._latest_snapshot

    def start_screen_session(
        self,
        session_id: str,
        app_id: str,
        *,
        is_secure_surface: bool = False,
        is_work_profile: bool = False,
        flag_secure: bool = False,
        device_locked: bool = False,
        session_revoked: bool = False,
    ) -> AppCheckResult:
        result = self.guard.start_session(
            session_id,
            app_id,
            is_secure_surface=is_secure_surface,
            is_work_profile=is_work_profile,
            flag_secure=flag_secure,
            device_locked=device_locked,
            session_revoked=session_revoked,
        )
        # Always clear volatile buffer and cached snapshot on session switch.
        self.frame_buffer.clear()
        self._latest_snapshot = None
        return result

    def push_synthetic_frame(
        self,
        snapshot: ScreenSnapshot,
        raw_frame: bytes | bytearray,
        *,
        now_ms: int,
        device_locked: bool = False,
        session_revoked: bool = False,
    ) -> SessionStopResult:
        status = self.guard.check_active_session(
            snapshot.session_id,
            snapshot.app_id,
            device_locked=device_locked,
            session_revoked=session_revoked,
            is_secure_surface=snapshot.is_secure_surface,
            is_work_profile=snapshot.is_work_profile,
            flag_secure=snapshot.flag_secure,
            frame_buffer=self.frame_buffer,
        )
        if status.stopped:
            self._latest_snapshot = None
            return status

        stored = self.frame_buffer.push(
            snapshot.session_id,
            snapshot.app_id,
            snapshot.revision,
            snapshot.captured_ms,
            raw_frame,
            now_ms=now_ms,
        )
        if stored:
            self._latest_snapshot = snapshot
        return status

    def stop_session(
        self,
        reason: ExclusionReason = ExclusionReason.MANUAL_STOP,
        *,
        now_ms: int | None = None,
    ) -> SessionStopResult:
        result = self.guard.stop_session(reason, frame_buffer=self.frame_buffer)
        self._latest_snapshot = None
        if self.speech.state is not SpeechState.IDLE:
            ts = self.speech.last_transition_ms if now_ms is None else now_ms
            if self.speech.state is not SpeechState.INTERRUPTED:
                self.speech.interrupt(ts)
            self.speech.finish_turn(ts)
        return result

    def validate_target(
        self,
        element_id: str,
        expected_revision: int,
        now_ms: int,
        *,
        max_age_ms: int = DEFAULT_MAX_SNAPSHOT_AGE_MS,
        min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    ) -> GroundingValidation:
        if self._latest_snapshot is None or self.guard.active_session_id is None:
            return GroundingValidation(
                valid=False,
                status=GroundingStatus.INVALID_INPUT,
                needs_clarification=False,
                reason="no active snapshot",
            )
        return validate_action_target(
            self._latest_snapshot,
            element_id,
            expected_revision,
            now_ms,
            max_age_ms=max_age_ms,
            min_confidence=min_confidence,
            guard=self.guard,
        )

    def ingest_notification(self, event: NotificationEvent) -> NotificationDecision:
        return self.notifications.ingest(event)
