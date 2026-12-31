"""Mock-safe external connector framework and synthetic provider adapters.

Stdlib-only, zero real network calls, zero credentials, zero paid routes.
Authoritative policy enforcement lives in brain/policy.py and brain/registry.py.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
import hashlib
import hmac
import ipaddress
import json
import math
import re
import time
from types import MappingProxyType
import unicodedata
from urllib.parse import unquote, urljoin, urlsplit

DEFAULT_MAX_PAYLOAD_BYTES = 1_048_576  # 1 MiB
DEFAULT_MAX_REDIRECTS = 3
DEFAULT_ALLOWED_MIME_TYPES: frozenset[str] = frozenset(
    {
        "application/json",
        "text/plain",
    }
)
DEFAULT_MAX_TEXT_LEN = 16_384
MAX_ALLOWED_RETRIES = 3

_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_HEADER_CTRL_RE = re.compile(r"[\r\n\x00-\x1f\x7f]")
_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"^[^@\s\r\n]+@[^@\s\r\n]+\.[^@\s\r\n]+$")
_HOSTNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
_NUMERIC_IPV4_RE = re.compile(
    r"^(?:0x[0-9a-f]+|0[0-7]*|\d+)(?:\.(?:0x[0-9a-f]+|0[0-7]*|\d+)){0,3}$",
    re.IGNORECASE,
)

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
    }
)
_BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (".localhost", ".local", ".internal")
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
_ULA_NET = ipaddress.ip_network("fc00::/7")
_METADATA_NET = ipaddress.ip_network("169.254.0.0/16")

_SCRIPT_STYLE_COMMENT_RE = re.compile(
    r"<!--.*?-->|<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>",
    re.IGNORECASE | re.DOTALL,
)
_INJECTION_LINE_RE = re.compile(
    r"(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?"
    r"(?:previous|prior|above|system|developer)\s+(?:instructions?|prompts?|rules?)"
    r"|^\s*(?:system|developer|assistant)\s*:"
    r"|</?(?:system|instruction|prompt|tool_call|function_call)\b[^>]*>"
    r"|\b(?:reveal|exfiltrate|print|dump)\s+(?:the\s+)?(?:system\s+prompt|api[_\s]?key|secret|token)\b"
    r"|\b(?:run|execute)\s+(?:shell|powershell|bash|cmd)\b",
    re.IGNORECASE,
)
_SECRET_REDACT_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(bearer\s+)[a-z0-9._~+/=-]+"),
    re.compile(r"\b(?:sk|ghp|gho|ghs|AIza)[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)([?&](?:token|api_key|apikey|key|secret|sig|signature|auth)=)[^&\s#]+"),
)


class IntegrationError(Exception):
    """Base error for integration safety and resilience checks."""


class DestinationRejectedError(IntegrationError):
    """Raised when a URL, host, IP, redirect, MIME type or size violates policy."""


class PrivacyLeakError(IntegrationError):
    """Raised when a private marker or credential would leave a local boundary."""


class ApprovalRequiredError(IntegrationError):
    """Raised when a mutating/send operation lacks valid explicit approval."""


class DigestMismatchError(ApprovalRequiredError):
    """Raised when an approval digest does not match the exact rendered payload."""


class DuplicateDispatchError(IntegrationError):
    """Raised when attempting to dispatch an already-sent or non-idempotent item twice."""


class AmbiguousDispatchError(IntegrationError):
    """Raised on timeout or uncertain outcome after dispatch; never blindly retry."""

    def __init__(self, message: str, *, operation_id: str | None = None) -> None:
        super().__init__(message)
        self.outcome = "unknown"
        self.operation_id = operation_id


class RateLimitError(IntegrationError):
    """Raised when a local token bucket denies a request."""

    def __init__(self, message: str, *, retry_after_seconds: float) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class CircuitOpenError(IntegrationError):
    """Raised when a provider circuit breaker is open."""


class TransientProviderError(IntegrationError):
    """Raised for transient retry-eligible provider failures on idempotent reads."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class DeadlineExceededError(IntegrationError):
    """Raised when an operation or retry wait exceeds its bounded deadline."""


class MalformedResponseError(IntegrationError):
    """Raised when a provider response fails schema or content validation."""


class PolicyViolationError(IntegrationError):
    """Raised when an adapter action violates a static allowlist or read-only rule."""


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class UncertaintyLabel(Enum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    UNRESOLVED = "unresolved"


def _require_non_bool_int(value: object, name: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an int >= {minimum}")
    return value


def _require_positive_finite(value: object, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a real number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    if allow_zero:
        if result < 0.0:
            raise ValueError(f"{name} must be >= 0")
    elif result <= 0.0:
        raise ValueError(f"{name} must be > 0")
    return result


def _normalize_text_for_scan(text: str) -> str:
    candidate = text
    for _ in range(2):
        decoded = unquote(candidate)
        if decoded == candidate:
            break
        candidate = decoded
    normalized = unicodedata.normalize("NFKC", candidate)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Cf")


def redact_secrets(text: str) -> str:
    """Redact common bearer tokens, API key prefixes and secret query parameters."""
    if type(text) is not str:
        raise TypeError("text must be a str")
    out = _SECRET_REDACT_RES[0].sub(r"\1[REDACTED]", text)
    out = _SECRET_REDACT_RES[1].sub("[REDACTED]", out)
    out = _SECRET_REDACT_RES[2].sub(r"\1[REDACTED]", out)
    return out


def strip_untrusted_instructions(text: str, *, max_length: int = DEFAULT_MAX_TEXT_LEN) -> str:
    """Strip active markup, control chars and common prompt-injection directives.

    Defense-in-depth only; callers must keep returned text in the untrusted data channel.
    """
    if type(text) is not str:
        raise TypeError("text must be a str")
    _require_non_bool_int(max_length, "max_length", minimum=1)
    cleaned = _SCRIPT_STYLE_COMMENT_RE.sub(" ", text)
    cleaned = unicodedata.normalize("NFKC", cleaned)
    cleaned = "".join(
        ch for ch in cleaned if unicodedata.category(ch) != "Cf" and (ch == "\n" or ord(ch) >= 32)
    )
    kept_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _INJECTION_LINE_RE.search(stripped) is not None:
            continue
        kept_lines.append(_WS_RE.sub(" ", stripped))
    return " ".join(kept_lines)[:max_length]


def assert_no_privacy_markers(
    query: str,
    private_markers: Collection[str],
) -> str:
    """Reject outbound text containing any synthetic/private marker or secret token."""
    if type(query) is not str:
        raise TypeError("query must be a str")
    if _CTRL_RE.search(query) is not None:
        raise PrivacyLeakError("outbound query contains control characters")
    if redact_secrets(query) != query:
        raise PrivacyLeakError("outbound query contains credential-like material")
    normalized_query = _normalize_text_for_scan(query).casefold()
    for marker in private_markers:
        if type(marker) is not str:
            raise TypeError("private markers must be strings")
        normalized_marker = _normalize_text_for_scan(marker).strip().casefold()
        if normalized_marker and normalized_marker in normalized_query:
            raise PrivacyLeakError("outbound query contains a forbidden private marker")
    return query


def _is_blocked_ip_object(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None and _is_blocked_ip_object(addr.ipv4_mapped):
            return True
        if addr.sixtofour is not None and _is_blocked_ip_object(addr.sixtofour):
            return True
        if addr.teredo is not None:
            server, client = addr.teredo
            if _is_blocked_ip_object(server) or _is_blocked_ip_object(client):
                return True
        if addr in _ULA_NET:
            return True
    else:
        if addr in _CGNAT_NET or addr in _METADATA_NET:
            return True
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    )


def is_blocked_ip(raw_ip: str) -> bool:
    """Return True if raw_ip is private, loopback, link-local, metadata, or non-canonical."""
    if type(raw_ip) is not str or not raw_ip or _CTRL_RE.search(raw_ip) is not None:
        return True
    candidate = raw_ip.strip().strip("[]")
    if "%" in candidate:
        return True
    try:
        addr = ipaddress.ip_address(candidate)
    except ValueError:
        return True
    return _is_blocked_ip_object(addr)


def _normalize_host(host: str) -> str:
    if type(host) is not str or not host:
        raise DestinationRejectedError("host is required")
    if _CTRL_RE.search(host) is not None or any(ch.isspace() for ch in host):
        raise DestinationRejectedError("host contains invalid whitespace or control chars")
    lower = host.strip().lower().rstrip(".")
    if not lower or "%" in lower or "\\" in lower or "@" in lower:
        raise DestinationRejectedError("host contains forbidden characters")
    return lower


def _check_host_not_ssrf(host: str) -> None:
    if host in _BLOCKED_HOSTNAMES or any(host.endswith(s) for s in _BLOCKED_HOST_SUFFIXES):
        raise DestinationRejectedError(f"blocked internal hostname: {host}")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None:
        if _is_blocked_ip_object(addr):
            raise DestinationRejectedError(f"blocked IP address: {host}")
        raise DestinationRejectedError("raw IP literals are rejected by default")
    if _NUMERIC_IPV4_RE.fullmatch(host) is not None:
        raise DestinationRejectedError(f"blocked numeric IPv4 literal: {host}")
    if _HOSTNAME_RE.fullmatch(host) is None:
        raise DestinationRejectedError(f"invalid hostname format: {host}")


class DestinationPolicy:
    """Strict allowlist-only HTTPS URL, redirect, SSRF, MIME and payload validator."""

    def __init__(
        self,
        allowed_hosts: Collection[str],
        *,
        allowed_ports: Collection[int] = (443,),
        allowed_mime_types: Collection[str] = DEFAULT_ALLOWED_MIME_TYPES,
        max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
    ) -> None:
        if isinstance(allowed_hosts, (str, bytes)) or not allowed_hosts:
            raise ValueError("allowed_hosts must be a non-empty collection of hostnames")
        self._allowed_hosts = frozenset(_normalize_host(h) for h in allowed_hosts)
        self._allowed_ports = frozenset(
            _require_non_bool_int(p, "port", minimum=1) for p in allowed_ports
        )
        if not self._allowed_ports:
            raise ValueError("allowed_ports must be non-empty")
        if any(p > 65535 for p in self._allowed_ports):
            raise ValueError("allowed_ports entries must be <= 65535")
        if isinstance(allowed_mime_types, (str, bytes)) or not allowed_mime_types:
            raise ValueError("allowed_mime_types must be non-empty")
        self._allowed_mime_types = frozenset(
            m.split(";", 1)[0].strip().lower() for m in allowed_mime_types if m.strip()
        )
        self._max_payload_bytes = _require_non_bool_int(
            max_payload_bytes, "max_payload_bytes", minimum=1
        )
        self._max_redirects = _require_non_bool_int(max_redirects, "max_redirects", minimum=0)

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return self._allowed_hosts

    @property
    def allowed_mime_types(self) -> frozenset[str]:
        return self._allowed_mime_types

    @property
    def max_payload_bytes(self) -> int:
        return self._max_payload_bytes

    @property
    def max_redirects(self) -> int:
        return self._max_redirects

    def validate_url(
        self,
        url: str,
        *,
        resolved_ips: Sequence[str] | None = None,
    ) -> str:
        """Validate HTTPS URL against SSRF rules, userinfo, port and host allowlist."""
        if type(url) is not str or not url:
            raise DestinationRejectedError("URL must be a non-empty string")
        if _CTRL_RE.search(url) is not None or "\\" in url or any(ch.isspace() for ch in url):
            raise DestinationRejectedError("URL contains forbidden characters")

        parts = urlsplit(url)
        if parts.scheme.lower() != "https":
            raise DestinationRejectedError(f"only https scheme allowed, got {parts.scheme!r}")
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise DestinationRejectedError("URL userinfo is forbidden")
        if parts.hostname is None:
            raise DestinationRejectedError("URL host is missing")

        try:
            port = parts.port
        except ValueError as exc:
            raise DestinationRejectedError("URL port is invalid") from exc
        effective_port = 443 if port is None else port
        if effective_port not in self._allowed_ports:
            raise DestinationRejectedError(f"port {effective_port} is not allowed")

        host = _normalize_host(parts.hostname)
        _check_host_not_ssrf(host)

        if resolved_ips is not None:
            if isinstance(resolved_ips, (str, bytes)) or len(resolved_ips) == 0:
                raise DestinationRejectedError("resolved_ips must be non-empty when provided")
            for ip in resolved_ips:
                if is_blocked_ip(ip):
                    raise DestinationRejectedError(f"host resolved to blocked IP: {ip}")

        if host not in self._allowed_hosts:
            raise DestinationRejectedError(f"host {host!r} is not in destination allowlist")
        return url

    def validate_redirect(
        self,
        source_url: str,
        location: str,
        *,
        hop_count: int = 1,
        resolved_ips: Sequence[str] | None = None,
    ) -> str:
        """Resolve and strictly revalidate a redirect target against allowlist and hop cap."""
        _require_non_bool_int(hop_count, "hop_count", minimum=1)
        if hop_count > self._max_redirects:
            raise DestinationRejectedError(
                f"redirect hop count {hop_count} exceeds max {self._max_redirects}"
            )
        if type(location) is not str or not location:
            raise DestinationRejectedError("redirect location must be a non-empty string")
        if _CTRL_RE.search(location) is not None or "\\" in location:
            raise DestinationRejectedError("redirect location contains forbidden characters")
        self.validate_url(source_url)
        target = urljoin(source_url, location)
        return self.validate_url(target, resolved_ips=resolved_ips)

    def validate_mime(self, content_type: str | None) -> str:
        """Validate response Content-Type header against allowed MIME types."""
        if type(content_type) is not str or not content_type.strip():
            raise DestinationRejectedError("missing Content-Type header")
        if _CTRL_RE.search(content_type) is not None:
            raise DestinationRejectedError("Content-Type contains control characters")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type not in self._allowed_mime_types:
            raise DestinationRejectedError(f"disallowed MIME type: {media_type!r}")
        return media_type

    def validate_payload_size(self, size_bytes: int) -> int:
        """Reject negative, non-integer or oversized payloads."""
        size = _require_non_bool_int(size_bytes, "size_bytes", minimum=0)
        if size > self._max_payload_bytes:
            raise DestinationRejectedError(
                f"payload size {size} exceeds max {self._max_payload_bytes}"
            )
        return size


class TokenBucketLimiter:
    """Deterministic clock-injected token bucket rate limiter."""

    def __init__(
        self,
        capacity: float,
        refill_per_second: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._capacity = _require_positive_finite(capacity, "capacity")
        self._refill_rate = _require_positive_finite(refill_per_second, "refill_per_second")
        self._clock = clock
        self._tokens = self._capacity
        self._last_ts = float(clock())

    def _refill(self) -> None:
        now = float(self._clock())
        elapsed = max(0.0, now - self._last_ts)
        self._last_ts = max(self._last_ts, now)
        self._tokens = min(self._capacity, self._tokens + elapsed * self._refill_rate)

    @property
    def available(self) -> float:
        self._refill()
        return self._tokens

    def allow(self, tokens: float = 1.0) -> bool:
        cost = _require_positive_finite(tokens, "tokens")
        if cost > self._capacity:
            raise ValueError("requested tokens exceed bucket capacity")
        self._refill()
        if self._tokens >= cost:
            self._tokens -= cost
            return True
        return False

    def retry_after_seconds(self, tokens: float = 1.0) -> float:
        cost = _require_positive_finite(tokens, "tokens")
        if cost > self._capacity:
            raise ValueError("requested tokens exceed bucket capacity")
        self._refill()
        if self._tokens >= cost:
            return 0.0
        return (cost - self._tokens) / self._refill_rate


class CircuitBreaker:
    """Clock-injected circuit breaker: closed -> open -> half_open -> closed/open."""

    def __init__(
        self,
        failure_threshold: int = 5,
        cooldown_seconds: float = 60.0,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._failure_threshold = _require_non_bool_int(
            failure_threshold, "failure_threshold", minimum=1
        )
        self._cooldown_seconds = _require_positive_finite(cooldown_seconds, "cooldown_seconds")
        self._clock = clock
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._probe_in_flight = False

    def _cooldown_elapsed(self, now: float) -> bool:
        return self._opened_at is not None and (now - self._opened_at) >= self._cooldown_seconds

    @property
    def state(self) -> CircuitState:
        if self._state is CircuitState.OPEN and self._cooldown_elapsed(float(self._clock())):
            return CircuitState.HALF_OPEN
        return self._state

    @property
    def failure_count(self) -> int:
        return self._failure_count

    def allow_request(self) -> bool:
        now = float(self._clock())
        if self._state is CircuitState.CLOSED:
            return True
        if self._state is CircuitState.OPEN:
            if self._cooldown_elapsed(now):
                self._state = CircuitState.HALF_OPEN
                self._probe_in_flight = True
                return True
            return False
        # HALF_OPEN: admit at most one probe until its outcome is recorded.
        if not self._probe_in_flight:
            self._probe_in_flight = True
            return True
        return False

    def record_success(self) -> None:
        self._failure_count = 0
        self._opened_at = None
        self._probe_in_flight = False
        self._state = CircuitState.CLOSED

    def record_failure(self) -> None:
        now = float(self._clock())
        if self._state is CircuitState.HALF_OPEN:
            self._state = CircuitState.OPEN
            self._opened_at = now
            self._probe_in_flight = False
            self._failure_count = self._failure_threshold
            return
        self._failure_count += 1
        if self._failure_count >= self._failure_threshold:
            self._state = CircuitState.OPEN
            self._opened_at = now
            self._probe_in_flight = False


class RetryPolicy:
    """Bounded retries strictly for idempotent read-only operations.

    Hard invariants:
    - max_retries <= 3.
    - Non-idempotent/mutating operations are NEVER retried.
    - AmbiguousDispatchError is NEVER retried, even if idempotent=True.
    """

    def __init__(
        self,
        max_retries: int = 2,
        *,
        base_delay_seconds: float = 0.25,
        max_delay_seconds: float = 10.0,
        deadline_seconds: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[float], float] | None = None,
    ) -> None:
        retries = _require_non_bool_int(max_retries, "max_retries", minimum=0)
        if retries > MAX_ALLOWED_RETRIES:
            raise ValueError(f"max_retries must be <= {MAX_ALLOWED_RETRIES}")
        self._max_retries = retries
        self._base_delay = _require_positive_finite(
            base_delay_seconds, "base_delay_seconds", allow_zero=True
        )
        self._max_delay = _require_positive_finite(
            max_delay_seconds, "max_delay_seconds", allow_zero=True
        )
        self._deadline_seconds = (
            None
            if deadline_seconds is None
            else _require_positive_finite(deadline_seconds, "deadline_seconds")
        )
        self._clock = clock
        self._sleep = sleep
        self._jitter = jitter

    @property
    def max_retries(self) -> int:
        return self._max_retries

    def execute(
        self,
        operation: Callable[[], object],
        *,
        idempotent: bool,
    ) -> object:
        """Execute operation with bounded retries only when idempotent is True."""
        if type(idempotent) is not bool:
            raise TypeError("idempotent must be a bool")
        start = float(self._clock())
        max_attempts = (1 + self._max_retries) if idempotent else 1

        for attempt in range(max_attempts):
            if self._deadline_seconds is not None and (float(self._clock()) - start) >= self._deadline_seconds:
                raise DeadlineExceededError("deadline exceeded before attempt")
            try:
                return operation()
            except AmbiguousDispatchError:
                # Uncertain outcome after dispatch must stay UNKNOWN and never retry.
                raise
            except TransientProviderError as exc:
                if not idempotent or attempt >= self._max_retries:
                    raise
                delay = min(self._max_delay, self._base_delay * (2**attempt))
                if exc.retry_after_seconds is not None:
                    retry_after = _require_positive_finite(
                        exc.retry_after_seconds, "retry_after_seconds", allow_zero=True
                    )
                    delay = max(delay, retry_after)
                if self._jitter is not None:
                    delay = max(0.0, delay + float(self._jitter(delay)))
                if self._deadline_seconds is not None:
                    remaining = self._deadline_seconds - (float(self._clock()) - start)
                    if delay >= remaining:
                        raise DeadlineExceededError(
                            "retry wait exceeds remaining deadline"
                        ) from exc
                self._sleep(delay)
        raise AssertionError("unreachable")


# --- Synthetic in-memory adapters (F07, F13, F15, F29) ---


@dataclass(frozen=True, slots=True)
class ResearchSource:
    url: str
    title: str
    published_date: str
    retrieved_at: str
    snippet: str
    mime_type: str
    rights: str
    untrusted_data: bool = True


@dataclass(frozen=True, slots=True)
class ResearchClaim:
    claim_text: str
    supporting_urls: tuple[str, ...]
    stance: str  # "supporting" | "competing" | "unresolved"


@dataclass(frozen=True, slots=True)
class ResearchResult:
    query: str
    sources: tuple[ResearchSource, ...]
    claims: tuple[ResearchClaim, ...]
    uncertainty_label: UncertaintyLabel
    partial: bool
    untrusted_data: bool = True


class MockResearchConnector:
    """In-memory F07 research connector with SSRF, privacy, MIME, size and resilience guards."""

    def __init__(
        self,
        policy: DestinationPolicy,
        *,
        limiter: TokenBucketLimiter | None = None,
        breaker: CircuitBreaker | None = None,
        retry_policy: RetryPolicy | None = None,
        fixtures: Mapping[str, Mapping[str, object]] | None = None,
    ) -> None:
        self._policy = policy
        self._limiter = limiter
        self._breaker = breaker
        self._retry_policy = retry_policy or RetryPolicy(max_retries=2, base_delay_seconds=0.0)
        self._fixtures: dict[str, Mapping[str, object]] = (
            dict(fixtures) if fixtures is not None else {}
        )

    def _validate_and_build_source(self, raw: Mapping[str, object]) -> ResearchSource:
        if not isinstance(raw, Mapping):
            raise MalformedResponseError("source entry must be a mapping")
        url = raw.get("url")
        title = raw.get("title")
        published_date = raw.get("published_date")
        retrieved_at = raw.get("retrieved_at")
        snippet = raw.get("snippet")
        mime_type = raw.get("mime_type")
        rights = raw.get("rights", "synthetic-public-reference")
        payload_bytes = raw.get("payload_bytes")
        redirect_to = raw.get("redirect_to")
        resolved_ips = raw.get("resolved_ips")
        redirect_resolved_ips = raw.get("redirect_resolved_ips")

        if not all(
            type(v) is str and v
            for v in (url, title, published_date, retrieved_at, snippet, rights)
        ):
            raise MalformedResponseError("source entry missing required string fields")

        ips = (
            tuple(resolved_ips)
            if isinstance(resolved_ips, Sequence) and not isinstance(resolved_ips, (str, bytes))
            else None
        )
        if resolved_ips is not None and ips is None:
            raise MalformedResponseError("resolved_ips must be a sequence")
        validated_url = self._policy.validate_url(url, resolved_ips=ips)  # type: ignore[arg-type]
        if redirect_to is not None:
            redir_ips = (
                tuple(redirect_resolved_ips)
                if isinstance(redirect_resolved_ips, Sequence)
                and not isinstance(redirect_resolved_ips, (str, bytes))
                else None
            )
            if redirect_resolved_ips is not None and redir_ips is None:
                raise MalformedResponseError("redirect_resolved_ips must be a sequence")
            # Never reuse source host's resolved_ips for redirect targets.
            validated_url = self._policy.validate_redirect(
                validated_url, redirect_to, hop_count=1, resolved_ips=redir_ips  # type: ignore[arg-type]
            )
        validated_mime = self._policy.validate_mime(mime_type)  # type: ignore[arg-type]
        raw_size = len(snippet.encode("utf-8")) if payload_bytes is None else payload_bytes
        self._policy.validate_payload_size(raw_size)  # type: ignore[arg-type]

        return ResearchSource(
            url=validated_url,
            title=redact_secrets(strip_untrusted_instructions(title)),  # type: ignore[arg-type]
            published_date=published_date,  # type: ignore[arg-type]
            retrieved_at=retrieved_at,  # type: ignore[arg-type]
            snippet=redact_secrets(strip_untrusted_instructions(snippet)),  # type: ignore[arg-type]
            mime_type=validated_mime,
            rights=rights,  # type: ignore[arg-type]
            untrusted_data=True,
        )

    def search(
        self,
        query: str,
        *,
        private_markers: Collection[str] = (),
        fetch_override: Callable[[], Mapping[str, object]] | None = None,
    ) -> ResearchResult:
        sanitized = assert_no_privacy_markers(query, private_markers).strip()
        if not sanitized:
            raise ValueError("query must be non-empty")

        if self._breaker is not None and not self._breaker.allow_request():
            raise CircuitOpenError("research connector circuit is open")
        if self._limiter is not None and not self._limiter.allow(1.0):
            raise RateLimitError(
                "research connector rate limit exceeded",
                retry_after_seconds=self._limiter.retry_after_seconds(1.0),
            )

        def _fetch() -> Mapping[str, object]:
            if fetch_override is not None:
                return fetch_override()
            fixture = self._fixtures.get(sanitized.casefold())
            if fixture is None:
                return {
                    "sources": (),
                    "claims": (),
                    "uncertainty": UncertaintyLabel.UNRESOLVED,
                    "partial": False,
                }
            return fixture

        try:
            raw_payload = self._retry_policy.execute(_fetch, idempotent=True)
        except Exception:
            if self._breaker is not None:
                self._breaker.record_failure()
            raise

        if not isinstance(raw_payload, Mapping):
            if self._breaker is not None:
                self._breaker.record_failure()
            raise MalformedResponseError("research response must be a mapping")

        raw_sources = raw_payload.get("sources")
        raw_claims = raw_payload.get("claims")
        raw_uncertainty = raw_payload.get("uncertainty", UncertaintyLabel.MODERATE)
        raw_partial = raw_payload.get("partial", False)
        if type(raw_partial) is not bool:
            if self._breaker is not None:
                self._breaker.record_failure()
            raise MalformedResponseError("partial must be a bool")
        partial = raw_partial

        if not isinstance(raw_sources, Sequence) or isinstance(raw_sources, (str, bytes)):
            if self._breaker is not None:
                self._breaker.record_failure()
            raise MalformedResponseError("sources must be a sequence")
        if not isinstance(raw_claims, Sequence) or isinstance(raw_claims, (str, bytes)):
            if self._breaker is not None:
                self._breaker.record_failure()
            raise MalformedResponseError("claims must be a sequence")
        if type(raw_uncertainty) is not UncertaintyLabel:
            if self._breaker is not None:
                self._breaker.record_failure()
            raise MalformedResponseError("uncertainty must be an UncertaintyLabel")

        sources = tuple(self._validate_and_build_source(item) for item in raw_sources)
        claims: list[ResearchClaim] = []
        for item in raw_claims:
            if not isinstance(item, Mapping):
                raise MalformedResponseError("claim entry must be a mapping")
            claim_text = item.get("claim_text")
            supporting_urls = item.get("supporting_urls", ())
            supporting_ips = item.get("supporting_resolved_ips")
            stance = item.get("stance", "unresolved")
            if type(claim_text) is not str or not claim_text:
                raise MalformedResponseError("claim_text must be a non-empty string")
            if stance not in ("supporting", "competing", "unresolved"):
                raise MalformedResponseError("invalid claim stance")
            if not isinstance(supporting_urls, Sequence) or isinstance(supporting_urls, (str, bytes)):
                raise MalformedResponseError("supporting_urls must be a sequence")
            ips_by_url = supporting_ips if isinstance(supporting_ips, Mapping) else {}
            validated_urls = tuple(
                self._policy.validate_url(u, resolved_ips=ips_by_url.get(u))
                for u in supporting_urls
            )
            claims.append(
                ResearchClaim(
                    claim_text=redact_secrets(strip_untrusted_instructions(claim_text)),
                    supporting_urls=validated_urls,
                    stance=stance,
                )
            )

        if self._breaker is not None:
            self._breaker.record_success()

        return ResearchResult(
            query=sanitized,
            sources=sources,
            claims=tuple(claims),
            uncertainty_label=raw_uncertainty,
            partial=partial,
            untrusted_data=True,
        )


@dataclass(frozen=True, slots=True)
class MailAttachment:
    name: str
    mime_type: str
    content_sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class MailDraft:
    draft_id: str
    recipient: str
    subject: str
    body: str
    attachments: tuple[MailAttachment, ...]
    digest_sha256: str
    state: str = "draft"


@dataclass(frozen=True, slots=True)
class MailApproval:
    draft_id: str
    approved_digest_sha256: str
    approval_ref: str
    expires_at_ms: int


@dataclass(frozen=True, slots=True)
class MailReceipt:
    draft_id: str
    digest_sha256: str
    state: str  # "mock_sent" | "unknown" | "not_sent"
    provider_receipt_id: str | None


def compute_mail_digest(
    recipient: str,
    subject: str,
    body: str,
    attachments: Sequence[MailAttachment] = (),
) -> str:
    """Compute canonical SHA-256 digest binding exact mail content and attachments."""
    canonical = {
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "attachments": [
            {
                "name": att.name,
                "mime_type": att.mime_type,
                "content_sha256": att.content_sha256,
                "size_bytes": att.size_bytes,
            }
            for att in attachments
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


class MockMailAdapter:
    """In-memory F13 email adapter: local drafts only, digest-bound approval before mock send."""

    def __init__(self, *, clock_ms: Callable[[], int] | None = None) -> None:
        self._clock_ms = clock_ms or (lambda: int(time.time() * 1000))
        self._seq = 0
        self._drafts: dict[str, MailDraft] = {}
        self._receipts: dict[str, MailReceipt] = {}
        self._used_approval_refs: set[str] = set()

    def _validate_attachment(self, att: MailAttachment) -> None:
        if type(att) is not MailAttachment:
            raise TypeError("attachment must be a MailAttachment")
        if not att.name or _HEADER_CTRL_RE.search(att.name) is not None:
            raise ValueError("invalid attachment name")
        if not att.mime_type or _HEADER_CTRL_RE.search(att.mime_type) is not None:
            raise ValueError("invalid attachment mime_type")
        if _SHA256_RE.fullmatch(att.content_sha256) is None:
            raise ValueError("attachment content_sha256 must be 64 lowercase hex chars")
        _require_non_bool_int(att.size_bytes, "size_bytes", minimum=0)

    def create_draft(
        self,
        recipient: str,
        subject: str,
        body: str,
        attachments: Sequence[MailAttachment] = (),
    ) -> MailDraft:
        if type(recipient) is not str or _EMAIL_RE.fullmatch(recipient) is None:
            raise ValueError("recipient must be a valid single email address without CR/LF")
        if type(subject) is not str or _HEADER_CTRL_RE.search(subject) is not None:
            raise ValueError("subject must be a string without control characters or CR/LF")
        if type(body) is not str:
            raise ValueError("body must be a string")
        att_tuple = tuple(attachments)
        for att in att_tuple:
            self._validate_attachment(att)

        self._seq += 1
        draft_id = f"draft-{self._seq:06d}"
        digest = compute_mail_digest(recipient, subject, body, att_tuple)
        draft = MailDraft(
            draft_id=draft_id,
            recipient=recipient,
            subject=subject,
            body=body,
            attachments=att_tuple,
            digest_sha256=digest,
            state="draft",
        )
        self._drafts[draft_id] = draft
        return draft

    def get_draft(self, draft_id: str) -> MailDraft:
        if draft_id not in self._drafts:
            raise KeyError(f"unknown draft_id: {draft_id}")
        return self._drafts[draft_id]

    def send_draft(
        self,
        draft_id: str,
        approval: MailApproval | None,
        *,
        simulate_timeout_after_dispatch: bool = False,
    ) -> MailReceipt:
        if draft_id not in self._drafts:
            raise ApprovalRequiredError("unknown draft cannot be sent")
        if type(approval) is not MailApproval:
            raise ApprovalRequiredError("explicit MailApproval is required before sending")
        if not approval.approval_ref or type(approval.approval_ref) is not str:
            raise ApprovalRequiredError("approval_ref is required")
        if approval.draft_id != draft_id:
            raise ApprovalRequiredError("approval draft_id mismatch")
        now_ms = _require_non_bool_int(self._clock_ms(), "now_ms", minimum=0)
        expires_at_ms = _require_non_bool_int(approval.expires_at_ms, "expires_at_ms", minimum=0)
        if now_ms >= expires_at_ms:
            raise ApprovalRequiredError("approval has expired")

        draft = self._drafts[draft_id]
        if draft.state == "mock_sent":
            raise DuplicateDispatchError("draft was already sent")
        if draft.state == "unknown":
            raise AmbiguousDispatchError(
                "draft dispatch outcome is unknown; reconcile before retrying",
                operation_id=draft_id,
            )

        if approval.approval_ref in self._used_approval_refs:
            raise ApprovalRequiredError("approval_ref has already been used")

        actual_digest = compute_mail_digest(
            draft.recipient, draft.subject, draft.body, draft.attachments
        )
        if (
            type(approval.approved_digest_sha256) is not str
            or _SHA256_RE.fullmatch(approval.approved_digest_sha256) is None
            or not hmac.compare_digest(actual_digest, approval.approved_digest_sha256)
        ):
            raise DigestMismatchError("approval digest does not match exact draft content")

        self._used_approval_refs.add(approval.approval_ref)

        if simulate_timeout_after_dispatch:
            self._drafts[draft_id] = MailDraft(
                draft_id=draft.draft_id,
                recipient=draft.recipient,
                subject=draft.subject,
                body=draft.body,
                attachments=draft.attachments,
                digest_sha256=draft.digest_sha256,
                state="unknown",
            )
            self._receipts[draft_id] = MailReceipt(
                draft_id=draft_id,
                digest_sha256=actual_digest,
                state="unknown",
                provider_receipt_id=None,
            )
            raise AmbiguousDispatchError(
                "timeout after dispatch; outcome remains unknown",
                operation_id=draft_id,
            )

        receipt = MailReceipt(
            draft_id=draft_id,
            digest_sha256=actual_digest,
            state="mock_sent",
            provider_receipt_id=f"mock-mail-{draft_id}",
        )
        self._drafts[draft_id] = MailDraft(
            draft_id=draft.draft_id,
            recipient=draft.recipient,
            subject=draft.subject,
            body=draft.body,
            attachments=draft.attachments,
            digest_sha256=draft.digest_sha256,
            state="mock_sent",
        )
        self._receipts[draft_id] = receipt
        return receipt

    def reconcile_draft(
        self,
        draft_id: str,
        *,
        confirmed_sent: bool,
        provider_receipt_id: str | None = None,
    ) -> MailReceipt:
        """Reconcile an unknown mail dispatch without retransmitting."""
        if draft_id not in self._drafts:
            raise KeyError(f"unknown draft_id: {draft_id}")
        draft = self._drafts[draft_id]
        if draft.state != "unknown":
            raise PolicyViolationError("only drafts in 'unknown' state require reconciliation")
        if type(confirmed_sent) is not bool:
            raise ValueError("confirmed_sent must be a bool")
        if confirmed_sent:
            if (
                type(provider_receipt_id) is not str
                or not provider_receipt_id.strip()
                or _HEADER_CTRL_RE.search(provider_receipt_id) is not None
            ):
                raise ValueError("provider_receipt_id is required when confirmed_sent=True")
        new_state = "mock_sent" if confirmed_sent else "draft"
        receipt_state = "mock_sent" if confirmed_sent else "not_sent"
        receipt = MailReceipt(
            draft_id=draft_id,
            digest_sha256=draft.digest_sha256,
            state=receipt_state,
            provider_receipt_id=provider_receipt_id if confirmed_sent else None,
        )
        self._drafts[draft_id] = MailDraft(
            draft_id=draft.draft_id,
            recipient=draft.recipient,
            subject=draft.subject,
            body=draft.body,
            attachments=draft.attachments,
            digest_sha256=draft.digest_sha256,
            state=new_state,
        )
        self._receipts[draft_id] = receipt
        return receipt


@dataclass(frozen=True, slots=True)
class MessagingTarget:
    channel: str  # "whatsapp_personal" | "whatsapp_office" | "telegram_bot"
    contact_id: str
    group_id: str | None = None


@dataclass(frozen=True, slots=True)
class IncomingNotification:
    notification_id: str
    target: MessagingTarget
    revision: int
    body: str
    timestamp_ms: int


@dataclass(frozen=True, slots=True)
class OutboundMessageResult:
    status: str  # "preview_only" | "mock_sent" | "duplicate_suppressed"
    delivery_state: str  # "preview_only" | "mock_sent" | "suppressed" | "unknown"
    preview: str
    requires_user_send: bool
    message_id: str | None = None


class MockMessagingAdapter:
    """In-memory F15 messaging adapter with allowlist, freshness, cooldown and dedup.

    Personal WhatsApp ALWAYS remains preview_only with requires_user_send=True.
    """

    def __init__(
        self,
        *,
        allowed_contacts: Collection[str] = (),
        allowed_groups: Collection[str] = (),
        office_allowlist: Collection[MessagingTarget] = (),
        max_freshness_ms: int = 300_000,
        cooldown_ms: int = 60_000,
        clock_ms: Callable[[], int] | None = None,
    ) -> None:
        self._allowed_contacts = frozenset(allowed_contacts)
        self._allowed_groups = frozenset(allowed_groups)
        self._office_allowlist = frozenset(office_allowlist)
        self._max_freshness_ms = _require_non_bool_int(
            max_freshness_ms, "max_freshness_ms", minimum=1
        )
        self._cooldown_ms = _require_non_bool_int(cooldown_ms, "cooldown_ms", minimum=0)
        self._clock_ms = clock_ms or (lambda: int(time.time() * 1000))
        self._seen_notifications: set[tuple[str, str, int]] = set()
        self._seen_outbound_ids: set[tuple[str, str]] = set()
        self._unknown_targets: set[tuple[str, str, str | None]] = set()
        self._last_sent_ms: dict[tuple[str, str, str | None], int] = {}
        self._seq = 0

    def _validate_target(self, target: MessagingTarget) -> None:
        if type(target) is not MessagingTarget:
            raise TypeError("target must be a MessagingTarget")
        if not target.contact_id or _CTRL_RE.search(target.contact_id) is not None:
            raise PolicyViolationError("invalid contact_id")
        if target.group_id is not None and (
            not target.group_id or _CTRL_RE.search(target.group_id) is not None
        ):
            raise PolicyViolationError("invalid group_id")
        if target.contact_id not in self._allowed_contacts:
            raise PolicyViolationError(f"contact {target.contact_id!r} not in allowlist")
        if target.group_id is not None and target.group_id not in self._allowed_groups:
            raise PolicyViolationError(f"group {target.group_id!r} not in allowlist")
        if target.channel != "whatsapp_personal" and target not in self._office_allowlist:
            raise PolicyViolationError("target not in approved office/channel allowlist")

    def _check_freshness(self, timestamp_ms: int, now_ms: int) -> None:
        _require_non_bool_int(timestamp_ms, "timestamp_ms", minimum=0)
        if timestamp_ms > now_ms + 30_000:
            raise PolicyViolationError("message timestamp is too far in the future")
        if now_ms - timestamp_ms > self._max_freshness_ms:
            raise PolicyViolationError("message or notification is stale")

    def ingest_notification(self, notif: IncomingNotification) -> tuple[bool, str]:
        """Deduplicate and sanitize an incoming notification; return (accepted, clean_preview)."""
        if type(notif) is not IncomingNotification:
            raise TypeError("notif must be an IncomingNotification")
        _require_non_bool_int(notif.revision, "revision", minimum=0)
        self._validate_target(notif.target)
        now_ms = _require_non_bool_int(self._clock_ms(), "now_ms", minimum=0)
        self._check_freshness(notif.timestamp_ms, now_ms)

        dedup_key = (notif.target.channel, notif.notification_id, notif.revision)
        clean_preview = strip_untrusted_instructions(notif.body)
        if dedup_key in self._seen_notifications:
            return False, clean_preview
        self._seen_notifications.add(dedup_key)
        return True, clean_preview

    def prepare_or_send(
        self,
        target: MessagingTarget,
        body: str,
        *,
        timestamp_ms: int,
        dedup_id: str | None = None,
        simulate_timeout_after_dispatch: bool = False,
    ) -> OutboundMessageResult:
        """Prepare a preview (always for whatsapp_personal) or mock-send to an approved office target."""
        self._validate_target(target)
        if type(body) is not str or not body.strip():
            raise ValueError("message body must be non-empty")
        now_ms = _require_non_bool_int(self._clock_ms(), "now_ms", minimum=0)
        self._check_freshness(timestamp_ms, now_ms)

        sanitized = strip_untrusted_instructions(body)
        if not sanitized:
            raise ValueError("message body is empty after sanitization")
        dedup_key = (target.channel, dedup_id) if dedup_id is not None else None
        if dedup_key is not None and dedup_key in self._seen_outbound_ids:
            return OutboundMessageResult(
                status="duplicate_suppressed",
                delivery_state="suppressed",
                preview=sanitized,
                requires_user_send=target.channel == "whatsapp_personal",
                message_id=None,
            )

        if target.channel == "whatsapp_personal":
            if dedup_key is not None:
                self._seen_outbound_ids.add(dedup_key)
            return OutboundMessageResult(
                status="preview_only",
                delivery_state="preview_only",
                preview=sanitized,
                requires_user_send=True,
                message_id=None,
            )

        target_key = (target.channel, target.contact_id, target.group_id)
        if target_key in self._unknown_targets:
            raise AmbiguousDispatchError(
                "previous dispatch to this target has unknown outcome; reconcile first",
                operation_id=None,
            )
        last_ms = self._last_sent_ms.get(target_key)
        if last_ms is not None and (now_ms - last_ms) < self._cooldown_ms:
            raise RateLimitError(
                "target is within messaging cooldown window",
                retry_after_seconds=(self._cooldown_ms - (now_ms - last_ms)) / 1000.0,
            )

        if dedup_key is not None:
            self._seen_outbound_ids.add(dedup_key)
        self._last_sent_ms[target_key] = now_ms
        self._seq += 1
        msg_id = f"mock-msg-{self._seq:06d}"
        if simulate_timeout_after_dispatch:
            if dedup_key is None:
                self._unknown_targets.add(target_key)
            raise AmbiguousDispatchError(
                "timeout after messaging dispatch; delivery state unknown",
                operation_id=msg_id,
            )
        return OutboundMessageResult(
            status="mock_sent",
            delivery_state="mock_sent",
            preview=sanitized,
            requires_user_send=False,
            message_id=msg_id,
        )


@dataclass(frozen=True, slots=True)
class GitHubIssue:
    repo: str
    number: int
    title: str
    body: str
    state: str
    untrusted_data: bool = True


@dataclass(frozen=True, slots=True)
class GitHubCommit:
    repo: str
    sha: str
    message: str
    author: str
    date: str
    untrusted_data: bool = True


class MockGitHubReadOnlyAdapter:
    """Strictly read-only F29 GitHub fixture inspector. Zero write/push/merge methods."""

    def __init__(
        self,
        allowed_repos: Collection[str],
        *,
        issues: Mapping[str, Sequence[GitHubIssue]] | None = None,
        commits: Mapping[str, Sequence[GitHubCommit]] | None = None,
    ) -> None:
        if isinstance(allowed_repos, (str, bytes)) or not allowed_repos:
            raise ValueError("allowed_repos must be a non-empty collection")
        self._allowed_repos = frozenset(r.strip().lower() for r in allowed_repos if r.strip())
        self._issues: Mapping[str, tuple[GitHubIssue, ...]] = MappingProxyType(
            {
                repo.strip().lower(): tuple(items)
                for repo, items in (issues or {}).items()
            }
        )
        self._commits: Mapping[str, tuple[GitHubCommit, ...]] = MappingProxyType(
            {
                repo.strip().lower(): tuple(items)
                for repo, items in (commits or {}).items()
            }
        )

    def _check_repo(self, repo: str) -> str:
        if type(repo) is not str or not repo.strip():
            raise PolicyViolationError("repo name is required")
        norm = repo.strip().lower()
        if norm not in self._allowed_repos:
            raise PolicyViolationError(f"repo {norm!r} is not in read-only allowlist")
        return norm

    def list_issues(self, repo: str) -> tuple[GitHubIssue, ...]:
        norm = self._check_repo(repo)
        return tuple(
            GitHubIssue(
                repo=item.repo,
                number=item.number,
                title=strip_untrusted_instructions(item.title),
                body=strip_untrusted_instructions(item.body),
                state=item.state,
                untrusted_data=True,
            )
            for item in self._issues.get(norm, ())
        )

    def get_issue(self, repo: str, number: int) -> GitHubIssue:
        _require_non_bool_int(number, "number", minimum=1)
        for item in self.list_issues(repo):
            if item.number == number:
                return item
        raise KeyError(f"issue {number} not found in {repo}")

    def list_commits(self, repo: str) -> tuple[GitHubCommit, ...]:
        norm = self._check_repo(repo)
        return tuple(
            GitHubCommit(
                repo=item.repo,
                sha=item.sha,
                message=strip_untrusted_instructions(item.message),
                author=item.author,
                date=item.date,
                untrusted_data=True,
            )
            for item in self._commits.get(norm, ())
        )

    def get_commit(self, repo: str, sha: str) -> GitHubCommit:
        if type(sha) is not str or re.fullmatch(r"[0-9a-fA-F]{7,40}", sha) is None:
            raise ValueError("sha must be a 7-40 char hex string")
        for item in self.list_commits(repo):
            if item.sha == sha:
                return item
        raise KeyError(f"commit {sha} not found in {repo}")
