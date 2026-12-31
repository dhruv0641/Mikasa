"""Standard-user read-only Windows resource probe and allowlisted app resolver."""

from collections.abc import Mapping
import csv
from dataclasses import dataclass
import math
import re
import subprocess
import time
from types import MappingProxyType
import unicodedata

import psutil

_MIB = 1024 * 1024
_NVIDIA_SMI_TIMEOUT_S = 3
_NVIDIA_SMI_ARGV: tuple[str, ...] = (
    "nvidia-smi",
    "--query-gpu=name,memory.total,memory.free,temperature.gpu,utilization.gpu",
    "--format=csv,noheader,nounits",
)
_UNAVAILABLE_TOKENS = frozenset({"", "n/a", "na", "not supported", "unknown", "unknown error"})
_SAFE_APP_NAME_RE = re.compile(r"[a-z0-9][a-z0-9 _-]{0,63}")
_REJECTED_UNICODE_CATEGORIES = frozenset({"Cc", "Cf", "Cs"})
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True, slots=True)
class ResourceSnapshot:
    cpu_percent: float
    ram_total_bytes: int
    ram_available_bytes: int
    ram_percent: float
    disk_total_bytes: int | None
    disk_free_bytes: int | None
    battery_percent: float | None
    power_plugged: bool | None
    gpu_name: str | None
    vram_total_mib: int | None
    vram_free_mib: int | None
    gpu_temp_c: int | None
    gpu_util_percent: int | None
    heartbeat_ms: int
    status: str


@dataclass(frozen=True, slots=True)
class AllowlistedApp:
    logical_name: str
    target_id: str
    description: str = ""


DEFAULT_APP_ALLOWLIST: Mapping[str, AllowlistedApp] = MappingProxyType(
    {
        "calculator": AllowlistedApp(
            logical_name="calculator",
            target_id="Microsoft.WindowsCalculator_8wekyb3d8bbwe!App",
            description="Windows Calculator",
        ),
        "notepad": AllowlistedApp(
            logical_name="notepad",
            target_id="notepad.exe",
            description="Windows Notepad",
        ),
        "clock": AllowlistedApp(
            logical_name="clock",
            target_id="Microsoft.WindowsAlarms_8wekyb3d8bbwe!App",
            description="Windows Clock",
        ),
    }
)


def _is_unavailable_token(value: str) -> bool:
    stripped = value.strip()
    return (
        not stripped
        or stripped.startswith("[")
        or stripped.lower() in _UNAVAILABLE_TOKENS
    )


def _parse_optional_int(value: str, *, min_value: int, max_value: int | None = None) -> int | None:
    if _is_unavailable_token(value):
        return None
    try:
        parsed = int(value.strip(), 10)
    except ValueError:
        return None
    if parsed < min_value or (max_value is not None and parsed > max_value):
        return None
    return parsed


def _parse_nvidia_smi_csv(
    output: str,
) -> tuple[str | None, int | None, int | None, int | None, int | None, bool]:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return None, None, None, None, None, False
    try:
        fields = next(csv.reader([lines[0]]))
    except (csv.Error, StopIteration):
        return None, None, None, None, None, False
    if len(fields) != 5:
        return None, None, None, None, None, False

    raw_name, raw_total, raw_free, raw_temp, raw_util = fields
    gpu_name = None if _is_unavailable_token(raw_name) else raw_name.strip()
    vram_total_mib = _parse_optional_int(raw_total, min_value=0)
    vram_free_mib = _parse_optional_int(raw_free, min_value=0)
    gpu_temp_c = _parse_optional_int(raw_temp, min_value=-50, max_value=150)
    gpu_util_percent = _parse_optional_int(raw_util, min_value=0, max_value=100)

    if (
        vram_total_mib is not None
        and vram_free_mib is not None
        and vram_free_mib > vram_total_mib
    ):
        vram_free_mib = None

    has_numeric_metric = any(
        value is not None
        for value in (vram_total_mib, vram_free_mib, gpu_temp_c, gpu_util_percent)
    )
    return gpu_name, vram_total_mib, vram_free_mib, gpu_temp_c, gpu_util_percent, has_numeric_metric


def _query_gpu() -> tuple[str | None, int | None, int | None, int | None, int | None, bool]:
    try:
        completed = subprocess.run(
            list(_NVIDIA_SMI_ARGV),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            timeout=_NVIDIA_SMI_TIMEOUT_S,
            check=False,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, None, None, None, None, False
    if completed.returncode != 0 or not isinstance(completed.stdout, str):
        return None, None, None, None, None, False
    return _parse_nvidia_smi_csv(completed.stdout)


def _query_disk(disk_path: str) -> tuple[int | None, int | None, bool]:
    if type(disk_path) is not str or not disk_path or "\x00" in disk_path:
        return None, None, False
    try:
        usage = psutil.disk_usage(disk_path)
    except (OSError, ValueError):
        return None, None, False
    return int(usage.total), int(usage.free), True


def _query_battery() -> tuple[float | None, bool | None, bool]:
    try:
        battery = psutil.sensors_battery()
    except (OSError, NotImplementedError, RuntimeError):
        return None, None, False
    if battery is None:
        # Desktops legitimately lack a battery; absence is not a probe failure.
        return None, None, True
    raw_percent = battery.percent
    battery_percent: float | None = None
    if not isinstance(raw_percent, bool) and isinstance(raw_percent, (int, float)):
        percent = float(raw_percent)
        if math.isfinite(percent) and 0.0 <= percent <= 100.0:
            battery_percent = percent
    power_plugged = battery.power_plugged if type(battery.power_plugged) is bool else None
    return battery_percent, power_plugged, True


def collect_resource_snapshot(
    disk_path: str = "E:\\",
    *,
    include_gpu: bool = True,
    now_ms: int | None = None,
) -> ResourceSnapshot:
    if type(include_gpu) is not bool:
        raise ValueError("include_gpu must be a bool")
    if now_ms is None:
        heartbeat_ms = time.time_ns() // 1_000_000
    elif type(now_ms) is int and now_ms >= 0:
        heartbeat_ms = now_ms
    else:
        raise ValueError("now_ms must be a non-negative int or None")

    cpu_percent = float(psutil.cpu_percent(interval=0.05))
    vm = psutil.virtual_memory()
    ram_total_bytes = int(vm.total)
    ram_available_bytes = int(vm.available)
    ram_percent = float(vm.percent)

    degraded = not (math.isfinite(cpu_percent) and math.isfinite(ram_percent))

    disk_total_bytes, disk_free_bytes, disk_ok = _query_disk(disk_path)
    if not disk_ok:
        degraded = True

    battery_percent, power_plugged, battery_ok = _query_battery()
    if not battery_ok:
        degraded = True

    if include_gpu:
        (
            gpu_name,
            vram_total_mib,
            vram_free_mib,
            gpu_temp_c,
            gpu_util_percent,
            gpu_ok,
        ) = _query_gpu()
        if not gpu_ok:
            degraded = True
    else:
        gpu_name = None
        vram_total_mib = None
        vram_free_mib = None
        gpu_temp_c = None
        gpu_util_percent = None

    return ResourceSnapshot(
        cpu_percent=cpu_percent,
        ram_total_bytes=ram_total_bytes,
        ram_available_bytes=ram_available_bytes,
        ram_percent=ram_percent,
        disk_total_bytes=disk_total_bytes,
        disk_free_bytes=disk_free_bytes,
        battery_percent=battery_percent,
        power_plugged=power_plugged,
        gpu_name=gpu_name,
        vram_total_mib=vram_total_mib,
        vram_free_mib=vram_free_mib,
        gpu_temp_c=gpu_temp_c,
        gpu_util_percent=gpu_util_percent,
        heartbeat_ms=heartbeat_ms,
        status="degraded" if degraded else "ok",
    )


def model_launch_decision(
    snapshot: ResourceSnapshot,
    required_model_mib: int,
    os_reserve_mib: int = 2048,
) -> tuple[bool, str]:
    if type(snapshot) is not ResourceSnapshot:
        return False, "invalid_snapshot"
    if type(required_model_mib) is not int or required_model_mib <= 0:
        return False, "invalid_required_model_mib"
    if type(os_reserve_mib) is not int or os_reserve_mib < 0:
        return False, "invalid_os_reserve_mib"
    if type(snapshot.ram_available_bytes) is not int or snapshot.ram_available_bytes < 0:
        return False, "invalid_ram_snapshot"
    if snapshot.vram_free_mib is not None and (
        type(snapshot.vram_free_mib) is not int or snapshot.vram_free_mib < 0
    ):
        return False, "invalid_vram_snapshot"

    ram_available_mib = snapshot.ram_available_bytes // _MIB
    ram_needed_mib = required_model_mib + os_reserve_mib
    if ram_available_mib < ram_needed_mib:
        return (
            False,
            f"insufficient_ram: need {ram_needed_mib} MiB "
            f"({required_model_mib} MiB model + {os_reserve_mib} MiB reserve), "
            f"have {ram_available_mib} MiB",
        )

    if snapshot.vram_free_mib is None:
        return (
            True,
            f"ok_ram_only_vram_unmeasured: need {ram_needed_mib} MiB RAM, "
            f"have {ram_available_mib} MiB",
        )

    if snapshot.vram_free_mib < required_model_mib:
        return (
            False,
            f"insufficient_vram: need {required_model_mib} MiB, "
            f"have {snapshot.vram_free_mib} MiB",
        )

    return (
        True,
        f"ok_ram_and_vram: RAM {ram_available_mib}/{ram_needed_mib} MiB, "
        f"VRAM {snapshot.vram_free_mib}/{required_model_mib} MiB",
    )


def _normalize_app_name(raw: object) -> str | None:
    if type(raw) is not str:
        return None
    if any(unicodedata.category(ch) in _REJECTED_UNICODE_CATEGORIES for ch in raw):
        return None
    normalized = unicodedata.normalize("NFKC", raw)
    if any(unicodedata.category(ch) in _REJECTED_UNICODE_CATEGORIES for ch in normalized):
        return None
    collapsed = " ".join(normalized.strip().lower().split())
    if not collapsed or _SAFE_APP_NAME_RE.fullmatch(collapsed) is None:
        return None
    return collapsed


def resolve_app_launch(
    name: str,
    allowlist: Mapping[str, AllowlistedApp],
) -> AllowlistedApp | None:
    if not isinstance(allowlist, Mapping):
        return None
    key = _normalize_app_name(name)
    if key is None:
        return None
    for raw_key, entry in allowlist.items():
        if _normalize_app_name(raw_key) == key and type(entry) is AllowlistedApp:
            return entry
    return None
