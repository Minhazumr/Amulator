"""MCP `atl` mode backend: real Android apps via Android Translation Layer.

Honesty: ATL (APK Starter) runs each app as a Linux process under Xvfb
(~160-220 MiB RSS, no KVM/binder/Android system image). This backend
wires `scripts/atl_phone.py` into the 11-tool MCP surface:
install/launch/act(coords)/screenshot/logs/reset/assert(logs) are real;
tree/selector-act/snapshot/network/env return structured
CAPABILITY_UNSUPPORTED (no accessibility tree, no VM snapshot, no Play
services). One app at a time (driver limit); trusted APKs only
(unsandboxed). The driver is injectable so tests use a fake; no app
starts in tests.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import pathlib
import time
from typing import Any

from render_bridge import SelectorError
from render_bridge.logs import utc_now_rfc3339

from .atl_tools import AtlToolsMixin
from .errors import new_audit_id

_FEATURES = ["screenshot", "logs", "app_data_reset"]
_UNSUPPORTED = ["ui_tree", "tree_diff", "semantic_act", "network_mock",
                "https_mitm", "time_mock", "locale_mock", "location_mock",
                "vm_snapshot", "fast_reset", "webview_chromium_parity",
                "binder_ipc_multiprocess", "hardware_sensors"]
_KEYS = {"back": "Escape", "home": "Super_L", "enter": "Return",
         "tab": "Tab", "del": "BackSpace", "delete": "Delete",
         "space": "space", "menu": "Menu", "search": "Find",
         "dpad_up": "Up", "dpad_down": "Down", "dpad_left": "Left",
         "dpad_right": "Right", "dpad_center": "Return"}


def _err(code: str, message: str, hint: str, **details: Any) -> SelectorError:
    return SelectorError(code, message, hint, mode="atl", **details)


class _Session:
    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.package_name: str | None = None
        self.pid: int | None = None
        self.rev_id = 1


class AtlBackend(AtlToolsMixin):
    """One ATL app at a time behind MCP atl sessions."""

    def __init__(self, *, driver: Any = None) -> None:
        self._driver = driver
        self._sessions: dict[str, _Session] = {}
        self._counter = 0

    def has_session(self, session_id: Any) -> bool:
        return isinstance(session_id, str) and session_id in self._sessions

    def _drv(self) -> Any:
        if self._driver is None:
            path = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "atl_phone.py"
            spec = importlib.util.spec_from_file_location("amulator_atl_phone", path)
            if spec is None or spec.loader is None:
                raise _err("CAPABILITY_UNSUPPORTED", f"Cannot load {path}.",
                           "Restore scripts/atl_phone.py.",
                           capability_gap="atl_driver_missing")
            self._driver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self._driver)
        return self._driver

    def _session(self, args: dict[str, Any], *, create: bool = False) -> _Session:
        sid = args.get("session_id")
        if sid is not None:
            if not self.has_session(sid):
                raise _err("SESSION_NOT_FOUND", f"Unknown session_id {sid!r}.",
                           "Omit session_id, or call install/launch (mode=atl) first.")
            return self._sessions[sid]  # type: ignore[index]
        if not create:
            raise _err("INVALID_ARGUMENT", "session_id is required.",
                       "Call install or launch (mode=atl) first.")
        self._counter += 1
        session = _Session(f"ses_{self._counter:08x}atl")
        self._sessions[session.session_id] = session
        return session

    @staticmethod
    def _base(session: _Session) -> dict[str, Any]:
        return {"audit_id": new_audit_id(), "session_id": session.session_id,
                "mode": "atl"}

    def capability_report(self, report: dict[str, Any], *,
                          available: bool = True,
                          blocker: str | None = None) -> dict[str, Any]:
        modes = copy.deepcopy(report.get("modes") or {})
        for name in ("render", "emulator", "device"):
            modes.setdefault(name, {"available": False, "features": [],
                                    "blocker": None, "hint": None})
        modes["atl"] = {
            "available": available,
            "features": list(_FEATURES) if available else [],
            "blocker": blocker,
            "hint": None if available else
                    "Install APK Starter/ATL (docs/ATL-MODE.md) or free RAM.",
            "details": {"driver": "scripts/atl_phone.py (ATL under Xvfb)",
                        "accel": "none (no KVM/binder)",
                        "one_app_at_a_time": True,
                        "play_services": False}}
        return {"selected_mode": "atl" if available else "none",
                "reason": "mode=atl: Android app via Translation Layer"
                          if available else f"mode=atl unavailable: {blocker}",
                "probed_at": report.get("probed_at") or utc_now_rfc3339(),
                "modes": modes,
                "unsupported_in_selected_mode": list(_UNSUPPORTED)}

    def call(self, tool: str, args: dict[str, Any],
             report: dict[str, Any]) -> dict[str, Any]:
        handler = getattr(self, f"_tool_{tool}", None)
        if handler is None:
            raise _err("CAPABILITY_UNSUPPORTED",
                       f"Tool {tool!r} is not implemented in atl mode.",
                       "Use install/launch/act/screenshot/logs/reset/assert.",
                       capability_gap="stub_unimplemented")
        return handler(args, report)

    def _unsupported(self, what: str, gap: str, hint: str) -> SelectorError:
        return _err("CAPABILITY_UNSUPPORTED",
                    f"{what} is not available in atl mode.", hint,
                    capability_gap=gap)

    def _tool_tree(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        self._session(args)
        raise self._unsupported(
            "semantic UI tree", "ui_tree",
            "Use screenshot + act coords; ATL exposes no accessibility tree here.")

    def _tool_network(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        self._session(args)
        raise self._unsupported("network interception", "network_mock",
                                "Use logs/assert; no proxy/CA in atl mode.")

    def _tool_env(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        self._session(args)
        raise self._unsupported("env overrides", "locale_mock",
                                "ATL inherits host time/locale.")

    def _tool_snapshot(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        self._session(args)
        raise self._unsupported("VM snapshot", "vm_snapshot",
                                "No VM in atl mode; app data persists on disk.")

    # -- install / launch ---------------------------------------------
    def _tool_install(self, args: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        apk = args.get("apk_path")
        if not isinstance(apk, str) or not apk:
            raise _err("INVALID_ARGUMENT", "install requires `apk_path`.",
                       "Pass a local .apk path (mode=atl).")
        if apk.lower().endswith(".aab"):
            raise self._unsupported("AAB install", "aab_bundle_install",
                                    "Build/sign a universal .apk instead.")
        path = pathlib.Path(apk)
        if not apk.lower().endswith(".apk") or not path.is_file() \
                or path.read_bytes()[:2] != b"PK":
            raise _err("APK_INVALID", f"Cannot read APK {apk!r}.",
                       "Pass an existing signed .apk file.")
        if args.get("session_id") is not None:
            self._session(args)
        result = self._drv().install(str(path))
        if not result.get("ok"):
            raise _err("INSTALL_FAILED",
                       f"apk-starter --install failed: {str(result)[-300:]}",
                       "Check the APK is valid/trusted; ATL is unsandboxed.",
                       install_failure_code=result.get("code"))
        session = self._session(args, create=True)
        session.package_name = result.get("package_name")
        return {**self._base(session), "idempotency_replayed": False,
                "package_name": session.package_name,
                "version_code": int(result.get("version_code") or 0),
                "version_name": str(result.get("version_name") or "unknown"),
                "apk_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "abi_selected": "x86_64",
                "granted_permissions": [],
                "capability_report": self.capability_report(report)}

    def _tool_launch(self, args: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        started = time.monotonic()
        package = args.get("package_name")
        if not isinstance(package, str) or not package:
            raise _err("INVALID_ARGUMENT", "launch requires `package_name`.",
                       "Pass an installed package (install mode=atl first).")
        if args.get("activity") or args.get("intent_action") \
                or args.get("intent_data") or args.get("intent_extras"):
            raise self._unsupported(
                "activity/intent launch", "semantic_act",
                "ATL launches the app's main entry only; omit activity/intent_*.")
        if args.get("session_id") is not None:
            self._session(args)
        drv = self._drv()
        status = drv.status()
        if status.get("app_alive") and status.get("pkg") != package:
            if not args.get("stop_existing", True):
                raise _err("SESSION_BUSY",
                           f"ATL is running {status.get('pkg')!r} (one app at a time).",
                           "Stop it (reset target=session) or pass stop_existing=true.")
            drv.stop()
        if args.get("clear_app_data"):
            drv.clear_data(package)
        result = drv.start(package)
        if not result.get("ok"):
            code = result.get("code") or "LAUNCH_FAILED"
            if code == "RAM_GATE_BLOCKED":
                raise _err(code,
                           f"MemAvailable {result.get('mem_available_mib')} MiB "
                           f"< ATL RAM gate {result.get('gate_mib')} MiB.",
                           "Retry when RAM frees; one ATL app is ~160-220 MiB.",
                           mem_available_mib=result.get("mem_available_mib"),
                           gate_mib=result.get("gate_mib"))
            if code == "ALREADY_RUNNING" and result.get("pkg") == package:
                result = {"ok": True, "pid": status.get("app_pid")}
            else:
                raise _err("LAUNCH_FAILED",
                           f"ATL launch failed: {str(result)[-300:]}",
                           "Check the package is installed (mode=atl install).",
                           launch_failure_code=code)
        session = self._session(args, create=True)
        session.package_name = package
        session.pid = result.get("pid")
        session.rev_id += 1
        return {**self._base(session), "idempotency_replayed": False,
                "package_name": package, "activity": "unknown",
                "pid": session.pid,
                "launch_duration_ms": int((time.monotonic() - started) * 1000),
                "capability_report": self.capability_report(report),
                "initial_tree": None}

