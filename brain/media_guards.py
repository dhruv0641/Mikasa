"""Explicit-capture camera guard (F26) and preview-before-save image creation (F27).

Stdlib-only, local-first contracts. No hardware capture, no disk writes,
no paid API calls, and no unattended camera activation.
"""

from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import secrets

MAX_CAMERA_FRAME_BYTES = 8 * 1024 * 1024
MAX_MONTHLY_BUDGET_PAISE = 50_000
ALLOWED_IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
DEFAULT_PERMIT_TTL_MS = 30_000

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp")


class MediaGuardError(Exception):
    """Base error for F26 camera and F27 image-creation policy checks."""


class CameraPolicyError(MediaGuardError):
    """Raised when a camera capture violates explicit-gesture or local-only rules."""


class ImagePolicyError(MediaGuardError):
    """Raised when image preview/save violates cost, path, or approval rules."""


def _is_non_empty_clean(value: object, max_len: int = 256) -> bool:
    return (
        type(value) is str
        and 0 < len(value) <= max_len
        and value == value.strip()
        and _CTRL_RE.search(value) is None
    )


def _require_non_neg_int(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative int")
    return value


@dataclass(frozen=True, slots=True)
class CameraCapturePermit:
    permit_id: str
    gesture_id: str
    mime_type: str
    max_bytes: int
    issued_ms: int
    expires_ms: int
    local_only: bool = True
    persist_raw: bool = False


class CameraCaptureGuard:
    """Enforces explicit, foreground, local-only, single-shot camera capture (F26)."""

    def __init__(self) -> None:
        self._used_gestures: set[str] = set()

    def authorize_capture(
        self,
        *,
        gesture_id: str,
        explicit_user_gesture: bool,
        device_locked: bool,
        app_in_foreground: bool,
        local_only: bool,
        mime_type: str,
        frame_bytes: int,
        now_ms: int,
        ttl_ms: int = DEFAULT_PERMIT_TTL_MS,
    ) -> CameraCapturePermit:
        if not _is_non_empty_clean(gesture_id, 128):
            raise CameraPolicyError("valid gesture_id is required")
        now = _require_non_neg_int(now_ms, "now_ms")
        ttl = _require_non_neg_int(ttl_ms, "ttl_ms")
        if ttl == 0 or ttl > DEFAULT_PERMIT_TTL_MS:
            raise CameraPolicyError("permit ttl_ms must be in 1..30000")
        size = _require_non_neg_int(frame_bytes, "frame_bytes")

        # Hard invariants: never unattended, never background, never locked, never exported.
        if explicit_user_gesture is not True:
            raise CameraPolicyError("unattended camera capture is forbidden")
        if device_locked is not False:
            raise CameraPolicyError("camera capture is blocked while device is locked")
        if app_in_foreground is not True:
            raise CameraPolicyError("background camera capture is forbidden")
        if local_only is not True:
            raise CameraPolicyError("raw camera captures must remain local")
        if type(mime_type) is not str or mime_type.lower() not in ALLOWED_IMAGE_MIMES:
            raise CameraPolicyError(f"unsupported camera mime_type: {mime_type!r}")
        if size == 0 or size > MAX_CAMERA_FRAME_BYTES:
            raise CameraPolicyError("frame size out of allowed bounds")
        if gesture_id in self._used_gestures:
            raise CameraPolicyError("camera gesture_id was already consumed")

        self._used_gestures.add(gesture_id)
        return CameraCapturePermit(
            permit_id=secrets.token_hex(12),
            gesture_id=gesture_id,
            mime_type=mime_type.lower(),
            max_bytes=size,
            issued_ms=now,
            expires_ms=now + ttl,
            local_only=True,
            persist_raw=False,
        )


@dataclass(frozen=True, slots=True)
class ImageCreationPreview:
    preview_id: str
    prompt: str
    target_filename: str
    content_sha256: str
    estimated_cost_paise: int
    requires_file_save_approval: bool = True
    saved: bool = False


def _validate_target_filename(name: object) -> str:
    if not _is_non_empty_clean(name, 128):
        raise ImagePolicyError("target_filename must be a valid non-empty string")
    text = str(name)
    if text in (".", "..") or "/" in text or "\\" in text or ".." in text:
        raise ImagePolicyError("target_filename must not contain path separators or traversal")
    if not text.lower().endswith(_SAFE_IMG_EXTS):
        raise ImagePolicyError(f"target_filename must end with one of {_SAFE_IMG_EXTS}")
    return text


def build_image_preview(
    prompt: str,
    *,
    target_filename: str = "mikasa-preview.png",
    estimated_cost_paise: int = 0,
    allow_paid_routes: bool = False,
    monthly_budget_cap_paise: int = 0,
) -> ImageCreationPreview:
    """Create a preview descriptor with cost disclosure and zero automatic file writes (F27)."""
    if not _is_non_empty_clean(prompt, 1024):
        raise ImagePolicyError("prompt must be a clean non-empty string (<= 1024 chars)")
    filename = _validate_target_filename(target_filename)
    if type(estimated_cost_paise) is not int or estimated_cost_paise < 0:
        raise ImagePolicyError("estimated_cost_paise must be a non-negative int")
    if type(monthly_budget_cap_paise) is not int or not (0 <= monthly_budget_cap_paise <= MAX_MONTHLY_BUDGET_PAISE):
        raise ImagePolicyError("monthly_budget_cap_paise must be in 0..50000")
    if type(allow_paid_routes) is not bool:
        raise ImagePolicyError("allow_paid_routes must be a bool")
    if estimated_cost_paise > 0:
        if not allow_paid_routes:
            raise ImagePolicyError("paid image generation is disabled by default (₹0)")
        if estimated_cost_paise > monthly_budget_cap_paise:
            raise ImagePolicyError("estimated cost exceeds approved monthly budget cap")

    canonical = json.dumps(
        [prompt, filename, estimated_cost_paise],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    return ImageCreationPreview(
        preview_id=f"imgprev-{secrets.token_hex(8)}",
        prompt=prompt,
        target_filename=filename,
        content_sha256=digest,
        estimated_cost_paise=estimated_cost_paise,
        requires_file_save_approval=True,
        saved=False,
    )


def verify_image_save_approval(
    preview: ImageCreationPreview,
    *,
    approval_ref: str,
    approved_sha256: str,
    approved_by_user: bool,
    now_ms: int,
    expires_at_ms: int,
) -> bool:
    """Verify explicit user approval bound to exact preview SHA-256 before saving."""
    if type(preview) is not ImageCreationPreview:
        raise ImagePolicyError("preview must be an ImageCreationPreview")
    if approved_by_user is not True:
        raise ImagePolicyError("explicit user file-save approval is required")
    if not _is_non_empty_clean(approval_ref, 128):
        raise ImagePolicyError("approval_ref is required")
    now = _require_non_neg_int(now_ms, "now_ms")
    exp = _require_non_neg_int(expires_at_ms, "expires_at_ms")
    if now >= exp:
        raise ImagePolicyError("image save approval expired")
    if type(approved_sha256) is not str or _HEX64_RE.fullmatch(approved_sha256) is None:
        raise ImagePolicyError("approved_sha256 must be 64 lowercase hex chars")
    if not hmac.compare_digest(preview.content_sha256, approved_sha256):
        raise ImagePolicyError("approval digest does not match preview content")
    return True
