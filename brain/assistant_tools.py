"""Local read-only and preview-only P2 assistant modules (F08, F09, F11, F12, F19, F30).

Zero network, zero autonomous code patching, zero shell execution, zero real
smart-home actuation, and zero new dependencies (stdlib + optional pypdf).
"""

import ast
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import difflib
import hashlib
import io
import json
from pathlib import Path
import re
from types import MappingProxyType

from brain.integrations import redact_secrets
from brain.policy import classify_prohibited_alias

MAX_SOURCE_CHARS = 200_000
MAX_TRACEBACK_CHARS = 64_000
MAX_PDF_BYTES = 16 * 1024 * 1024
MAX_PDF_PAGES = 200
MAX_DIFF_CHARS = 200_000

_FRAME_RE = re.compile(r'File "([^"]+)", line (\d+), in (.+)')
_EXC_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Warning)?):\s*(.*)$")
_ALLOWED_SMART_HOME_ACTIONS = frozenset({"light.set", "fan.set"})
_BLOCKED_SMART_HOME_TYPES = frozenset({"lock", "camera", "alarm", "security", "heater", "oven", "stove"})
_BLOCKED_TERMINAL_CMDS = frozenset(
    {
        "rm", "del", "erase", "rmdir", "format", "diskpart", "shutdown", "reboot",
        "reg", "regedit", "netsh", "sc", "icacls", "takeown", "set-executionpolicy",
        "curl", "wget", "invoke-webrequest", "invoke-restmethod", "powershell", "pwsh",
        "cmd", "sh", "bash", "zsh", "python", "python3", "node", "wscript", "cscript",
        "mshta", "rundll32", "certutil", "bitsadmin", "nc", "ncat", "netcat", "socat",
        "winget", "choco", "pip", "npm", "sudo", "chmod", "chown", "dd", "mkfs", "ssh", "scp",
    }
)
_SCRIPT_EXTS = (".exe", ".bat", ".cmd", ".ps1", ".sh", ".com")


def _require_str(value: object, field: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


# ---------------------------------------------------------------------------
# F08 · Local read-only Python code explanation (never exports source)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CodeExplanation:
    language: str
    line_count: int
    imports: tuple[str, ...]
    classes: tuple[str, ...]
    functions: tuple[str, ...]
    branch_count: int
    exported: bool = False


def explain_local_python(source: str) -> CodeExplanation:
    """Summarize Python source locally via AST without exporting or modifying it."""
    if type(source) is not str:
        raise TypeError("source must be a str")
    if len(source) > MAX_SOURCE_CHARS:
        raise ValueError("source exceeds maximum allowed length")
    try:
        tree = ast.parse(source)
    except RecursionError as exc:
        raise ValueError("source nesting too deep to parse safely") from exc
    imports: set[str] = set()
    classes: list[str] = []
    functions: list[str] = []
    branches = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
        elif isinstance(node, ast.ClassDef):
            classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node.name)
        elif isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.ExceptHandler)):
            branches += 1
    return CodeExplanation(
        language="python",
        line_count=len(source.splitlines()),
        imports=tuple(sorted(imports)),
        classes=tuple(classes),
        functions=tuple(functions),
        branch_count=branches,
        exported=False,
    )


# ---------------------------------------------------------------------------
# F09 · Local failure / traceback explanation (never prepares patches)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TraceFrame:
    file_name: str
    line_no: int
    func_name: str


@dataclass(frozen=True, slots=True)
class FailureExplanation:
    exception_type: str
    message: str
    frames: tuple[TraceFrame, ...]
    top_location: str
    patch_generated: bool = False


def explain_traceback(traceback_text: str) -> FailureExplanation:
    """Parse a Python traceback locally without autonomously preparing patches."""
    text = _require_str(traceback_text, "traceback_text")
    if len(text) > MAX_TRACEBACK_CHARS:
        raise ValueError("traceback_text exceeds maximum allowed length")
    frames: list[TraceFrame] = []
    exc_type = "UnknownError"
    exc_msg = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        frame_match = _FRAME_RE.match(line)
        if frame_match:
            # Split both POSIX and Windows separators so full paths stay redacted on any OS.
            raw_path = frame_match.group(1)
            frames.append(
                TraceFrame(
                    file_name=re.split(r"[\\/]+", raw_path)[-1],
                    line_no=int(frame_match.group(2)),
                    func_name=frame_match.group(3),
                )
            )
            continue
        exc_match = _EXC_LINE_RE.match(line)
        if exc_match and "Traceback" not in line:
            exc_type = exc_match.group(1)
            exc_msg = redact_secrets(exc_match.group(2))[:300]
    top_loc = f"{frames[-1].file_name}:{frames[-1].line_no}" if frames else "unknown"
    return FailureExplanation(
        exception_type=exc_type,
        message=exc_msg,
        frames=tuple(frames),
        top_location=top_loc,
        patch_generated=False,
    )


# ---------------------------------------------------------------------------
# F11 · Local PDF page citation distinguishing embedded text vs OCR-needed
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PdfPageExcerpt:
    page: int  # 1-indexed
    source: str  # "embedded" or "ocr_required"
    text: str


def extract_pdf_citations(
    pdf_bytes: bytes,
    *,
    max_chars_per_page: int = 2000,
    max_pdf_bytes: int = MAX_PDF_BYTES,
    max_pages: int = MAX_PDF_PAGES,
) -> tuple[PdfPageExcerpt, ...]:
    """Extract 1-indexed page text locally via pypdf, flagging pages needing OCR."""
    if type(pdf_bytes) is not bytes or not pdf_bytes:
        raise ValueError("pdf_bytes must be non-empty bytes")
    if len(pdf_bytes) > max_pdf_bytes:
        raise ValueError("pdf_bytes exceeds maximum allowed size")
    if type(max_chars_per_page) is not int or max_chars_per_page < 1:
        raise ValueError("max_chars_per_page must be a positive int")
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    if reader.is_encrypted:
        raise PermissionError("encrypted PDFs cannot be extracted without explicit decryption")
    if len(reader.pages) > max_pages:
        raise ValueError("PDF exceeds maximum allowed page count")
    pages: list[PdfPageExcerpt] = []
    for idx, page in enumerate(reader.pages, start=1):
        extracted = (page.extract_text() or "").strip()
        if extracted:
            pages.append(
                PdfPageExcerpt(page=idx, source="embedded", text=extracted[:max_chars_per_page])
            )
        else:
            pages.append(PdfPageExcerpt(page=idx, source="ocr_required", text=""))
    return tuple(pages)


# ---------------------------------------------------------------------------
# F12 · Office/document change preview (never mutates files)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DocumentChangePreview:
    document_name: str
    changed_lines: int
    unified_diff: str
    preview_digest: str
    saved: bool = False


def preview_document_change(
    document_name: str,
    before_text: str,
    after_text: str,
) -> DocumentChangePreview:
    """Build an immutable unified diff preview and SHA-256 digest without saving."""
    name = _require_str(document_name, "document_name")
    if "/" in name or "\\" in name or ".." in name or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError("document_name must be a plain filename without path separators")
    if type(before_text) is not str or type(after_text) is not str:
        raise TypeError("before_text and after_text must be str")
    if len(before_text) > MAX_DIFF_CHARS or len(after_text) > MAX_DIFF_CHARS:
        raise ValueError("document text exceeds maximum allowed preview size")
    diff_lines = list(
        difflib.unified_diff(
            before_text.splitlines(),
            after_text.splitlines(),
            fromfile=f"a/{name}",
            tofile=f"b/{name}",
            lineterm="",
        )
    )
    changed = sum(
        1 for line in diff_lines if (line.startswith("+") and not line.startswith("+++"))
        or (line.startswith("-") and not line.startswith("---"))
    )
    unified = "\n".join(diff_lines)
    digest = hashlib.sha256(f"{name}\n{unified}".encode("utf-8")).hexdigest()
    return DocumentChangePreview(
        document_name=name,
        changed_lines=changed,
        unified_diff=unified,
        preview_digest=digest,
        saved=False,
    )


# ---------------------------------------------------------------------------
# F19 · Terminal approval preview builder (never executes commands)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TerminalPreview:
    argv: tuple[str, ...]
    cwd: str
    timeout_s: int
    digest: str
    requires_one_time_approval: bool = True
    executed: bool = False


def build_terminal_preview(
    argv: Sequence[str],
    cwd: str,
    timeout_s: int,
) -> TerminalPreview:
    """Validate and hash an exact argv preview for one-time approval (no execution)."""
    if not isinstance(argv, Sequence) or isinstance(argv, (str, bytes)) or not argv:
        raise ValueError("argv must be a non-empty sequence of strings")
    if type(timeout_s) is not int or not (1 <= timeout_s <= 60):
        raise ValueError("timeout_s must be an int in 1..60")
    clean_cwd = _require_str(cwd, "cwd")
    if ".." in re.split(r"[\\/]+", clean_cwd) or any(ord(c) < 32 or ord(c) == 127 for c in clean_cwd):
        raise ValueError("cwd must not contain traversal or control characters")
    if classify_prohibited_alias(clean_cwd) is not None:
        raise PermissionError("prohibited action alias detected in cwd")

    clean_argv: list[str] = []
    for part in argv:
        if type(part) is not str or not part or any(ord(c) < 32 or ord(c) == 127 for c in part):
            raise ValueError("argv entries must be non-empty control-free strings")
        if classify_prohibited_alias(part) is not None:
            raise PermissionError("prohibited action alias detected in command")
        clean_argv.append(part)

    # Also scan joined argv to catch split phrases like ["disable", "firewall"].
    if classify_prohibited_alias(" ".join(clean_argv)) is not None:
        raise PermissionError("prohibited action alias detected across command arguments")

    exe_name = re.split(r"[\\/]+", clean_argv[0])[-1].lower()
    for ext in _SCRIPT_EXTS:
        if exe_name.endswith(ext):
            exe_name = exe_name[: -len(ext)]
            break
    if exe_name in _BLOCKED_TERMINAL_CMDS:
        raise PermissionError(f"command {exe_name!r} is blocked by policy")

    payload = json.dumps(
        {"argv": clean_argv, "cwd": clean_cwd, "timeout_s": timeout_s},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return TerminalPreview(
        argv=tuple(clean_argv),
        cwd=clean_cwd,
        timeout_s=timeout_s,
        digest=hashlib.sha256(payload).hexdigest(),
        requires_one_time_approval=True,
        executed=False,
    )


# ---------------------------------------------------------------------------
# F30 · Low-risk smart-home adapter with mandatory positive state readback
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SmartHomeDevice:
    device_id: str
    device_type: str  # "light", "fan" (locks/security/heaters blocked)
    power: bool


@dataclass(frozen=True, slots=True)
class SmartHomeResult:
    device_id: str
    requested_power: bool
    readback_power: bool
    verified: bool


class MockSmartHomeAdapter:
    """Synthetic low-risk smart-home adapter requiring positive readback."""

    def __init__(self, devices: Sequence[SmartHomeDevice], *, simulate_stale_readback: bool = False) -> None:
        self._devices: dict[str, SmartHomeDevice] = {}
        for dev in devices:
            if type(dev) is not SmartHomeDevice:
                raise TypeError("expected SmartHomeDevice")
            self._devices[dev.device_id] = dev
        self._simulate_stale = simulate_stale_readback

    def snapshot(self) -> Mapping[str, SmartHomeDevice]:
        return MappingProxyType(dict(self._devices))

    def set_power(self, device_id: str, action: str, *, power: bool) -> SmartHomeResult:
        dev_id = _require_str(device_id, "device_id")
        if type(power) is not bool:
            raise TypeError("power must be a bool")
        if action not in _ALLOWED_SMART_HOME_ACTIONS:
            raise PermissionError(f"unsupported smart-home action: {action!r}")
        dev = self._devices.get(dev_id)
        if dev is None:
            raise KeyError(f"unknown device: {dev_id}")
        if dev.device_type.lower() in _BLOCKED_SMART_HOME_TYPES:
            raise PermissionError(f"high-risk device type blocked: {dev.device_type}")
        if dev.device_type.lower() not in ("light", "fan"):
            raise PermissionError(f"device type not allowlisted: {dev.device_type}")

        # Apply state unless simulating a failed/stale device readback.
        if not self._simulate_stale:
            self._devices[dev_id] = SmartHomeDevice(dev.device_id, dev.device_type, power)
        observed = self._devices[dev_id].power
        return SmartHomeResult(
            device_id=dev_id,
            requested_power=power,
            readback_power=observed,
            verified=(observed is power),
        )
