"""MCP `emulator` mode backend: phone mode over adb (scripts/phone_mode.py).

Honesty: talks to the real official-emulator AVD (`amulator-phone`,
software CPU) only when it is already online over adb. It never boots
the emulator from an MCP call: offline + MemAvailable below the phone
RAM gate returns structured `RAM_GATE_BLOCKED`; offline with RAM to
spare returns `DEVICE_OFFLINE` (boot via `scripts/phone_mode.py
boot|wait-boot`). Fixture/render mode is untouched. The runner is
injectable so tests drive a fake adb; no emulator boots in tests.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import pathlib
import re
import shlex
import subprocess
import time
from typing import Any, Callable

from render_bridge import SelectorError
from render_bridge.logs import utc_now_rfc3339

from .emulator_parse import (
    parse_aapt_badging, parse_devices, parse_dumpsys_package,
    parse_top_activity,
)
from .emulator_act import EmulatorActMixin
from .emulator_observe import EmulatorObserveMixin
from .errors import new_audit_id

Runner = Callable[[list[str], float], tuple[int, bytes, bytes]]
_FEATURES = ["ui_tree", "tree_diff", "semantic_act", "screenshot", "logs",
             "vm_snapshot", "fast_reset", "app_data_reset",
             "native_ndk_binaries", "binder_ipc_multiprocess"]


def _err(code: str, message: str, hint: str, **details: Any) -> SelectorError:
    return SelectorError(code, message, hint, mode="emulator", **details)


class _Session:
    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.package_name: str | None = None
        self.activity: str | None = None
        self.pid: int | None = None
        self.rev_id = 1
        self.root: dict[str, Any] | None = None
        self.root_package: str | None = None


class EmulatorBackend(EmulatorActMixin, EmulatorObserveMixin):
    """One phone AVD behind MCP emulator sessions (apps coexist)."""

    def __init__(self, *, runner: Runner | None = None,
                 adb_path: str | None = None, aapt_path: str | bool | None = None,
                 mem_available_fn: Callable[[], int] | None = None,
                 ram_gate_mib: int | None = None,
                 serial: str = "emulator-5554",
                 sleep_fn: Callable[[float], None] = time.sleep) -> None:
        self._runner, self._adb_path, self._aapt_path = runner, adb_path, aapt_path
        self._mem_fn, self._gate, self.serial = mem_available_fn, ram_gate_mib, serial
        self._sleep = sleep_fn
        self._phone: Any = None
        self._sessions: dict[str, _Session] = {}
        self._counter = 0

    # -- plumbing -----------------------------------------------------
    def has_session(self, session_id: Any) -> bool:
        return isinstance(session_id, str) and session_id in self._sessions

    def _phone_mode(self) -> Any:
        if self._phone is None:
            path = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "phone_mode.py"
            spec = importlib.util.spec_from_file_location("amulator_phone_mode", path)
            if spec is None or spec.loader is None:
                raise _err("CAPABILITY_UNSUPPORTED", f"Cannot load {path}.",
                           "Restore scripts/phone_mode.py.",
                           capability_gap="phone_mode_missing")
            self._phone = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self._phone)
        return self._phone

    def _adb(self) -> str:
        return self._adb_path or str(self._phone_mode().ADB)

    def _run(self, argv: list[str], timeout: float = 60) -> tuple[int, bytes, bytes]:
        if self._runner is not None:
            return self._runner(argv, timeout)
        try:
            r = subprocess.run(argv, env=self._phone_mode().ENV,
                               capture_output=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise _err("NO_ADB_DEVICE", f"adb binary not found: {argv[0]}",
                       "Install platform-tools (docs/PHONE-MODE.md).",
                       capability_gap="adb_missing") from exc
        except subprocess.TimeoutExpired as exc:
            raise _err("TIMEOUT", f"adb timed out after {timeout}s: {argv[1:4]}",
                       "Retry; software-CPU emulator is slow.") from exc
        return r.returncode, r.stdout, r.stderr

    def _adb_run(self, *args: str, timeout: float = 60) -> tuple[int, str]:
        rc, out, err = self._run([self._adb(), "-s", self.serial, *args], timeout)
        return rc, (out + err).decode("utf-8", "replace")

    def _require_online(self) -> None:
        rc, out, err = self._run([self._adb(), "devices"], 30)
        state = parse_devices((out + err).decode("utf-8", "replace")).get(self.serial)
        if state == "device":
            rc, prop = self._adb_run("shell", "getprop", "sys.boot_completed",
                                     timeout=30)
            if prop.strip() == "1":
                return
            raise _err("DEVICE_OFFLINE",
                       f"Emulator {self.serial} attached but not booted "
                       f"(sys.boot_completed={prop.strip()!r}).",
                       "Wait for boot, then retry.", serial=self.serial,
                       device_state=state)
        mem = self._mem_fn() if self._mem_fn else self._phone_mode().mem_available_mib()
        gate = self._gate if self._gate is not None else self._phone_mode().RAM_GATE_MIB
        if mem < gate:
            raise _err("RAM_GATE_BLOCKED",
                       f"Phone emulator offline and MemAvailable {mem} MiB "
                       f"< RAM gate {gate} MiB; not booting.",
                       "Retry in a RAM window or run scripts/phone_mode.py "
                       "wait-boot.",
                       mem_available_mib=mem, gate_mib=gate,
                       serial=self.serial, device_state=state)
        raise _err("DEVICE_OFFLINE",
                   f"Phone emulator {self.serial} is offline "
                   f"(state={state!r}); MCP does not boot it.",
                   "Boot via scripts/phone_mode.py boot, then retry.",
                   serial=self.serial, device_state=state,
                   mem_available_mib=mem, gate_mib=gate)

    def _session(self, args: dict[str, Any], *, create: bool = False) -> _Session:
        sid = args.get("session_id")
        if sid is not None:
            if not self.has_session(sid):
                raise _err("SESSION_NOT_FOUND", f"Unknown session_id {sid!r}.",
                           "Omit session_id, or call install/launch first.")
            return self._sessions[sid]  # type: ignore[index]
        if not create:
            raise _err("INVALID_ARGUMENT", "session_id is required.",
                       "Call install or launch (mode=emulator) first.")
        self._counter += 1
        session = _Session(f"ses_{self._counter:08x}emu")
        self._sessions[session.session_id] = session
        return session

    @staticmethod
    def _base(session: _Session) -> dict[str, Any]:
        return {"audit_id": new_audit_id(), "session_id": session.session_id,
                "mode": "emulator"}

    def capability_report(self, report: dict[str, Any], *,
                          available: bool = True,
                          blocker: str | None = None) -> dict[str, Any]:
        modes = copy.deepcopy(report.get("modes") or {})
        for name in ("render", "device", "atl"):
            modes.setdefault(name, {"available": False, "features": [],
                                    "blocker": None, "hint": None})
        modes["emulator"] = {
            "available": available,
            "features": list(_FEATURES) if available else [],
            "blocker": blocker,
            "hint": None if available else
                    "Boot phone mode (scripts/phone_mode.py) when RAM allows.",
            "details": {"serial": self.serial,
                        "driver": "scripts/phone_mode.py (adb)",
                        "accel": "none (software CPU)"}}
        return {"selected_mode": "emulator" if available else "none",
                "reason": "mode=emulator: phone AVD online over adb"
                          if available else
                          f"mode=emulator unavailable: {blocker}",
                "probed_at": report.get("probed_at") or utc_now_rfc3339(),
                "modes": modes,
                "unsupported_in_selected_mode": ["network_mock", "https_mitm",
                    "time_mock", "locale_mock", "location_mock",
                    "webview_chromium_parity", "hardware_sensors"]}

    # -- dispatch -----------------------------------------------------
    def call(self, tool: str, args: dict[str, Any],
             report: dict[str, Any]) -> dict[str, Any]:
        handler = getattr(self, f"_tool_{tool}", None)
        if handler is None:
            raise _err("CAPABILITY_UNSUPPORTED",
                       f"Tool {tool!r} is not implemented in emulator mode.",
                       "Use install/launch/tree/act/screenshot/logs/"
                       "snapshot/reset/assert.", capability_gap="stub_unimplemented")
        return handler(args, report)

    def _tool_network(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        raise _err("CAPABILITY_UNSUPPORTED",
                   "network interception is not wired in phone mode (no proxy/CA).",
                   "Use logs/assert; network_mock is a later slice.",
                   capability_gap="network_mock")

    def _tool_env(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        raise _err("CAPABILITY_UNSUPPORTED",
                   "env overrides are not wired in phone mode yet.",
                   "Set time/locale/location on the AVD manually for now.",
                   capability_gap="locale_mock")

    # -- install / launch ---------------------------------------------
    def _aapt(self) -> str | None:
        if isinstance(self._aapt_path, str):
            return self._aapt_path
        if self._aapt_path is False or self._runner is not None:
            return None
        sdk = self._phone_mode().SDK
        found = sorted(sdk.glob("build-tools/*/aapt2")) or sorted(
            sdk.glob("build-tools/*/aapt"))
        return str(found[-1]) if found else None

    def _packages(self) -> set[str]:
        _rc, out = self._adb_run("shell", "pm", "list", "packages")
        return {line[8:].strip() for line in out.splitlines()
                if line.startswith("package:")}

    def _tool_install(self, args: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        apk = args.get("apk_path")
        if not isinstance(apk, str) or not apk:
            raise _err("INVALID_ARGUMENT", "install requires `apk_path`.",
                       "Pass a local .apk path (mode=emulator).")
        if apk.lower().endswith(".aab"):
            raise _err("CAPABILITY_UNSUPPORTED",
                       "AAB needs bundletool split APKs; not wired.",
                       "Build/sign a universal .apk instead.",
                       capability_gap="aab_bundle_install")
        path = pathlib.Path(apk)
        if not apk.lower().endswith(".apk") or not path.is_file() \
                or path.read_bytes()[:2] != b"PK":
            raise _err("APK_INVALID", f"Cannot read APK {apk!r}.",
                       "Pass an existing signed .apk file.")
        if args.get("session_id") is not None:
            self._session(args)  # fail before any adb side effect
        meta: dict[str, Any] = {"package_name": None, "version_code": 0,
                                "version_name": "unknown", "permissions": [],
                                "native_code": []}
        if aapt := self._aapt():
            rc, out, err = self._run([aapt, "dump", "badging", str(path)], 60)
            if rc == 0:
                meta = parse_aapt_badging(out.decode("utf-8", "replace"))
        self._require_online()
        before = set() if meta["package_name"] else self._packages()
        cmd = ["install"]
        if args.get("replace_existing", True):
            cmd.append("-r")
        if args.get("grant_permissions", True):
            cmd.append("-g")
        if args.get("allow_downgrade"):
            cmd.append("-d")
        rc, out = self._adb_run(*cmd, str(path), timeout=300)
        if rc != 0 or "Success" not in out:
            m = re.search(r"Failure \[([^\]]+)\]", out)
            raise _err("INSTALL_FAILED", f"adb install failed: {out.strip()[-300:]}",
                       "Check ABI (x86_64), signature, and free space.",
                       install_failure_code=m[1] if m else None)
        package = meta["package_name"]
        if not package:
            new = sorted(self._packages() - before)
            package = new[0] if len(new) == 1 else None
        if not package:
            raise _err("INTERNAL_ERROR",
                       "APK installed but package name could not be determined.",
                       "Install aapt (build-tools) or launch by package name.",
                       installed=True)
        if not meta["version_code"]:
            _rc, dump = self._adb_run("shell", "dumpsys", "package", package)
            meta.update(parse_dumpsys_package(dump))
            meta["permissions"] = meta.pop("granted_permissions", [])
        abi = meta["native_code"][0] if meta["native_code"] else None
        if not abi:
            _rc, abi_out = self._adb_run("shell", "getprop", "ro.product.cpu.abi")
            abi = abi_out.strip() or "x86_64"
        session = self._session(args, create=True)
        session.package_name = package
        return {**self._base(session), "idempotency_replayed": False,
                "package_name": package, "version_code": meta["version_code"],
                "version_name": meta["version_name"],
                "apk_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "abi_selected": abi,
                "granted_permissions": list(meta["permissions"])
                if args.get("grant_permissions", True) else [],
                "capability_report": self.capability_report(report)}

    def _tool_launch(self, args: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        package = args.get("package_name")
        if not isinstance(package, str) or not package:
            raise _err("INVALID_ARGUMENT", "launch requires `package_name`.",
                       "Pass the installed package.")
        if args.get("session_id") is not None:
            self._session(args)  # fail before any adb side effect
        self._require_online()
        if args.get("clear_app_data"):
            self._adb_run("shell", "pm", "clear", package)
        if args.get("stop_existing", True):
            self._adb_run("shell", "am", "force-stop", package)
        activity = args.get("activity")
        if isinstance(activity, str) and activity:
            comp = activity if "/" in activity else f"{package}/{activity}"
            cmd = ["shell", "am", "start", "-n", comp]
        elif args.get("intent_action") or args.get("intent_data"):
            cmd = ["shell", "am", "start", "-a",
                   str(args.get("intent_action") or "android.intent.action.VIEW")]
            if args.get("intent_data"):
                cmd += ["-d", shlex.quote(str(args["intent_data"]))]
            cmd += ["-p", package]
        else:
            cmd = ["shell", "monkey", "-p", package, "-c",
                   "android.intent.category.LAUNCHER", "1"]
        for key, val in (args.get("intent_extras") or {}).items():
            flag = "--ez" if isinstance(val, bool) else "--ei" \
                if isinstance(val, int) else "--ef" if isinstance(val, float) else "--es"
            cmd += [flag, str(key), shlex.quote(str(val).lower()
                    if isinstance(val, bool) else str(val))]
        rc, out = self._adb_run(*cmd, timeout=120)
        if rc != 0 or re.search(r"Error|does not exist|No activities found", out):
            raise _err("LAUNCH_FAILED", f"Launch failed: {out.strip()[-300:]}",
                       "Check the package/activity is installed.")
        session = self._session(args, create=True)
        session.package_name, session.rev_id = package, session.rev_id + 1
        wait_ms = args.get("wait_for_idle_ms", 5000)
        deadline = time.monotonic() + min(int(wait_ms), 60000) / 1000 \
            if isinstance(wait_ms, int) else time.monotonic()
        while True:
            _rc, pid_out = self._adb_run("shell", "pidof", package, timeout=30)
            session.pid = int(pid_out.split()[0]) if pid_out.split() \
                and pid_out.split()[0].isdigit() else None
            if session.pid or time.monotonic() >= deadline:
                break
            self._sleep(0.25)
        _rc, dump = self._adb_run("shell", "dumpsys", "activity", "activities")
        _pkg, top = parse_top_activity(dump)
        session.activity = top or (activity if isinstance(activity, str) else None)
        initial = None
        if args.get("include_tree", True):
            try:
                root, root_pkg = self._capture(session)
                initial = {"rev_id": session.rev_id,
                           "root_package": root_pkg or package,
                           "root_activity": session.activity, "root": root}
            except SelectorError:
                initial = None
        return {**self._base(session), "idempotency_replayed": False,
                "package_name": package,
                "activity": session.activity or "unknown",
                "pid": session.pid,
                "launch_duration_ms": int((time.monotonic() - started) * 1000),
                "capability_report": self.capability_report(report),
                "initial_tree": initial}

