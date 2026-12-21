"""Observe/state handlers for the emulator backend (tree/act/logs/...).

Mixin for EmulatorBackend; uses its adb plumbing (`_adb_run`, `_capture`
lives here, `_require_online`, `_session`, `_base`). Split out to keep
each file under the 400-line cap.
"""

from __future__ import annotations

import base64
import hashlib
import re
import time
from typing import Any

from render_bridge import SelectorError, evaluate_assertions
from render_bridge.logs import LOG_LEVELS, parse_rfc3339, redact_log_message, utc_now_rfc3339
from render_bridge.selector import diff_trees

from .emulator_parse import (
    parse_logcat, parse_snapshot_names, parse_top_activity,
    parse_uiautomator_xml, png_dimensions, prune_tree,
)

_SNAPSHOT_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


def _err(code: str, message: str, hint: str, **details: Any) -> SelectorError:
    return SelectorError(code, message, hint, mode="emulator", **details)


class EmulatorObserveMixin:
    # -- tree / act / screenshot --------------------------------------
    def _capture(self, session: _Session) -> tuple[dict[str, Any], str | None]:
        rc, out = self._adb_run("exec-out", "uiautomator", "dump", "/dev/tty",
                                timeout=120)
        try:
            root, package = parse_uiautomator_xml(out)
        except ValueError as exc:
            code = "TIMEOUT" if "idle" in out.lower() else "INTERNAL_ERROR"
            raise _err(code, f"uiautomator dump failed: {out.strip()[-300:]}",
                       "Retry once the UI is idle.") from exc
        session.root, session.root_package = root, package
        session.rev_id += 1
        return root, package

    def _refresh_activity(self, session: _Session) -> None:
        _rc, dump = self._adb_run("shell", "dumpsys", "activity", "activities")
        pkg, activity = parse_top_activity(dump)
        if activity:
            session.activity = activity
        if pkg and not session.root_package:
            session.root_package = pkg

    def _tool_tree(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        self._require_online()
        fmt = args.get("format") or ("diff" if args.get("since_rev") else "full")
        if fmt not in ("full", "diff"):
            raise _err("INVALID_ARGUMENT", f"Unknown tree format {fmt!r}.",
                       "Use full|diff.")
        max_depth, max_nodes = args.get("max_depth", 20), args.get("max_nodes", 250)
        for name, val, hi in (("max_depth", max_depth, 64), ("max_nodes", max_nodes, 2000)):
            if isinstance(val, bool) or not isinstance(val, int) or not 1 <= val <= hi:
                raise _err("INVALID_ARGUMENT", f"`{name}` must be in [1, {hi}].",
                           "Pass an integer in range.")
        before, before_rev = session.root, session.rev_id
        root, package = self._capture(session)
        self._refresh_activity(session)
        if args.get("root_selector") is not None:
            root = self._resolve(root, args["root_selector"])
        root, pruned, truncated = prune_tree(
            root, max_depth=max_depth, max_nodes=max_nodes,
            include_invisible=bool(args.get("include_invisible")))
        diff, fallback = None, None
        if fmt == "diff":
            if before is not None and args.get("root_selector") is None:
                diff = diff_trees(before, session.root)  # type: ignore[arg-type]
            else:
                fmt, fallback = "full", "no cached tree for diff; returned full"
        return {**self._base(session), "tree_source": "accessibility_uiautomator",
                "rev_id": session.rev_id,
                "base_rev_id": before_rev if diff else None,
                "format_returned": fmt, "fallback_reason": fallback,
                "root_package": package or session.package_name or "unknown",
                "root_activity": session.activity,
                "captured_at": utc_now_rfc3339(),
                "pruned_node_count": pruned, "truncated": truncated,
                "root": root if fmt == "full" else None, "diff": diff}

    def _screenshot_artifact(self, args: dict[str, Any]) -> dict[str, Any]:
        rc, out, err = self._run([self._adb(), "-s", self.serial, "exec-out",
                                  "screencap", "-p"], 120)
        try:
            width, height = png_dimensions(out)
        except ValueError as exc:
            raise _err("INTERNAL_ERROR",
                       f"screencap failed: {(out + err)[:200]!r}",
                       "Retry; check the emulator is booted.") from exc
        max_bytes = args.get("max_bytes")
        if isinstance(max_bytes, int) and len(out) > max_bytes:
            raise _err("CAPABILITY_UNSUPPORTED",
                       f"PNG is {len(out)} bytes > max_bytes {max_bytes}; "
                       "no downscale/encode wired.",
                       "Raise max_bytes.", capability_gap="screenshot_max_bytes")
        return {"format": "png", "mime_type": "image/png", "width": width,
                "height": height, "bytes": len(out),
                "sha256": hashlib.sha256(out).hexdigest(),
                "data_base64": base64.b64encode(out).decode("ascii"),
                "captured_at": utc_now_rfc3339()}

    def _tool_screenshot(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        if args.get("format", "png") != "png":
            raise _err("CAPABILITY_UNSUPPORTED",
                       "Only PNG screencap is wired (no WebP encoder).",
                       "Request format=png.", capability_gap="webp_encoding_emulator")
        if args.get("crop_bounds") is not None or args.get("crop_selector") is not None \
                or args.get("scale", 1.0) != 1.0:
            raise _err("CAPABILITY_UNSUPPORTED",
                       "Crop/scale is not wired in phone mode.",
                       "Request a full screenshot.",
                       capability_gap="crop_screenshot_emulator")
        self._require_online()
        return {**self._base(session), "mode_fidelity": "virtual_framebuffer",
                "rev_id": session.rev_id,
                "screenshot": self._screenshot_artifact(args)}

    # -- logs / snapshot / reset / assert -----------------------------
    def _fetch_logs(self, session: _Session, args: dict[str, Any]) -> dict[str, Any]:
        tail = args.get("tail") or 1000
        cmd = ["logcat", "-d", "-v", "threadtime", "-t", str(int(tail))]
        package = args.get("package_name")
        if package:
            pid = session.pid if package == session.package_name else None
            if pid is None:
                _rc, pid_out = self._adb_run("shell", "pidof", str(package))
                pid = int(pid_out.split()[0]) if pid_out.split() \
                    and pid_out.split()[0].isdigit() else None
            if pid:
                cmd += ["--pid", str(pid)]
        rc, out = self._adb_run(*cmd, timeout=120)
        if rc != 0:
            raise _err("INTERNAL_ERROR", f"logcat failed: {out.strip()[-200:]}",
                       "Retry logs.")
        entries = parse_logcat(out)
        level_min = args.get("level_min", "info")
        if level_min not in LOG_LEVELS:
            raise _err("INVALID_ARGUMENT", f"Unknown level_min {level_min!r}.",
                       "Use verbose|debug|info|warn|error|fatal.")
        floor = LOG_LEVELS.index(level_min)
        tags = set(args["tags"]) if isinstance(args.get("tags"), list) else None
        since = parse_rfc3339(args["since_ts"]) if args.get("since_ts") else None
        kept, redactions = [], 0
        for entry in entries:
            if LOG_LEVELS.index(entry["level"]) < floor:
                continue
            if tags is not None and entry["tag"] not in tags:
                continue
            if args.get("query") and str(args["query"]) not in entry["message"]:
                continue
            if since and parse_rfc3339(entry["timestamp"]) < since:
                continue
            entry = dict(entry)
            entry["message"], n = redact_log_message(entry["message"])
            redactions += n
            if package:
                entry["package_name"] = package
            kept.append(entry)
        cursor = args.get("cursor")
        offset = int(cursor) if isinstance(cursor, str) and cursor.isdigit() else 0
        limit = args.get("limit", 100)
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or not 1 <= limit <= 1000:
            raise _err("INVALID_ARGUMENT", "`limit` must be in [1, 1000].",
                       "Pass an integer in range.")
        page = kept[offset:offset + limit]
        return {"entries": page, "next_cursor": str(offset + len(page)),
                "has_more": offset + len(page) < len(kept),
                "dropped_count": 0, "redactions_applied": redactions}

    def _tool_logs(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        allowed = {"session_id", "cursor", "tail", "limit", "level_min",
                   "tags", "package_name", "query", "since_ts"}
        if extra := sorted(set(args) - allowed):
            raise _err("INVALID_ARGUMENT", f"Unknown field(s) for `logs`: {extra}.",
                       "Check LogsInput in spec/tools.schema.json.")
        self._require_online()
        return {**self._base(session), "log_source": "logcat",
                **self._fetch_logs(session, args)}

    def _snapshot_names(self) -> set[str]:
        _rc, out = self._adb_run("emu", "avd", "snapshot", "list", timeout=60)
        return parse_snapshot_names(out)

    def _tool_snapshot(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        name = args.get("name")
        if not isinstance(name, str) or not _SNAPSHOT_RE.match(name):
            raise _err("INVALID_ARGUMENT", f"Bad snapshot name {name!r}.",
                       "Use ^[a-zA-Z0-9._-]{1,64}$.")
        self._require_online()
        if name in self._snapshot_names() and not args.get("overwrite"):
            raise _err("SNAPSHOT_EXISTS", f"Snapshot {name!r} exists.",
                       "Pass overwrite=true or pick another name.")
        rc, out = self._adb_run("emu", "avd", "snapshot", "save", name, timeout=300)
        if rc != 0 or re.search(r"KO|error", out, re.I):
            raise _err("INTERNAL_ERROR", f"Snapshot save failed: {out.strip()[-200:]}",
                       "Check emulator console/snapshot support.")
        # size_bytes 0 = unknown (guest snapshot size not exposed over adb).
        return {**self._base(session), "idempotency_replayed": False,
                "snapshot_scope": "vm_disk_ram", "name": name,
                "created_at": utc_now_rfc3339(), "size_bytes": 0}

    def _tool_reset(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        started = time.monotonic()
        target = args.get("target")
        if target not in ("snapshot", "clean_boot", "app_data", "session"):
            raise _err("INVALID_ARGUMENT", f"Unknown reset target {target!r}.",
                       "Use snapshot|clean_boot|app_data|session.")
        name = args.get("snapshot_name")
        if target == "session":
            self._sessions.pop(session.session_id, None)
            return {**self._base(session), "idempotency_replayed": False,
                    "reset_scope": "session", "target": target,
                    "snapshot_name": None, "session_closed": True,
                    "duration_ms": int((time.monotonic() - started) * 1000),
                    "rev_id": None}
        self._require_online()
        if target == "app_data":
            package = args.get("package_name") or session.package_name
            if not package:
                raise _err("INVALID_ARGUMENT",
                           "reset app_data needs a package (install/launch first).",
                           "Pass package_name.")
            rc, out = self._adb_run("shell", "pm", "clear", str(package))
            if rc != 0 or "Success" not in out:
                raise _err("INTERNAL_ERROR", f"pm clear failed: {out.strip()[-200:]}",
                           "Check the package exists.")
            scope = "app_data"
        elif target == "snapshot":
            if not isinstance(name, str) or not name:
                raise _err("INVALID_ARGUMENT", "reset snapshot requires `snapshot_name`.",
                           "Pass the snapshot to load.")
            if name not in self._snapshot_names():
                raise _err("SNAPSHOT_NOT_FOUND", f"No snapshot {name!r}.",
                           "Take a snapshot first.")
            rc, out = self._adb_run("emu", "avd", "snapshot", "load", name,
                                    timeout=300)
            if rc != 0 or re.search(r"KO|error", out, re.I):
                raise _err("INTERNAL_ERROR",
                           f"Snapshot load failed: {out.strip()[-200:]}",
                           "Check the snapshot is valid for this AVD.")
            scope = "vm_snapshot"
        else:  # clean_boot: guest reboot, data preserved, RAM already held
            self._adb_run("reboot", timeout=60)
            for _ in range(240):
                self._sleep(0.5)
                _rc, prop = self._adb_run("shell", "getprop",
                                          "sys.boot_completed", timeout=30)
                if prop.strip() == "1":
                    break
            else:
                raise _err("TIMEOUT", "Guest reboot did not complete in 120s.",
                           "Wait for boot, then retry tree/launch.")
            scope = "vm_snapshot"
        session.rev_id += 1
        session.root = None
        return {**self._base(session), "idempotency_replayed": False,
                "reset_scope": scope, "target": target,
                "snapshot_name": name if target == "snapshot" else None,
                "session_closed": False,
                "duration_ms": int((time.monotonic() - started) * 1000),
                "rev_id": session.rev_id}

    def _tool_assert(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        allowed = {"session_id", "match", "assertions", "timeout_ms",
                   "poll_interval_ms", "capture_screenshot_on_failure"}
        if extra := sorted(set(args) - allowed):
            raise _err("INVALID_ARGUMENT", f"Unknown field(s) for `assert`: {extra}.",
                       "Check AssertInput in spec/tools.schema.json.")
        self._require_online()
        timeout_ms = args.get("timeout_ms") or 0
        poll_ms = args.get("poll_interval_ms") or 200
        deadline = time.monotonic() + min(int(timeout_ms), 30000) / 1000
        while True:
            root, package = self._capture(session)
            self._refresh_activity(session)
            adapter = type("Adapter", (), {})()
            adapter.root, adapter.rev_id = root, session.rev_id
            adapter.package_name = package or session.package_name or "unknown"
            adapter.activity = session.activity or "unknown"
            adapter.width = root["bounds"]["right"] or 720
            adapter.height = root["bounds"]["bottom"] or 1280
            adapter.query_logs = lambda **kw: self._fetch_logs(  # noqa: E731
                session, {"level_min": kw.get("level_min", "verbose"),
                          "tags": kw.get("tags"), "limit": 1000})
            try:
                result = evaluate_assertions(
                    adapter, {**args, "timeout_ms": 0,
                              "capture_screenshot_on_failure": False})
            except SelectorError as exc:
                exc.mode = "emulator"
                raise
            if result["passed"] or time.monotonic() >= deadline:
                break
            self._sleep(max(int(poll_ms), 50) / 1000)
        failure = None
        if not result["passed"] and args.get("capture_screenshot_on_failure", True):
            failure = self._screenshot_artifact({})
        return {**self._base(session), **result, "rev_id": session.rev_id,
                "failure_screenshot": failure}
