"""Unit and CLI tests for capability_probe."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from capability_probe.probe import ProbeHooks, probe_capabilities  # noqa: E402


class CapabilityProbeTests(unittest.TestCase):
    def _base_hooks(self, **overrides: object) -> ProbeHooks:
        defaults: dict[str, object] = {
            "system": lambda: "Linux",
            "machine": lambda: "x86_64",
            "release": lambda: "6.8.0",
            "ram_mb": lambda: 8192,
            "which": lambda _cmd: None,
            "path_exists": lambda _p: False,
            "is_rw": lambda _p: False,
            "run_cmd": lambda _cmd: (127, "", "not found"),
            "now_iso": lambda: "2026-12-14T16:50:00Z",
        }
        defaults.update(overrides)
        return ProbeHooks(**defaults)  # type: ignore[arg-type]

    def test_no_virt_no_adb_no_java_reports_none_honestly(self) -> None:
        report = probe_capabilities(hooks=self._base_hooks())
        self.assertEqual(report["selected_mode"], "none")
        self.assertEqual(report["probed_at"], "2026-12-14T16:50:00Z")
        self.assertFalse(report["modes"]["emulator"]["available"])
        self.assertEqual(report["modes"]["emulator"]["blocker"], "NO_HARDWARE_VIRT")
        self.assertFalse(report["modes"]["emulator"]["details"]["slow_tcg_allowed"])
        self.assertFalse(report["modes"]["device"]["available"])
        self.assertEqual(report["modes"]["device"]["blocker"], "NO_ADB_DEVICE")
        self.assertFalse(report["modes"]["render"]["available"])

    def test_kvm_and_crosvm_selects_emulator(self) -> None:
        hooks = self._base_hooks(
            path_exists=lambda p: p == "/dev/kvm",
            is_rw=lambda p: p == "/dev/kvm",
            which=lambda cmd: "/usr/bin/crosvm" if cmd == "crosvm" else None,
        )
        report = probe_capabilities(hooks=hooks)
        self.assertEqual(report["selected_mode"], "emulator")
        self.assertTrue(report["modes"]["emulator"]["available"])
        self.assertIsNone(report["modes"]["emulator"]["blocker"])
        self.assertIn("hardware_sensors", report["unsupported_in_selected_mode"])

    def test_java_without_kvm_selects_render_with_honest_limits(self) -> None:
        hooks = self._base_hooks(
            which=lambda cmd: "/usr/bin/java" if cmd == "java" else None,
            run_cmd=lambda _cmd: (0, "", 'openjdk version "21.0.5" 2024-10-15'),
        )
        report = probe_capabilities(hooks=hooks)
        self.assertEqual(report["selected_mode"], "render")
        self.assertTrue(report["modes"]["render"]["available"])
        self.assertEqual(report["modes"]["render"]["details"]["jvm"], "21.0.5")
        self.assertTrue(report["modes"]["render"]["details"]["not_real_android"])
        self.assertIn("native_ndk_binaries", report["unsupported_in_selected_mode"])

    def test_adb_states_device_unauthorized_and_offline(self) -> None:
        unauth_hooks = self._base_hooks(
            which=lambda cmd: "/usr/bin/adb" if cmd == "adb" else None,
            run_cmd=lambda _cmd: (0, "List of devices attached\nSER123\tunauthorized usb:1-1\n", ""),
        )
        unauth = probe_capabilities(hooks=unauth_hooks)
        self.assertEqual(unauth["modes"]["device"]["blocker"], "DEVICE_UNAUTHORIZED")

        offline_hooks = self._base_hooks(
            which=lambda cmd: "/usr/bin/adb" if cmd == "adb" else None,
            run_cmd=lambda _cmd: (0, "List of devices attached\nSER123\toffline\n", ""),
        )
        offline = probe_capabilities(hooks=offline_hooks)
        self.assertEqual(offline["modes"]["device"]["blocker"], "DEVICE_OFFLINE")

        ready_hooks = self._base_hooks(
            which=lambda cmd: "/usr/bin/adb" if cmd == "adb" else None,
            run_cmd=lambda _cmd: (0, "List of devices attached\nSER123\tdevice usb:1-1 model:Pixel\n", ""),
        )
        ready = probe_capabilities(hooks=ready_hooks)
        self.assertEqual(ready["selected_mode"], "device")
        self.assertTrue(ready["modes"]["device"]["available"])
        self.assertIn("vm_snapshot", ready["unsupported_in_selected_mode"])

    def test_cli_outputs_valid_capability_report_json(self) -> None:
        repo_root = pathlib.Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-m", "capability_probe", "--compact"],
            cwd=str(repo_root),
            env={"PYTHONPATH": str(repo_root / "src"), "PATH": "/usr/bin:/bin"},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        for key in ("selected_mode", "reason", "probed_at", "modes", "unsupported_in_selected_mode"):
            self.assertIn(key, data)
        self.assertEqual(set(data["modes"].keys()), {"render", "emulator", "device", "atl"})


if __name__ == "__main__":
    unittest.main()
