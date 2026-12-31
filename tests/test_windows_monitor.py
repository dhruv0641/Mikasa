from dataclasses import replace
import math
import os
import subprocess
import unittest
from unittest.mock import patch

from apps.windows.monitor import (
    AllowlistedApp,
    DEFAULT_APP_ALLOWLIST,
    ResourceSnapshot,
    collect_resource_snapshot,
    model_launch_decision,
    resolve_app_launch,
)


def _make_snapshot(
    *,
    ram_available_mib: int = 3500,
    vram_total_mib: int | None = 4096,
    vram_free_mib: int | None = 3964,
    status: str = "ok",
) -> ResourceSnapshot:
    return ResourceSnapshot(
        cpu_percent=12.5,
        ram_total_bytes=16 * 1024 * 1024 * 1024,
        ram_available_bytes=ram_available_mib * 1024 * 1024,
        ram_percent=78.0,
        disk_total_bytes=100 * 1024 * 1024 * 1024,
        disk_free_bytes=90 * 1024 * 1024 * 1024,
        battery_percent=100.0,
        power_plugged=True,
        gpu_name="NVIDIA GeForce RTX 3050 Laptop GPU" if vram_total_mib is not None else None,
        vram_total_mib=vram_total_mib,
        vram_free_mib=vram_free_mib,
        gpu_temp_c=52 if vram_total_mib is not None else None,
        gpu_util_percent=0 if vram_total_mib is not None else None,
        heartbeat_ms=1_700_000_000_000,
        status=status,
    )


class _StrSub(str):
    def __str__(self) -> str:
        return "calculator"


class WindowsMonitorTests(unittest.TestCase):
    def test_dataclasses_are_frozen_and_slotted(self):
        snap = _make_snapshot()
        app = DEFAULT_APP_ALLOWLIST["calculator"]
        self.assertFalse(hasattr(snap, "__dict__"))
        self.assertFalse(hasattr(app, "__dict__"))
        with self.assertRaises(AttributeError):
            snap.status = "degraded"  # type: ignore[misc]
        with self.assertRaises(AttributeError):
            app.target_id = "evil.exe"  # type: ignore[misc]

    def test_live_resource_snapshot_smoke(self):
        snap = collect_resource_snapshot(disk_path="E:\\", include_gpu=True)
        self.assertIsInstance(snap, ResourceSnapshot)
        self.assertIsInstance(snap.cpu_percent, float)
        self.assertTrue(math.isfinite(snap.cpu_percent))
        self.assertGreaterEqual(snap.cpu_percent, 0.0)
        self.assertGreater(snap.ram_total_bytes, 0)
        self.assertGreater(snap.ram_available_bytes, 0)
        self.assertLessEqual(snap.ram_available_bytes, snap.ram_total_bytes)
        self.assertTrue(math.isfinite(snap.ram_percent))
        self.assertIsInstance(snap.heartbeat_ms, int)
        self.assertGreater(snap.heartbeat_ms, 0)
        self.assertIn(snap.status, ("ok", "degraded"))
        if snap.disk_total_bytes is not None:
            self.assertGreater(snap.disk_total_bytes, 0)
            self.assertIsNotNone(snap.disk_free_bytes)

    def test_collect_uses_explicit_now_ms_and_skips_gpu_when_disabled(self):
        with patch("apps.windows.monitor.subprocess.run") as mock_run:
            snap = collect_resource_snapshot(include_gpu=False, now_ms=12345)
        mock_run.assert_not_called()
        self.assertEqual(snap.heartbeat_ms, 12345)
        self.assertIsNone(snap.gpu_name)
        self.assertIsNone(snap.vram_total_mib)
        self.assertIsNone(snap.vram_free_mib)
        self.assertIsNone(snap.gpu_temp_c)
        self.assertIsNone(snap.gpu_util_percent)

    def test_collect_rejects_invalid_now_ms_and_include_gpu(self):
        for bad_now in (-1, True, False, 1.5, "100"):
            with self.subTest(now_ms=bad_now):
                with self.assertRaises(ValueError):
                    collect_resource_snapshot(include_gpu=False, now_ms=bad_now)  # type: ignore[arg-type]
        for bad_flag in (1, 0, "true", None):
            with self.subTest(include_gpu=bad_flag):
                with self.assertRaises(ValueError):
                    collect_resource_snapshot(include_gpu=bad_flag)  # type: ignore[arg-type]

    def test_collect_invalid_disk_path_degrades_gracefully(self):
        snap = collect_resource_snapshot(disk_path="Z:\\__nonexistent_mikasa__", include_gpu=False)
        self.assertIsNone(snap.disk_total_bytes)
        self.assertIsNone(snap.disk_free_bytes)
        self.assertEqual(snap.status, "degraded")

    def test_nvidia_smi_valid_csv(self):
        completed = subprocess.CompletedProcess(
            args=["nvidia-smi"],
            returncode=0,
            stdout="NVIDIA GeForce RTX 3050 Laptop GPU, 4096, 3964, 52, 7\n",
            stderr="",
        )
        with (
            patch("apps.windows.monitor.subprocess.run", return_value=completed) as mock_run,
            patch("apps.windows.monitor.psutil.sensors_battery", return_value=None),
        ):
            snap = collect_resource_snapshot(disk_path=os.path.abspath(os.sep), include_gpu=True, now_ms=100)
        args, kwargs = mock_run.call_args
        self.assertIsInstance(args[0], list)
        self.assertEqual(args[0][0], "nvidia-smi")
        self.assertIs(kwargs["shell"], False)
        self.assertEqual(kwargs["timeout"], 3)
        self.assertEqual(snap.gpu_name, "NVIDIA GeForce RTX 3050 Laptop GPU")
        self.assertEqual(snap.vram_total_mib, 4096)
        self.assertEqual(snap.vram_free_mib, 3964)
        self.assertEqual(snap.gpu_temp_c, 52)
        self.assertEqual(snap.gpu_util_percent, 7)
        self.assertIsNone(snap.battery_percent)
        self.assertIsNone(snap.power_plugged)
        self.assertEqual(snap.status, "ok")

    def test_nvidia_smi_malformed_and_na_output(self):
        cases = (
            "not enough fields",
            "GPU, N/A, [Not Supported], bad, 999",
            "",
        )
        for stdout in cases:
            with self.subTest(stdout=stdout):
                completed = subprocess.CompletedProcess(
                    args=["nvidia-smi"],
                    returncode=0,
                    stdout=stdout,
                    stderr="",
                )
                with patch("apps.windows.monitor.subprocess.run", return_value=completed):
                    snap = collect_resource_snapshot(include_gpu=True, now_ms=100)
                self.assertEqual(snap.status, "degraded")
                self.assertIsNone(snap.vram_free_mib)
                self.assertIsNone(snap.gpu_util_percent)

    def test_nvidia_smi_timeout_missing_and_nonzero_exit(self):
        effects = (
            subprocess.TimeoutExpired(cmd="nvidia-smi", timeout=3),
            FileNotFoundError("nvidia-smi not found"),
            subprocess.CompletedProcess(args=["nvidia-smi"], returncode=1, stdout="", stderr="err"),
        )
        for effect in effects:
            with self.subTest(effect=type(effect).__name__):
                if isinstance(effect, Exception):
                    patcher = patch("apps.windows.monitor.subprocess.run", side_effect=effect)
                else:
                    patcher = patch("apps.windows.monitor.subprocess.run", return_value=effect)
                with patcher:
                    snap = collect_resource_snapshot(include_gpu=True, now_ms=100)
                self.assertIsNone(snap.gpu_name)
                self.assertIsNone(snap.vram_total_mib)
                self.assertIsNone(snap.vram_free_mib)
                self.assertIsNone(snap.gpu_temp_c)
                self.assertIsNone(snap.gpu_util_percent)
                self.assertEqual(snap.status, "degraded")

    def test_model_launch_decision_fits_small_blocks_large(self):
        snap = _make_snapshot(ram_available_mib=3500, vram_free_mib=3964)
        ok_small, reason_small = model_launch_decision(snap, required_model_mib=500, os_reserve_mib=2048)
        self.assertTrue(ok_small)
        self.assertIn("ok_ram_and_vram", reason_small)

        ok_large, reason_large = model_launch_decision(snap, required_model_mib=2800, os_reserve_mib=2048)
        self.assertFalse(ok_large)
        self.assertIn("insufficient_ram", reason_large)

    def test_model_launch_decision_vram_and_unmeasured_vram(self):
        low_vram = _make_snapshot(ram_available_mib=8000, vram_total_mib=4096, vram_free_mib=1024)
        ok, reason = model_launch_decision(low_vram, required_model_mib=2048, os_reserve_mib=2048)
        self.assertFalse(ok)
        self.assertIn("insufficient_vram", reason)

        no_gpu = _make_snapshot(ram_available_mib=8000, vram_total_mib=None, vram_free_mib=None)
        ok, reason = model_launch_decision(no_gpu, required_model_mib=2048, os_reserve_mib=2048)
        self.assertTrue(ok)
        self.assertIn("vram_unmeasured", reason)

    def test_model_launch_decision_exact_boundary(self):
        snap = _make_snapshot(ram_available_mib=2548, vram_free_mib=500)
        ok, _ = model_launch_decision(snap, required_model_mib=500, os_reserve_mib=2048)
        self.assertTrue(ok)
        ok_short, reason_short = model_launch_decision(
            replace(snap, ram_available_bytes=2548 * 1024 * 1024 - 1),
            required_model_mib=500,
            os_reserve_mib=2048,
        )
        self.assertFalse(ok_short)
        self.assertIn("insufficient_ram", reason_short)

    def test_model_launch_decision_rejects_invalid_inputs(self):
        snap = _make_snapshot()
        for bad_model in (0, -500, True, False, 500.0, "500", None):
            with self.subTest(required_model_mib=bad_model):
                ok, reason = model_launch_decision(snap, bad_model)  # type: ignore[arg-type]
                self.assertFalse(ok)
                self.assertEqual(reason, "invalid_required_model_mib")
        for bad_reserve in (-1, True, False, 2048.0, "2048", None):
            with self.subTest(os_reserve_mib=bad_reserve):
                ok, reason = model_launch_decision(snap, 500, bad_reserve)  # type: ignore[arg-type]
                self.assertFalse(ok)
                self.assertEqual(reason, "invalid_os_reserve_mib")
        ok, reason = model_launch_decision(None, 500)  # type: ignore[arg-type]
        self.assertFalse(ok)
        self.assertEqual(reason, "invalid_snapshot")

    def test_resolve_app_launch_matches_normalized_allowlisted_apps(self):
        self.assertEqual(
            resolve_app_launch("calculator", DEFAULT_APP_ALLOWLIST),
            DEFAULT_APP_ALLOWLIST["calculator"],
        )
        self.assertEqual(
            resolve_app_launch("  Calculator  ", DEFAULT_APP_ALLOWLIST),
            DEFAULT_APP_ALLOWLIST["calculator"],
        )
        self.assertEqual(
            resolve_app_launch("Ｃａｌｃｕｌａｔｏｒ", DEFAULT_APP_ALLOWLIST),
            DEFAULT_APP_ALLOWLIST["calculator"],
        )
        self.assertEqual(
            resolve_app_launch("NOTEPAD", DEFAULT_APP_ALLOWLIST),
            DEFAULT_APP_ALLOWLIST["notepad"],
        )
        self.assertEqual(
            resolve_app_launch(" clock ", DEFAULT_APP_ALLOWLIST),
            DEFAULT_APP_ALLOWLIST["clock"],
        )

    def test_resolve_app_launch_rejects_unknown_prohibited_traversal_and_schemes(self):
        rejected = (
            "",
            "   ",
            "unknown_app",
            "cmd",
            "cmd.exe",
            "powershell.exe",
            "notepad.exe",
            "upi://pay",
            "UPI://Pay?pa=alice@upi&am=100",
            "ms-settings:windowsdefender",
            "ms-settings:privacy",
            "http://example.com",
            "file:///C:/Windows/System32/cmd.exe",
            "../calculator",
            "..\\notepad",
            "C:\\Windows\\System32\\notepad.exe",
            "calculator\x00",
            "calculator\n",
            "calculator\t",
            "calculator\u200b",
            "calculator%20",
            "calculator;whoami",
            "a" * 65,
            _StrSub("evil"),
            None,
            123,
        )
        for bad in rejected:
            with self.subTest(name=repr(bad)):
                self.assertIsNone(resolve_app_launch(bad, DEFAULT_APP_ALLOWLIST))  # type: ignore[arg-type]

    def test_resolve_app_launch_rejects_unsafe_allowlist_entries_and_non_mappings(self):
        unsafe = {
            "upi://pay": AllowlistedApp("upi", "upi://pay"),
            "cmd.exe": AllowlistedApp("cmd", "cmd.exe"),
            "bad": "not-an-app",
        }
        self.assertIsNone(resolve_app_launch("upi://pay", unsafe))  # type: ignore[arg-type]
        self.assertIsNone(resolve_app_launch("cmd.exe", unsafe))  # type: ignore[arg-type]
        self.assertIsNone(resolve_app_launch("bad", unsafe))  # type: ignore[arg-type]
        self.assertIsNone(resolve_app_launch("calculator", ["calculator"]))  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
