"""Non-destructive host and target capability probe producing CapabilityReport JSON.

Honesty rules:
- Never silently fall back to slow QEMU TCG emulation.
- `render` mode is not real Android.
- `device` mode has no VM snapshots.
- `atl` mode is a translated app process, not a phone OS (no UI tree).
"""

from __future__ import annotations

import datetime as _dt
import os
import platform
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Callable


RENDER_FEATURES = ["ui_tree", "tree_diff", "semantic_act", "screenshot", "logs", "network_mock",
    "time_mock", "locale_mock", "location_mock", "fast_reset", "app_data_reset"]

RENDER_UNSUPPORTED = ["vm_snapshot", "native_ndk_binaries", "webview_chromium_parity",
    "binder_ipc_multiprocess", "hardware_sensors"]

EMULATOR_FEATURES = ["ui_tree", "tree_diff", "semantic_act", "screenshot", "logs", "network_mock",
    "https_mitm", "time_mock", "locale_mock", "location_mock", "vm_snapshot", "fast_reset",
    "app_data_reset", "native_ndk_binaries", "webview_chromium_parity", "binder_ipc_multiprocess"]

EMULATOR_UNSUPPORTED = ["hardware_sensors"]

DEVICE_FEATURES = ["ui_tree", "tree_diff", "semantic_act", "screenshot", "logs", "network_mock",
    "app_data_reset", "native_ndk_binaries", "webview_chromium_parity", "binder_ipc_multiprocess",
    "hardware_sensors"]

ATL_FEATURES = ["screenshot", "logs", "app_data_reset"]

ATL_UNSUPPORTED = ["ui_tree", "tree_diff", "semantic_act", "network_mock", "https_mitm",
    "time_mock", "locale_mock", "location_mock", "vm_snapshot", "fast_reset",
    "webview_chromium_parity", "binder_ipc_multiprocess", "hardware_sensors"]

DEVICE_UNSUPPORTED = ["https_mitm", "time_mock", "locale_mock", "location_mock", "vm_snapshot",
    "fast_reset"]


def _utc_now_rfc3339() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detect_ram_mb() -> int | None:
    """Read total physical RAM in MiB using stdlib OS interfaces."""
    system = platform.system()
    if system == "Linux" and os.path.exists("/proc/meminfo"):
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        kb = int(line.split()[1])
                        return kb // 1024
        except (OSError, ValueError, IndexError):
            return None
    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            if isinstance(pages, int) and isinstance(page_size, int) and pages > 0:
                return (pages * page_size) // (1024 * 1024)
        except (ValueError, OSError):
            return None
    return None


def _parse_java_version(stderr_or_stdout: str) -> str | None:
    match = re.search(r'version\s+"([^"]+)"', stderr_or_stdout)
    if match:
        return match.group(1)
    match = re.search(r"\bopenjdk\s+([0-9][0-9._+-]*)", stderr_or_stdout, re.IGNORECASE)
    if match:
        return match.group(1)
    return None


def _parse_adb_devices(output: str) -> list[dict[str, str]]:
    devices: list[dict[str, str]] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        devices.append({"serial": serial, "state": state, "raw": line})
    return devices


@dataclass
class ProbeHooks:
    """Injectable OS/command hooks so unit tests can exercise all host states."""

    system: Callable[[], str] = platform.system
    machine: Callable[[], str] = platform.machine
    release: Callable[[], str] = platform.release
    ram_mb: Callable[[], int | None] = _detect_ram_mb
    which: Callable[[str], str | None] = shutil.which
    path_exists: Callable[[str], bool] = os.path.exists
    is_rw: Callable[[str], bool] = lambda p: os.access(p, os.R_OK | os.W_OK)
    run_cmd: Callable[[list[str]], tuple[int, str, str]] | None = None
    now_iso: Callable[[], str] = _utc_now_rfc3339


def _default_run_cmd(cmd: list[str]) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)


class CapabilityProbe:
    """Probes host OS, RAM, KVM/virt, ADB, and Java to build CapabilityReport."""

    def __init__(self, hooks: ProbeHooks | None = None) -> None:
        self.hooks = hooks or ProbeHooks()
        self._run = self.hooks.run_cmd or _default_run_cmd

    def probe_kvm(self, os_name: str) -> dict[str, Any]:
        if os_name == "Linux":
            exists = self.hooks.path_exists("/dev/kvm")
            rw = exists and self.hooks.is_rw("/dev/kvm")
            hypervisor = (
                self.hooks.which("crosvm")
                or self.hooks.which("qemu-system-x86_64")
                or self.hooks.which("qemu-system-aarch64")
            )
            return {
                "os": "Linux",
                "kvm_exists": exists,
                "kvm_rw": rw,
                "hypervisor_bin": hypervisor,
                "virt_ready": bool(rw and hypervisor),
                "slow_tcg_allowed": False,
            }
        if os_name == "Darwin":
            rc, out, _ = self._run(["sysctl", "-n", "kern.hv_support"])
            hv = rc == 0 and out.strip() == "1"
            hypervisor = self.hooks.which("qemu-system-aarch64") or self.hooks.which("qemu-system-x86_64")
            return {
                "os": "Darwin",
                "hvf_supported": hv,
                "hypervisor_bin": hypervisor,
                "virt_ready": bool(hv and hypervisor),
                "slow_tcg_allowed": False,
            }
        return {
            "os": os_name,
            "virt_ready": False,
            "slow_tcg_allowed": False,
            "note": f"Hardware virt probe not implemented for {os_name}",
        }

    def probe_java(self) -> dict[str, Any]:
        java_bin = self.hooks.which("java")
        if not java_bin:
            return {"available": False, "path": None, "version": None}
        rc, out, err = self._run([java_bin, "-version"])
        version = _parse_java_version(f"{err}\n{out}")
        return {
            "available": rc == 0 and version is not None,
            "path": java_bin,
            "version": version,
        }

    def probe_adb(self) -> dict[str, Any]:
        adb_bin = self.hooks.which("adb")
        if not adb_bin:
            return {"adb_bin": None, "devices": [], "authorized": [], "unauthorized": [], "offline": []}
        rc, out, err = self._run([adb_bin, "devices", "-l"])
        if rc != 0:
            return {
                "adb_bin": adb_bin,
                "devices": [],
                "authorized": [],
                "unauthorized": [],
                "offline": [],
                "error": err.strip() or f"adb exited {rc}",
            }
        devices = _parse_adb_devices(out)
        return {
            "adb_bin": adb_bin,
            "devices": devices,
            "authorized": [d["serial"] for d in devices if d["state"] == "device"],
            "unauthorized": [d["serial"] for d in devices if d["state"] == "unauthorized"],
            "offline": [d["serial"] for d in devices if d["state"] == "offline"],
        }

    def build_report(self, preferred_mode: str = "auto") -> dict[str, Any]:
        os_name = self.hooks.system()
        arch = self.hooks.machine()
        os_release = self.hooks.release()
        ram_mb = self.hooks.ram_mb()

        kvm_info = self.probe_kvm(os_name)
        java_info = self.probe_java()
        adb_info = self.probe_adb()

        host_info = {
            "os": os_name,
            "os_release": os_release,
            "arch": arch,
            "ram_mb": ram_mb,
        }

        # Render mode: requires Java runtime for real Robolectric; report honestly.
        if java_info["available"]:
            render_cap = {
                "available": True,
                "features": list(RENDER_FEATURES),
                "blocker": None,
                "hint": None,
                "details": {
                    "host": host_info,
                    "jvm": java_info["version"],
                    "robolectric_pack": "not_probed",
                    "not_real_android": True,
                },
            }
        else:
            render_cap = {
                "available": False,
                "features": [],
                "blocker": "CAPABILITY_UNSUPPORTED",
                "hint": "Install JRE/JDK 17+ for Robolectric render mode (Python Phase 0 stub only without JRE)",
                "details": {
                    "host": host_info,
                    "jvm": None,
                    "not_real_android": True,
                },
            }

        # Emulator mode: requires hardware virtualization + hypervisor binary (no silent TCG).
        if kvm_info.get("virt_ready"):
            emu_cap = {
                "available": True,
                "features": list(EMULATOR_FEATURES),
                "blocker": None,
                "hint": None,
                "details": {**kvm_info, "aosp_image": "not_probed"},
            }
        else:
            if os_name == "Linux" and not kvm_info.get("kvm_exists"):
                hint = "Enable KVM (/dev/kvm missing) or attach an authorized ADB device"
            elif os_name == "Linux" and not kvm_info.get("kvm_rw"):
                hint = "Grant read/write permissions on /dev/kvm (e.g. kvm group)"
            elif not kvm_info.get("hypervisor_bin"):
                hint = "Install crosvm or qemu-system-* for hardware-accelerated emulation"
            else:
                hint = "Hardware virtualization unavailable; attach an ADB device or use render mode"
            emu_cap = {
                "available": False,
                "features": [],
                "blocker": "NO_HARDWARE_VIRT",
                "hint": hint,
                "details": kvm_info,
            }

        # Device mode: requires adb + at least one authorized 'device' target.
        if adb_info["authorized"]:
            dev_cap = {
                "available": True,
                "features": list(DEVICE_FEATURES),
                "blocker": None,
                "hint": None,
                "details": {
                    "adb_bin": adb_info["adb_bin"],
                    "authorized_serials": adb_info["authorized"],
                    "vm_snapshots_supported": False,
                },
            }
        elif adb_info["unauthorized"]:
            dev_cap = {
                "available": False,
                "features": [],
                "blocker": "DEVICE_UNAUTHORIZED",
                "hint": "Accept the USB debugging RSA prompt on the connected Android device",
                "details": {"adb_bin": adb_info["adb_bin"], "unauthorized": adb_info["unauthorized"]},
            }
        elif adb_info["offline"]:
            dev_cap = {
                "available": False,
                "features": [],
                "blocker": "DEVICE_OFFLINE",
                "hint": "Reconnect the Android device or restart adb server",
                "details": {"adb_bin": adb_info["adb_bin"], "offline": adb_info["offline"]},
            }
        else:
            dev_cap = {
                "available": False,
                "features": [],
                "blocker": "NO_ADB_DEVICE",
                "hint": (
                    "Install adb and connect an Android device with USB debugging enabled"
                    if not adb_info["adb_bin"]
                    else "Connect an Android device with USB debugging enabled and accept the RSA prompt"
                ),
                "details": {"adb_bin": adb_info["adb_bin"]},
            }

        # ATL mode: APK Starter extracted under ~/atl-proto (docs/ATL-MODE.md).
        atl_bin = os.path.expanduser(
            "~/atl-proto/squashfs-root/usr/lib/apk-starter/bin/apk-starter")
        atl_found = self.hooks.path_exists(atl_bin)
        atl_cap = {
            "available": bool(atl_found),
            "features": list(ATL_FEATURES) if atl_found else [],
            "blocker": None if atl_found else "CAPABILITY_UNSUPPORTED",
            "hint": None if atl_found else
                    "Install APK Starter/ATL (docs/ATL-MODE.md); explicit mode=atl only",
            "details": {"apk_starter": atl_bin if atl_found else None,
                        "one_app_at_a_time": True, "play_services": False,
                        "not_a_phone_os": True},
        }

        modes = {"render": render_cap, "emulator": emu_cap,
                 "device": dev_cap, "atl": atl_cap}
        selected, reason, unsupported = _select_mode(modes, preferred_mode)

        return {
            "selected_mode": selected,
            "reason": reason,
            "probed_at": self.hooks.now_iso(),
            "modes": modes,
            "unsupported_in_selected_mode": unsupported,
        }


def _select_mode(
    modes: dict[str, dict[str, Any]], preferred: str
) -> tuple[str, str, list[str]]:
    unsupported_map = {
        "render": list(RENDER_UNSUPPORTED),
        "emulator": list(EMULATOR_UNSUPPORTED),
        "device": list(DEVICE_UNSUPPORTED),
        "atl": list(ATL_UNSUPPORTED),
    }
    if preferred in ("render", "emulator", "device", "atl"):
        if modes[preferred]["available"]:
            return preferred, f"Explicitly requested '{preferred}' mode is available", unsupported_map[preferred]
        return (
            "none",
            f"Requested '{preferred}' mode unavailable: {modes[preferred]['blocker']}",
            [],
        )

    if modes["emulator"]["available"]:
        return "emulator", "Hardware virtualization and hypervisor binary available", unsupported_map["emulator"]
    if modes["device"]["available"]:
        return "device", "Authorized ADB device attached; hardware virtualization unavailable", unsupported_map["device"]
    if modes["render"]["available"]:
        return "render", "JRE available for render mode; hardware virtualization and ADB device unavailable", unsupported_map["render"]
    return "none", "No mode viable: no hardware virt, no authorized ADB device, and no JRE found", []


def probe_capabilities(preferred_mode: str = "auto", hooks: ProbeHooks | None = None) -> dict[str, Any]:
    """Run a non-destructive host/target probe and return a CapabilityReport dict."""
    return CapabilityProbe(hooks=hooks).build_report(preferred_mode=preferred_mode)
