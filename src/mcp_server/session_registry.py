"""Route MCP tools between render-fixture stub and real backends.

Fixture mode is unchanged: `auto`/`render` install/launch and every
fixture session go to `StubSessionRegistry` exactly as before.
`mode=emulator` goes to `EmulatorBackend` (phone AVD over adb,
RAM-gated, never auto-boots); `mode=atl` goes to `AtlBackend`
(Android Translation Layer app under Xvfb, RAM-gated, one app).
"""

from __future__ import annotations

from typing import Any

from render_bridge import SelectorError

from .atl_backend import AtlBackend
from .emulator_backend import EmulatorBackend
from .errors import make_error_envelope
from .session_tools import StubSessionRegistry

_REPORT_CODES = {"CAPABILITY_UNSUPPORTED", "RAM_GATE_BLOCKED",
                 "DEVICE_OFFLINE", "NO_ADB_DEVICE"}


class SessionRegistry:
    def __init__(self, emulator_backend: EmulatorBackend | None = None,
                 atl_backend: AtlBackend | None = None) -> None:
        self.stub = StubSessionRegistry()
        self.emulator = emulator_backend or EmulatorBackend()
        self.atl = atl_backend or AtlBackend()
        self._backends = {"emulator": self.emulator, "atl": self.atl}

    def _backend_for(self, tool: str, args: dict[str, Any]) -> tuple[str, Any] | None:
        sid = args.get("session_id")
        for name, backend in self._backends.items():
            if backend.has_session(sid):
                mode = args.get("mode", "auto")
                if tool in ("install", "launch") and mode not in ("auto", name):
                    raise SelectorError(
                        "INVALID_ARGUMENT",
                        f"Session {sid!r} is {name} mode, not {mode!r}.",
                        f"Use mode={name} or omit mode for this session.",
                        mode=name)
                return name, backend
        if tool in ("install", "launch") and args.get("mode") in self._backends:
            name = args["mode"]
            if sid is not None and sid in self.stub._sessions:
                raise SelectorError(
                    "INVALID_ARGUMENT",
                    f"Session {sid!r} is a render-fixture session.",
                    f"Omit session_id to start a {name} session.",
                    mode=name)
            return name, self._backends[name]
        return None

    def call(self, tool: str, args: dict[str, Any],
             report: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        routed: tuple[str, Any] | None = None
        try:
            routed = self._backend_for(tool, args)
            if routed is not None:
                _name, backend = routed
                output = backend.call(tool, args, report)
                return False, {"ok": True, "tool": tool, "output": output}
        except SelectorError as exc:
            raw_sid = args.get("session_id")
            backend = routed[1] if routed else self._backends.get(
                exc.mode or "", self.emulator)
            return True, make_error_envelope(
                code=exc.code, category=exc.category,
                retryable=exc.retryable, mode=exc.mode,
                capability_gap=exc.capability_gap, message=exc.message,
                hint=exc.hint, audit_id=exc.audit_id,
                session_id=raw_sid if isinstance(raw_sid, str) else None,
                capability_report=(backend.capability_report(
                    report, available=False, blocker=exc.code)
                    if exc.code in _REPORT_CODES else None),
                details=dict(exc.details) if exc.details else None)
        except Exception as exc:  # backend bug must not crash the MCP loop
            name = routed[0] if routed else "emulator"
            return True, make_error_envelope(
                code="INTERNAL_ERROR", category="internal", retryable=True,
                mode=name, capability_gap=None,
                message=f"{name} backend error: {exc!r}",
                hint="Retry; if it persists, check the mode driver.")
        return self.stub.call(tool, args, report)
