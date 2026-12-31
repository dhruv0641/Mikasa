"""Loopback-only local model inference port and adapters."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import http.client
import ipaddress
import json
import math
import re
import time
from typing import Any, Protocol
from urllib.parse import urlsplit

MAX_INPUT_CHARS = 65_536
MAX_OUTPUT_CHARS = 64_000
MAX_STREAM_BYTES = MAX_OUTPUT_CHARS * 4
MAX_INTENT_JSON_LEN = 256
MAX_NUM_CTX = 8192
MAX_NUM_PREDICT = 1024
MAX_TIMEOUT_S = 120.0
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


class InferenceError(Exception):
    """Typed generic inference error without remote payload leaks."""


@dataclass(frozen=True, slots=True)
class ModelRequest:
    model: str
    prompt: str
    system: str = ""
    think: bool = False
    format_schema: Mapping[str, Any] | None = None
    temperature: float = 0.0
    num_ctx: int = 2048
    num_predict: int = 128
    timeout_s: float = 30.0

    def __post_init__(self) -> None:
        if type(self.model) is not str or not self.model.strip() or _CTRL_RE.search(self.model):
            raise ValueError("model must be a non-empty control-free string")
        if type(self.prompt) is not str or not self.prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        if len(self.prompt) > MAX_INPUT_CHARS:
            raise ValueError(f"prompt must not exceed {MAX_INPUT_CHARS} chars")
        if type(self.system) is not str:
            raise TypeError("system must be a string")
        if len(self.system) > MAX_INPUT_CHARS:
            raise ValueError(f"system must not exceed {MAX_INPUT_CHARS} chars")
        if type(self.think) is not bool:
            raise TypeError("think must be a bool")
        if self.format_schema is not None and not isinstance(self.format_schema, Mapping):
            raise TypeError("format_schema must be a mapping or None")
        if (
            type(self.temperature) not in (int, float)
            or isinstance(self.temperature, bool)
            or not math.isfinite(self.temperature)
            or not 0.0 <= float(self.temperature) <= 2.0
        ):
            raise ValueError("temperature must be a finite number in 0.0..2.0")
        if type(self.num_ctx) is not int or not 1 <= self.num_ctx <= MAX_NUM_CTX:
            raise ValueError(f"num_ctx must be a strict int in 1..{MAX_NUM_CTX}")
        if type(self.num_predict) is not int or not 1 <= self.num_predict <= MAX_NUM_PREDICT:
            raise ValueError(f"num_predict must be a strict int in 1..{MAX_NUM_PREDICT}")
        if (
            type(self.timeout_s) not in (int, float)
            or isinstance(self.timeout_s, bool)
            or not math.isfinite(self.timeout_s)
            or not 0.1 <= float(self.timeout_s) <= MAX_TIMEOUT_S
        ):
            raise ValueError(f"timeout_s must be a finite number in 0.1..{MAX_TIMEOUT_S}")


@dataclass(frozen=True, slots=True)
class ModelResponse:
    text: str
    model: str
    done: bool
    latency_ms: float


class ModelProvider(Protocol):
    def generate(self, req: ModelRequest) -> ModelResponse: ...

    def stream(self, req: ModelRequest) -> Iterator[str]: ...


def _validate_loopback_base_url(base_url: str) -> tuple[str, int, str]:
    if type(base_url) is not str or not base_url or _CTRL_RE.search(base_url):
        raise ValueError("base_url must be a valid loopback HTTP URL")
    parsed = urlsplit(base_url)
    if parsed.scheme != "http":
        raise ValueError("only http scheme is allowed for loopback Ollama adapter")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("userinfo is not allowed in base_url")
    if parsed.query or parsed.fragment:
        raise ValueError("query and fragment are not allowed in base_url")
    if parsed.path not in ("", "/"):
        raise ValueError("base_url path must be empty or '/'")
    host = parsed.hostname
    if host is None:
        raise ValueError("base_url must specify 127.0.0.1")
    try:
        addr = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError as exc:
        raise ValueError("only literal 127.0.0.1 loopback host is allowed") from exc
    if addr != ipaddress.IPv4Address("127.0.0.1"):
        raise ValueError("only literal 127.0.0.1 loopback host is allowed")
    port = 11434 if parsed.port is None else parsed.port
    if not 1 <= port <= 65535:
        raise ValueError("port must be in 1..65535")
    prefix = parsed.path.rstrip("/")
    return "127.0.0.1", port, prefix


class LoopbackOllamaAdapter:
    """Strict 127.0.0.1 Ollama HTTP client. No redirects, keys, or remote hosts."""

    def __init__(self, base_url: str = "http://127.0.0.1:11434") -> None:
        self._host, self._port, self._prefix = _validate_loopback_base_url(base_url)

    def _build_body(self, req: ModelRequest, *, stream: bool) -> bytes:
        payload: dict[str, Any] = {
            "model": req.model,
            "prompt": req.prompt,
            "stream": stream,
            "think": req.think,
            "options": {
                "temperature": float(req.temperature),
                "num_ctx": req.num_ctx,
                "num_predict": req.num_predict,
            },
        }
        if req.system:
            payload["system"] = req.system
        if req.format_schema is not None:
            payload["format"] = dict(req.format_schema)
        return json.dumps(payload).encode("utf-8")

    def _open_response(
        self,
        req: ModelRequest,
        *,
        stream: bool,
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        if type(req) is not ModelRequest:
            raise TypeError("req must be a ModelRequest")
        conn = http.client.HTTPConnection(self._host, self._port, timeout=float(req.timeout_s))
        try:
            body = self._build_body(req, stream=stream)
            conn.request(
                "POST",
                f"{self._prefix}/api/generate",
                body=body,
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            if 300 <= resp.status < 400:
                raise InferenceError("redirects are forbidden")
            if resp.status != 200:
                raise InferenceError(f"ollama returned HTTP {resp.status}")
            return conn, resp
        except InferenceError:
            conn.close()
            raise
        except Exception as exc:
            conn.close()
            raise InferenceError(f"loopback inference failed: {type(exc).__name__}") from exc

    def generate(self, req: ModelRequest) -> ModelResponse:
        started = time.perf_counter()
        conn, resp = self._open_response(req, stream=False)
        try:
            raw = resp.read(MAX_OUTPUT_CHARS + 1)
            if len(raw) > MAX_OUTPUT_CHARS:
                raise InferenceError("response exceeded output bound")
            obj = json.loads(raw.decode("utf-8"))
            if type(obj) is not dict or type(obj.get("response")) is not str:
                raise InferenceError("invalid ollama response payload")
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            return ModelResponse(
                text=obj["response"],
                model=obj["model"] if type(obj.get("model")) is str else req.model,
                done=obj["done"] is True if "done" in obj else True,
                latency_ms=elapsed_ms,
            )
        except InferenceError:
            raise
        except Exception as exc:
            raise InferenceError(f"invalid ollama response: {type(exc).__name__}") from exc
        finally:
            conn.close()

    def stream(self, req: ModelRequest) -> Iterator[str]:
        started = time.monotonic()
        conn, resp = self._open_response(req, stream=True)
        total_chars = 0
        total_bytes = 0
        try:
            while True:
                if time.monotonic() - started > float(req.timeout_s):
                    raise InferenceError("stream timed out")
                line = resp.readline(MAX_OUTPUT_CHARS + 1)
                if not line:
                    break
                total_bytes += len(line)
                if total_bytes > MAX_STREAM_BYTES:
                    raise InferenceError("stream exceeded byte bound")
                if len(line) > MAX_OUTPUT_CHARS:
                    raise InferenceError("stream chunk exceeded output bound")
                stripped = line.strip()
                if not stripped:
                    continue
                obj = json.loads(stripped.decode("utf-8"))
                if type(obj) is not dict:
                    raise InferenceError("invalid stream chunk")
                chunk = obj.get("response")
                if chunk is not None:
                    if type(chunk) is not str:
                        raise InferenceError("invalid stream response field")
                    total_chars += len(chunk)
                    if total_chars > MAX_OUTPUT_CHARS:
                        raise InferenceError("stream exceeded total output bound")
                    if chunk:
                        yield chunk
                if obj.get("done") is True:
                    break
        except InferenceError:
            raise
        except Exception as exc:
            raise InferenceError(f"stream failed: {type(exc).__name__}") from exc
        finally:
            conn.close()


class FakeModelProvider:
    """Deterministic in-memory provider for tests."""

    def __init__(
        self,
        responses: Mapping[str, str] | None = None,
        *,
        default_response: str = '{"intent":"unknown"}',
    ) -> None:
        self._responses = dict(responses) if responses is not None else {}
        self._default_response = default_response
        self.requests: list[ModelRequest] = []

    def generate(self, req: ModelRequest) -> ModelResponse:
        if type(req) is not ModelRequest:
            raise TypeError("req must be a ModelRequest")
        self.requests.append(req)
        text = self._responses.get(req.prompt, self._default_response)
        return ModelResponse(text=text, model=req.model, done=True, latency_ms=0.0)

    def stream(self, req: ModelRequest) -> Iterator[str]:
        response = self.generate(req)
        mid = len(response.text) // 2
        if mid > 0:
            yield response.text[:mid]
        if response.text[mid:]:
            yield response.text[mid:]


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key")
        obj[key] = value
    return obj


def parse_intent_json(raw: str, allowed_intents: frozenset[str]) -> str | None:
    """Parse strict JSON object {"intent": "<allowed>"} or return None."""
    if type(raw) is not str or type(allowed_intents) is not frozenset:
        return None
    stripped = raw.strip()
    if not stripped or len(stripped) > MAX_INTENT_JSON_LEN:
        return None
    try:
        obj = json.loads(stripped, object_pairs_hook=_no_duplicate_keys)
    except (ValueError, RecursionError):
        return None
    if type(obj) is not dict or set(obj.keys()) != {"intent"}:
        return None
    intent = obj["intent"]
    if type(intent) is not str or intent not in allowed_intents:
        return None
    return intent
