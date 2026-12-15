"""AM-02: wire Python MCP tools/call to the render contract stub session.

Honesty: this dispatches to StubRenderSession (sample tree / transcribed
fixture, `stub: true`, `is_sample_data: true`). No Android, Robolectric,
or JVM executes. A bare APK/AAB is rejected as opaque to render mode,
mirroring the Rust fixture engine; logs/network/env/assert have no stub
implementation and stay structured-unimplemented in server.py.
"""

from __future__ import annotations

import pathlib
from typing import Any

from render_bridge import SelectorError, StubRenderSession, fixture_session
from render_bridge.screenshot import render_stub_png
from render_bridge.selector import resolve

from .errors import make_error_envelope, new_audit_id

IMPLEMENTED_TOOLS = (
    "install", "launch", "tree", "act", "screenshot", "snapshot", "reset",
)
_SAMPLE_PACKAGES = ("sample", "sample-notes")
_FIXTURE_PACKAGES = ("base-dashboard",)


class StubSessionRegistry:
    """session_id -> StubRenderSession, created by install/launch."""

    def __init__(self) -> None:
        self._sessions: dict[str, StubRenderSession] = {}
        self._counter = 0

    def call(self, tool: str, args: dict[str, Any],
             report: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        """Return (is_error, envelope) like the Rust MCP layer."""
        try:
            output = self._dispatch(tool, args, report)
        except SelectorError as exc:
            category = {
                "INVALID_ARGUMENT": "validation",
                "CAPABILITY_UNSUPPORTED": "capability",
                "SESSION_NOT_FOUND": "session",
                "LAUNCH_FAILED": "target",
                "APK_INVALID": "validation",
                "SNAPSHOT_NOT_FOUND": "session",
                "SNAPSHOT_EXISTS": "session",
            }.get(exc.code, exc.category)
            return True, make_error_envelope(
                code=exc.code, category=category,
                retryable=exc.retryable, mode="render", capability_gap=None,
                message=exc.message, hint=exc.hint,
                session_id=args.get("session_id")
                if isinstance(args.get("session_id"), str) else None,
                details=exc.details or None,
            )
        return False, {"ok": True, "tool": tool, "output": output}

    # -- helpers ------------------------------------------------------
    def _new_session(self, session: StubRenderSession,
                     wanted_id: Any) -> str:
        if wanted_id is not None:
            if not isinstance(wanted_id, str) or wanted_id not in self._sessions:
                raise SelectorError(
                    "SESSION_NOT_FOUND", f"Unknown session_id {wanted_id!r}.",
                    "Omit session_id to create one, or call install first.")
            self._sessions[wanted_id] = session
            return wanted_id
        self._counter += 1
        session_id = f"ses_{self._counter:08x}stub"
        self._sessions[session_id] = session
        return session_id

    def _session(self, args: dict[str, Any]) -> tuple[str, StubRenderSession]:
        session_id = args.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            raise SelectorError(
                "INVALID_ARGUMENT", "session_id is required.",
                "Call install or launch first and pass its session_id.")
        session = self._sessions.get(session_id)
        if session is None:
            raise SelectorError(
                "SESSION_NOT_FOUND", f"Unknown session_id {session_id!r}.",
                "Call install or launch to create a session.")
        return session_id, session

    @staticmethod
    def _check_mode(args: dict[str, Any]) -> None:
        mode = args.get("mode", "auto")
        if mode not in ("auto", "render"):
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                f"Mode {mode!r} is not implemented yet; render stub only.",
                "Use mode=render (or auto) against the sample/fixture.")

    @staticmethod
    def _base(session_id: str, session: StubRenderSession) -> dict[str, Any]:
        return {"audit_id": new_audit_id(), "session_id": session_id,
                "mode": "render", "stub": True, "is_sample_data": True,
                "engine": session.engine, "label": session.label}

    # -- dispatch -----------------------------------------------------
    def _dispatch(self, tool: str, args: dict[str, Any],
                  report: dict[str, Any]) -> dict[str, Any]:
        if tool == "install":
            return self._install(args, report)
        if tool == "launch":
            return self._launch(args, report)
        session_id, session = self._session(args)
        if tool == "tree":
            return self._tree(session_id, session, args)
        if tool == "act":
            return self._act(session_id, session, args)
        if tool == "screenshot":
            return self._screenshot(session_id, session, args)
        if tool == "snapshot":
            name = args.get("name")
            if not isinstance(name, str) or not name:
                raise SelectorError("INVALID_ARGUMENT",
                                    "snapshot requires `name`.",
                                    "Pass a snapshot name.")
            out = session.snapshot(name, overwrite=bool(args.get("overwrite")))
            return {**self._base(session_id, session), **out}
        if tool == "reset":
            target = args.get("target")
            if target == "session":  # spec target; stub = clean boot
                target = "clean_boot"
            if not isinstance(target, str) or not target:
                raise SelectorError("INVALID_ARGUMENT",
                                    "reset requires `target`.",
                                    "Use snapshot|clean_boot|app_data|session.")
            out = session.reset(target, args.get("snapshot_name"))
            return {**self._base(session_id, session), **out}
        raise SelectorError("CAPABILITY_UNSUPPORTED",
                            f"Tool {tool!r} not implemented in stub registry.",
                            f"Implemented: {', '.join(IMPLEMENTED_TOOLS)}.")

    def _install(self, args: dict[str, Any],
                 report: dict[str, Any]) -> dict[str, Any]:
        self._check_mode(args)
        apk_path = args.get("apk_path")
        if not isinstance(apk_path, str) or not apk_path:
            raise SelectorError(
                "INVALID_ARGUMENT", "install requires `apk_path`.",
                "Pass 'sample', 'base-dashboard', or a fixture .json path; "
                "a bare APK/AAB cannot render.")
        lower = apk_path.lower()
        if lower.endswith((".apk", ".aab")):
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "Bare APK/AAB cannot run in render mode: Robolectric needs "
                "JVM test-classpath bytecode, not dex/AAB modules.",
                "Supply a fixture/sample, or route the APK to "
                "emulator/device (not implemented yet).")
        if apk_path in _SAMPLE_PACKAGES:
            session = StubRenderSession()
        elif apk_path in _FIXTURE_PACKAGES:
            session = fixture_session(apk_path)
        elif pathlib.Path(apk_path).is_file():
            try:
                session = fixture_session(path=apk_path)
            except (ValueError, KeyError) as exc:
                raise SelectorError(
                    "APK_INVALID", f"Fixture is not usable: {exc}",
                    "Pass a transcribed-tree fixture JSON with a `root`.",
                ) from exc
        else:
            raise SelectorError(
                "APK_INVALID", f"Cannot read {apk_path!r}.",
                "Pass 'sample', 'base-dashboard', or an existing fixture "
                ".json path.")
        session_id = self._new_session(session, args.get("session_id"))
        return {**self._base(session_id, session),
                "package_name": session.label,
                "capability_report": report}

    def _launch(self, args: dict[str, Any],
                report: dict[str, Any]) -> dict[str, Any]:
        self._check_mode(args)
        package = args.get("package_name")
        if not isinstance(package, str) or not package:
            raise SelectorError("INVALID_ARGUMENT",
                                "launch requires `package_name`.",
                                "Pass the installed package.")
        if args.get("session_id") is not None:
            session_id, session = self._session(args)
        elif package in _SAMPLE_PACKAGES:
            session = StubRenderSession()
            session_id = self._new_session(session, None)
        elif package in _FIXTURE_PACKAGES:
            session = fixture_session(package)
            session_id = self._new_session(session, None)
        else:
            raise SelectorError(
                "LAUNCH_FAILED",
                f"Package {package!r} is not installed in any session.",
                "Call install with a fixture/sample first.")
        out = {**self._base(session_id, session), "package_name": package,
               "activity": args.get("activity"), "pid": None,
               "capability_report": report}
        if args.get("include_tree", True):
            out["initial_tree"] = session.tree()
        return out

    def _tree(self, session_id: str, session: StubRenderSession,
              args: dict[str, Any]) -> dict[str, Any]:
        fmt = args.get("format", "full")
        if fmt != "full":
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                f"Tree format {fmt!r} is not implemented in the Python stub.",
                "Use format=full (diff is in the Rust fixture engine).")
        out = {**self._base(session_id, session), **session.tree()}
        root_selector = args.get("root_selector")
        if root_selector is not None:
            out["root"] = resolve(session.root, root_selector)
        return out

    def _act(self, session_id: str, session: StubRenderSession,
             args: dict[str, Any]) -> dict[str, Any]:
        action = args.get("action")
        if not isinstance(action, str) or not action:
            raise SelectorError("INVALID_ARGUMENT", "act requires `action`.",
                                "Pass tap|type|clear|scroll|swipe|back|home|"
                                "keyevent|wait_idle|long_press|double_tap.")
        selector = args.get("selector")
        if selector is None and args.get("coords") is not None:
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "Coords act is not implemented in the Python stub.",
                "Pass a semantic selector (preferred).")
        if selector is not None and not isinstance(selector, dict):
            raise SelectorError("INVALID_ARGUMENT",
                                "act `selector` must be an object.",
                                "Pass a semantic selector object.")
        text = args.get("text")
        out = session.act(action, selector,
                          text=text if isinstance(text, str) else None)
        if not args.get("return_diff", True):
            out = {**out, "diff": None}
        return {**self._base(session_id, session), **out}

    def _screenshot(self, session_id: str, session: StubRenderSession,
                    args: dict[str, Any]) -> dict[str, Any]:
        fmt = args.get("format", "png")
        if fmt != "png":
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                f"Screenshot format {fmt!r} unsupported in the Python stub.",
                "Request format=png.")
        if args.get("crop_selector") is not None:
            # Validate the selector (structured errors, AM-03) but do not
            # pretend the solid stub PNG was cropped.
            resolve(session.root, args["crop_selector"])
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "crop_selector is not implemented in the Python stub.",
                "Request a full screenshot, or use the Rust engine.")
        if args.get("crop_bounds") is not None:
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "crop_bounds is not implemented in the Python stub.",
                "Request a full screenshot, or use the Rust engine.")
        return {**self._base(session_id, session), "rev_id": session.rev_id,
                "screenshot": render_stub_png(412, 915)}
