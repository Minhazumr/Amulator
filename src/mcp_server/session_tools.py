"""AM-02: wire Python MCP tools/call to the render contract stub session.

Honesty: dispatches to `StubRenderSession` (sample tree / fixture data,
`stub: true`, `is_sample_data: true`). No Android, Robolectric, or JVM
executes. A bare APK/AAB is rejected as opaque to render mode; `logs`
and UI/log `assert` predicates run honestly over the fixture session;
`network`, `env`, and `assert` network predicates fail with structured
`CAPABILITY_UNSUPPORTED`.
"""

from __future__ import annotations

import pathlib
import time
from typing import Any

from render_bridge import SelectorError, StubRenderSession, fixture_session
from render_bridge.screenshot import render_stub_png
from render_bridge.selector import resolve

from ._schema_shape import (
    format_act_output,
    format_launch_output,
    format_reset_output,
    format_snapshot_output,
    format_tree_output,
    install_metadata,
)
from .errors import make_error_envelope, new_audit_id
from .observe_tools import (
    handle_assert,
    handle_env,
    handle_logs,
    handle_network,
)

IMPLEMENTED_TOOLS = ("install", "launch", "tree", "act", "screenshot",
                     "logs", "snapshot", "reset", "assert")
UNSUPPORTED_STUB_TOOLS = ("network", "env")
_SAMPLE_PACKAGES = ("sample", "sample-notes")
_FIXTURE_PACKAGES = ("base-dashboard", "render-app")


def _load_fixture_session(name="base-dashboard", path=None):
    """Named/by-path fixture load; failures are structured APK_INVALID."""
    try:
        return fixture_session(name, path=path)
    except (ValueError, KeyError, OSError) as exc:
        raise SelectorError("APK_INVALID", f"Fixture is not usable: {exc}",
                            "Pass a transcribed-tree or render-fixture JSON.") from exc


def _is_render_bundle_path(path: pathlib.Path) -> bool:
    if path.is_file() and path.name == "render-catalog.json":
        return True
    if path.is_dir() and not (path / "render-fixture.json").is_file():
        return (path / "render-catalog.json").is_file() or (path / "classes.jar").is_file()
    return False


class StubSessionRegistry:
    """session_id -> StubRenderSession, created by install/launch."""

    def __init__(self) -> None:
        self._sessions: dict[str, StubRenderSession] = {}
        self._counter = 0

    def call(
        self, tool: str, args: dict[str, Any], report: dict[str, Any]
    ) -> tuple[bool, dict[str, Any]]:
        """Return (is_error, envelope) like the Rust MCP layer."""
        try:
            output = self._dispatch(tool, args, report)
        except SelectorError as exc:
            details = dict(exc.details) if exc.details else None
            raw_sid = args.get("session_id")
            session_id = raw_sid if isinstance(raw_sid, str) else None
            return True, make_error_envelope(
                code=exc.code,
                category=exc.category,
                retryable=exc.retryable,
                mode="render",
                capability_gap=exc.capability_gap,
                message=exc.message,
                hint=exc.hint,
                audit_id=exc.audit_id,
                session_id=session_id,
                capability_report=report if exc.code == "CAPABILITY_UNSUPPORTED" else None,
                details=details,
            )
        return False, {"ok": True, "tool": tool, "output": output}

    # -- helpers ------------------------------------------------------
    def _new_session(
        self, session: StubRenderSession, wanted_id: Any
    ) -> str:
        if wanted_id is not None:
            if not isinstance(wanted_id, str) or wanted_id not in self._sessions:
                raise SelectorError(
                    "SESSION_NOT_FOUND", f"Unknown session_id {wanted_id!r}.",
                    "Omit session_id to create one, or call install first.",
                )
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
                "Call install or launch first and pass its session_id.",
            )
        session = self._sessions.get(session_id)
        if session is None:
            raise SelectorError(
                "SESSION_NOT_FOUND", f"Unknown session_id {session_id!r}.",
                "Call install or launch to create a session.",
            )
        return session_id, session

    @staticmethod
    def _check_mode(args: dict[str, Any]) -> None:
        mode = args.get("mode", "auto")
        if mode not in ("auto", "render"):
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                f"Mode {mode!r} is not implemented yet; render stub only.",
                "Use mode=render/auto for fixture, mode=emulator via the MCP server.",
                capability_gap=f"{mode}_unimplemented",
            )

    @staticmethod
    def _base(session_id: str) -> dict[str, Any]:
        return {
            "audit_id": new_audit_id(),
            "session_id": session_id,
            "mode": "render",
        }

    # -- dispatch -----------------------------------------------------
    def _dispatch(
        self, tool: str, args: dict[str, Any], report: dict[str, Any]
    ) -> dict[str, Any]:
        if tool == "install":
            return self._install(args, report)
        if tool == "launch":
            return self._launch(args, report)
        if tool not in IMPLEMENTED_TOOLS and tool not in UNSUPPORTED_STUB_TOOLS:
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                f"Tool {tool!r} is not implemented yet in stub registry.",
                f"Implemented: {', '.join(IMPLEMENTED_TOOLS)}.",
                capability_gap="stub_unimplemented",
            )
        session_id, session = self._session(args)
        if tool == "tree":
            return self._tree(session_id, session, args)
        if tool == "act":
            return self._act(session_id, session, args)
        if tool == "screenshot":
            return self._screenshot(session_id, session, args)
        if tool == "logs":
            return handle_logs(session, args, self._base(session_id))
        if tool == "assert":
            return handle_assert(session, args, self._base(session_id))
        if tool == "network":
            handle_network(args)
        if tool == "env":
            handle_env(args)
        if tool == "snapshot":
            name = args.get("name")
            if not isinstance(name, str) or not name:
                raise SelectorError(
                    "INVALID_ARGUMENT", "snapshot requires `name`.",
                    "Pass a snapshot name.",
                )
            out = session.snapshot(name, overwrite=bool(args.get("overwrite")))
            return format_snapshot_output(self._base(session_id), session, out)
        if tool == "reset":
            return self._reset(session_id, session, args)
        raise AssertionError(f"Unhandled tool: {tool!r}")

    def _reset(
        self, session_id: str, session: StubRenderSession, args: dict[str, Any]
    ) -> dict[str, Any]:
        started = time.monotonic()
        target = args.get("target")
        if not isinstance(target, str) or not target:
            raise SelectorError(
                "INVALID_ARGUMENT", "reset requires `target`.",
                "Use snapshot|clean_boot|app_data|session.",
            )
        base = self._base(session_id)
        if target == "session":
            self._sessions.pop(session_id, None)
            return format_reset_output(
                base, reset_scope="session", target="session", snapshot_name=None,
                session_closed=True, duration_ms=max(0, int((time.monotonic() - started) * 1000)),
                rev_id=None,
            )
        out = session.reset(target, args.get("snapshot_name"))
        scope = "app_data" if target == "app_data" else "jvm_memory"
        return format_reset_output(
            base, reset_scope=scope, target=out["target"], snapshot_name=out["snapshot_name"],
            session_closed=False, duration_ms=max(0, int((time.monotonic() - started) * 1000)),
            rev_id=out["rev_id"],
        )

    def _install(
        self, args: dict[str, Any], report: dict[str, Any]
    ) -> dict[str, Any]:
        self._check_mode(args)
        apk_path = args.get("apk_path")
        if not isinstance(apk_path, str) or not apk_path:
            raise SelectorError(
                "INVALID_ARGUMENT", "install requires `apk_path`.",
                "Pass 'sample', 'base-dashboard', 'render-app', or a fixture "
                ".json path; a bare APK/AAB cannot render.",
            )
        lower = apk_path.lower()
        if lower.endswith((".apk", ".aab")):
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "Bare APK/AAB cannot run in render mode: Robolectric needs "
                "JVM test-classpath bytecode, not dex/AAB modules.",
                "Supply a fixture/sample, or install with mode=emulator.",
                capability_gap="robolectric_classpath",
            )
        if apk_path in _SAMPLE_PACKAGES:
            session = StubRenderSession()
        elif apk_path in _FIXTURE_PACKAGES:
            session = _load_fixture_session(apk_path)
        elif pathlib.Path(apk_path).exists():
            candidate = pathlib.Path(apk_path)
            if _is_render_bundle_path(candidate):
                raise SelectorError(
                    "CAPABILITY_UNSUPPORTED",
                    "Render bundle loading (`load_bundle`) is not implemented yet in the Python stub.",
                    "Pass 'sample', 'base-dashboard', 'render-app', or a fixture .json path.",
                    capability_gap="load_bundle_unimplemented",
                )
            session = _load_fixture_session(path=apk_path)
        else:
            raise SelectorError(
                "APK_INVALID", f"Cannot read {apk_path!r}.",
                "Pass 'sample', 'base-dashboard', 'render-app', or an existing "
                "fixture .json path.",
            )
        session_id = self._new_session(session, args.get("session_id"))
        try:  # re-reads the fixture; keep mid-install failures structured
            meta = install_metadata(apk_path, session, _SAMPLE_PACKAGES, _FIXTURE_PACKAGES)
        except (ValueError, KeyError, OSError) as exc:
            raise SelectorError("APK_INVALID", f"Fixture is not usable: {exc}",
                                "Pass a transcribed-tree or render-fixture JSON.") from exc
        return {
            **self._base(session_id),
            "idempotency_replayed": False,
            "package_name": session.package_name,
            **meta,
            "capability_report": report,
        }

    def _launch(
        self, args: dict[str, Any], report: dict[str, Any]
    ) -> dict[str, Any]:
        started = time.monotonic()
        self._check_mode(args)
        package = args.get("package_name")
        if not isinstance(package, str) or not package:
            raise SelectorError(
                "INVALID_ARGUMENT", "launch requires `package_name`.",
                "Pass the installed package.",
            )
        if args.get("session_id") is not None:
            session_id, session = self._session(args)
            accepted = {session.package_name, session.label}
            if session.label == "sample-notes":
                accepted.update(_SAMPLE_PACKAGES)
            if package not in accepted:
                raise SelectorError(
                    "LAUNCH_FAILED",
                    f"Session has {session.package_name!r} installed, not {package!r}.",
                    "Install the requested package or launch the installed one.",
                )
        elif package in _SAMPLE_PACKAGES:
            session = StubRenderSession()
            session_id = self._new_session(session, None)
        elif package in _FIXTURE_PACKAGES:
            session = _load_fixture_session(package)
            session_id = self._new_session(session, None)
        elif package == "com.example.notes.fixture":
            session = _load_fixture_session("render-app")
            session_id = self._new_session(session, None)
        else:
            raise SelectorError(
                "LAUNCH_FAILED",
                f"Package {package!r} is not installed in any session.",
                "Call install with a fixture/sample first.",
            )
        if isinstance(args.get("activity"), str) and args["activity"]:
            session.activity = args["activity"]
        if args.get("clear_app_data") is True:
            session.reset("app_data")
        session.append_log(
            "info",
            "StubRender",
            f"launched {session.package_name}/{session.activity} (sample fixture)",
        )
        return format_launch_output(
            self._base(session_id), session, report,
            bool(args.get("include_tree", True)),
            max(0, int((time.monotonic() - started) * 1000)),
        )

    def _tree(
        self, session_id: str, session: StubRenderSession, args: dict[str, Any]
    ) -> dict[str, Any]:
        fmt = args.get("format", "full")
        if fmt != "full":
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                f"Tree format {fmt!r} is not implemented in the Python stub.",
                "Use format=full (diff is in the Rust fixture engine).",
                capability_gap="tree_diff_python_stub",
            )
        root_selector = args.get("root_selector")
        root_node = resolve(session.root, root_selector) if root_selector is not None else session.root
        return format_tree_output(self._base(session_id), session, root_node)

    def _act(
        self, session_id: str, session: StubRenderSession, args: dict[str, Any]
    ) -> dict[str, Any]:
        action = args.get("action")
        if not isinstance(action, str) or not action:
            raise SelectorError(
                "INVALID_ARGUMENT", "act requires `action`.",
                "Pass tap|type|clear|scroll|swipe|back|home|"
                "keyevent|wait_idle|long_press|double_tap.",
            )
        selector = args.get("selector")
        if selector is None and args.get("coords") is not None:
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "Coords act is not implemented in the Python stub.",
                "Pass a semantic selector (preferred).",
                capability_gap="coords_act_python_stub",
            )
        if selector is not None and not isinstance(selector, dict):
            raise SelectorError(
                "INVALID_ARGUMENT", "act `selector` must be an object.",
                "Pass a semantic selector object.",
            )
        text = args.get("text")
        out = session.act(
            action, selector, text=text if isinstance(text, str) else None
        )
        return format_act_output(self._base(session_id), out, bool(args.get("return_diff", True)))

    def _screenshot(
        self, session_id: str, session: StubRenderSession, args: dict[str, Any]
    ) -> dict[str, Any]:
        fmt = args.get("format", "png")
        if fmt != "png":
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                f"Screenshot format {fmt!r} unsupported in the Python stub.",
                "Request format=png.",
                capability_gap="webp_encoding_python_stub",
            )
        if args.get("crop_selector") is not None:
            resolve(session.root, args["crop_selector"])
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "crop_selector is not implemented in the Python stub.",
                "Request a full screenshot, or use the Rust engine.",
                capability_gap="crop_screenshot_python_stub",
            )
        if args.get("crop_bounds") is not None:
            raise SelectorError(
                "CAPABILITY_UNSUPPORTED",
                "crop_bounds is not implemented in the Python stub.",
                "Request a full screenshot, or use the Rust engine.",
                capability_gap="crop_screenshot_python_stub",
            )
        return {
            **self._base(session_id),
            "mode_fidelity": "software_layout_approx",
            "rev_id": session.rev_id,
            "screenshot": render_stub_png(session.width, session.height),
        }
