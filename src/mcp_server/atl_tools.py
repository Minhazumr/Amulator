"""Act/screenshot/logs/reset/assert handlers for the ATL backend.

Mixin for AtlBackend; split out for the 400-line cap. Uses its driver
(`_drv`), `_session`, `_base`, `_unsupported` plumbing.
"""

from __future__ import annotations

import base64
import hashlib
import pathlib
import tempfile
import time
from typing import Any

from render_bridge import SelectorError
from render_bridge.logs import LOG_LEVELS, redact_log_message, utc_now_rfc3339

from .emulator_parse import png_dimensions

_KEYS = {"back": "Escape", "home": "Super_L", "enter": "Return",
         "tab": "Tab", "del": "BackSpace", "delete": "Delete",
         "space": "space", "menu": "Menu", "search": "Find",
         "dpad_up": "Up", "dpad_down": "Down", "dpad_left": "Left",
         "dpad_right": "Right", "dpad_center": "Return"}


def _err(code: str, message: str, hint: str, **details: Any) -> SelectorError:
    return SelectorError(code, message, hint, mode="atl", **details)


class AtlToolsMixin:
    # -- act / screenshot / logs --------------------------------------
    def _tool_act(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        action = args.get("action")
        actions = ("tap", "long_press", "double_tap", "type", "clear",
                   "swipe", "scroll", "back", "home", "keyevent", "wait_idle")
        if action not in actions:
            raise _err("INVALID_ARGUMENT", f"Unknown action {action!r}.",
                       f"Use {'|'.join(actions)}.")
        if args.get("selector") is not None:
            raise self._unsupported(
                "selector act", "semantic_act",
                "Pass coords from a screenshot; no UI tree in atl mode.")
        coords = args.get("coords") if isinstance(args.get("coords"), dict) else None
        point = (int(coords.get("x", 0)), int(coords.get("y", 0))) if coords else None
        if action in ("tap", "long_press", "double_tap", "type", "clear") \
                and point is None:
            raise _err("INVALID_ARGUMENT", f"act {action} requires coords.",
                       "Screenshot first, then pass coords {x,y}.")
        if action == "type" and not isinstance(args.get("text"), str):
            raise _err("INVALID_ARGUMENT", "act type requires `text`.",
                       "Pass the text to type (focus NOT_VERIFIED in ATL).")
        if action in ("swipe", "scroll") and args.get("direction") not in (
                "up", "down", "left", "right"):
            raise _err("INVALID_ARGUMENT", f"act {action} requires `direction`.",
                       "Use up|down|left|right.")
        drv = self._drv()
        before_rev = session.rev_id
        if action == "tap":
            drv.tap(*point)  # type: ignore[arg-type]
        elif action == "double_tap":
            drv.tap(*point); drv.tap(*point)  # type: ignore[arg-type]
        elif action == "long_press":
            drv.swipe(point[0], point[1], point[0], point[1])  # type: ignore[index]
        elif action in ("type", "clear"):
            drv.tap(*point)  # type: ignore[arg-type]
            if action == "clear" or args.get("clear_before_type"):
                drv.key("a")  # best-effort; focus itself is NOT_VERIFIED
            if action == "type":
                drv.text(args["text"])
        elif action in ("swipe", "scroll"):
            cx, cy = point or (360, 640)
            ratio = float(args.get("distance_ratio") or 0.6)
            dx, dy = int(720 * ratio / 2), int(1280 * ratio / 2)
            direction = args["direction"]
            if action == "scroll":
                direction = {"up": "down", "down": "up",
                             "left": "right", "right": "left"}[direction]
            delta = {"up": (0, -dy), "down": (0, dy),
                     "left": (-dx, 0), "right": (dx, 0)}[direction]
            drv.swipe(cx, cy, cx + delta[0], cy + delta[1])
        elif action in ("back", "home"):
            drv.key(_KEYS[action])
        elif action == "keyevent":
            if args.get("key_code") is None:
                raise _err("INVALID_ARGUMENT", "act keyevent requires `key_code`.",
                           "Pass a key name (back|home|enter|tab|...).")
            name = str(args["key_code"]).lower().removeprefix("keycode_")
            if name not in _KEYS:
                raise self._unsupported(f"keyevent {name!r}", "semantic_act",
                                        f"Supported: {'|'.join(sorted(_KEYS))}.")
            drv.key(_KEYS[name])
        wait_ms = args.get("wait_idle_ms")
        if isinstance(wait_ms, int) and wait_ms > 0:
            time.sleep(min(wait_ms, 15000) / 1000)
        session.rev_id += 1
        return {**self._base(session), "idempotency_replayed": False,
                "input_source": "xtest_input", "action": action,
                "target_ref": None,
                "target_bounds": ({"left": point[0], "top": point[1],
                                   "right": point[0], "bottom": point[1]}
                                  if point else None),
                "redacted_echo": False, "before_rev_id": before_rev,
                "after_rev_id": session.rev_id, "diff": None}

    def _screenshot_artifact(self, args: dict[str, Any]) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            out = str(pathlib.Path(tmp) / "atl.png")
            result = self._drv().screenshot(out)
            if not result.get("ok"):
                raise _err("INTERNAL_ERROR",
                           f"ATL screenshot failed: {str(result)[-200:]}",
                           "Check the app is running (launch mode=atl).")
            data = pathlib.Path(out).read_bytes()
        try:
            width, height = png_dimensions(data)
        except ValueError as exc:
            raise _err("INTERNAL_ERROR", "ATL screenshot is not a PNG.",
                       "Retry screenshot.") from exc
        max_bytes = args.get("max_bytes")
        if isinstance(max_bytes, int) and len(data) > max_bytes:
            raise self._unsupported(
                f"PNG {len(data)} bytes > max_bytes {max_bytes}",
                "screenshot_max_bytes", "Raise max_bytes; no downscale wired.")
        return {"format": "png", "mime_type": "image/png", "width": width,
                "height": height, "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "data_base64": base64.b64encode(data).decode("ascii"),
                "captured_at": utc_now_rfc3339()}

    def _tool_screenshot(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        if args.get("format", "png") != "png":
            raise self._unsupported("non-PNG screenshot", "webp_encoding_atl",
                                    "Request format=png.")
        if args.get("crop_bounds") is not None \
                or args.get("crop_selector") is not None \
                or args.get("scale", 1.0) != 1.0:
            raise self._unsupported("crop/scale screenshot",
                                    "crop_screenshot_atl",
                                    "Request a full screenshot.")
        return {**self._base(session), "mode_fidelity": "xvfb_framebuffer",
                "rev_id": session.rev_id,
                "screenshot": self._screenshot_artifact(args)}

    def _fetch_logs(self, args: dict[str, Any]) -> dict[str, Any]:
        tail = int(args.get("tail") or 1000)
        raw = self._drv().logs(tail)
        level_min = args.get("level_min", "info")
        if level_min not in LOG_LEVELS:
            raise _err("INVALID_ARGUMENT", f"Unknown level_min {level_min!r}.",
                       "Use verbose|debug|info|warn|error|fatal.")
        floor = LOG_LEVELS.index(level_min)
        kept, redactions = [], 0
        for entry in raw:
            if LOG_LEVELS.index(entry["level"]) < floor:
                continue
            if args.get("query") and str(args["query"]) not in entry["message"]:
                continue
            entry = dict(entry)
            entry["message"], n = redact_log_message(entry["message"])
            redactions += n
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
        return {**self._base(session), "log_source": "atl_process_log",
                **self._fetch_logs(args)}

    # -- reset / assert -------------------------------------------------
    def _tool_reset(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        started = time.monotonic()
        target = args.get("target")
        if target not in ("snapshot", "clean_boot", "app_data", "session"):
            raise _err("INVALID_ARGUMENT", f"Unknown reset target {target!r}.",
                       "Use app_data|session in atl mode.")
        if target in ("snapshot", "clean_boot"):
            raise self._unsupported(f"reset {target}", "vm_snapshot",
                                    "Use reset app_data or session.")
        if target == "session":
            self._drv().stop()
            self._sessions.pop(session.session_id, None)
            return {**self._base(session), "idempotency_replayed": False,
                    "reset_scope": "session", "target": target,
                    "snapshot_name": None, "session_closed": True,
                    "duration_ms": int((time.monotonic() - started) * 1000),
                    "rev_id": None}
        package = args.get("package_name") or session.package_name
        if not package:
            raise _err("INVALID_ARGUMENT",
                       "reset app_data needs a package (install/launch first).",
                       "Pass package_name.")
        status = self._drv().status()
        if status.get("app_alive") and status.get("pkg") == package:
            self._drv().stop()
        self._drv().clear_data(str(package))
        session.rev_id += 1
        return {**self._base(session), "idempotency_replayed": False,
                "reset_scope": "app_data", "target": target,
                "snapshot_name": None, "session_closed": False,
                "duration_ms": int((time.monotonic() - started) * 1000),
                "rev_id": session.rev_id}

    def _tool_assert(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        assertions = args.get("assertions")
        if not isinstance(assertions, list) or not assertions:
            raise _err("INVALID_ARGUMENT", "assert requires `assertions`.",
                       "Pass log assertions; UI assertions need a tree (unsupported).")
        started = time.monotonic()
        results = []
        for index, item in enumerate(assertions):
            kind = item.get("kind") or item.get("type") if isinstance(item, dict) else None
            if kind not in ("log_contains", "log_not_contains"):
                raise self._unsupported(
                    f"assertion {kind!r}", "ui_tree",
                    "Only log_contains/log_not_contains in atl mode.")
            needle = str(item.get("expected_text") or item.get("text") or item.get("query") or "")
            entries = self._fetch_logs({"limit": 1000})["entries"]
            found = any(needle in e["message"] for e in entries)
            passed = found if kind == "log_contains" else not found
            results.append({"index": index, "kind": kind, "passed": passed,
                            "message": f"{kind} {needle!r}: "
                                       f"{'found' if found else 'not found'}"})
        match = args.get("match") or "all"
        passed = all(r["passed"] for r in results) if match == "all" \
            else any(r["passed"] for r in results)
        failure = None
        if not passed and args.get("capture_screenshot_on_failure", True):
            try:
                failure = self._screenshot_artifact({})
            except SelectorError:
                failure = None
        return {**self._base(session), "passed": passed, "match": match,
                "results": results,
                "duration_ms": int((time.monotonic() - started) * 1000),
                "rev_id": session.rev_id, "failure_screenshot": failure}
