"""Act handler for the emulator backend (selector/coords -> adb input).

Mixin for EmulatorBackend; split out for the 400-line cap.
"""

from __future__ import annotations

import shlex
from typing import Any

from render_bridge import SelectorError
from render_bridge.selector import diff_trees, resolve

_KEYCODES = {"back": "4", "home": "3", "enter": "66", "tab": "61",
             "del": "67", "delete": "67", "space": "62", "menu": "82",
             "search": "84", "power": "26", "volume_up": "24",
             "volume_down": "25", "dpad_up": "19", "dpad_down": "20",
             "dpad_left": "21", "dpad_right": "22", "dpad_center": "23"}


def _err(code: str, message: str, hint: str, **details: Any) -> SelectorError:
    return SelectorError(code, message, hint, mode="emulator", **details)


class EmulatorActMixin:
    @staticmethod
    def _resolve(root: dict[str, Any], selector: Any) -> dict[str, Any]:
        if not isinstance(selector, dict):
            raise _err("INVALID_ARGUMENT", "`selector` must be an object.",
                       "Pass a semantic selector object.")
        try:
            return resolve(root, selector)
        except SelectorError as exc:
            exc.mode = "emulator"
            raise

    def _input(self, *args: str) -> None:
        rc, out = self._adb_run("shell", "input", *args, timeout=60)
        if rc != 0:
            raise _err("INTERNAL_ERROR", f"adb input failed: {out.strip()[-200:]}",
                       "Retry the action.")

    def _tool_act(self, args: dict[str, Any], _r: dict[str, Any]) -> dict[str, Any]:
        session = self._session(args)
        action = args.get("action")
        actions = ("tap", "long_press", "double_tap", "type", "clear",
                   "swipe", "scroll", "back", "home", "keyevent", "wait_idle")
        if action not in actions:
            raise _err("INVALID_ARGUMENT", f"Unknown action {action!r}.",
                       f"Use {'|'.join(actions)}.")
        if action == "type" and not isinstance(args.get("text"), str):
            raise _err("INVALID_ARGUMENT", "act type requires `text`.",
                       "Pass the text to type.")
        if action == "keyevent" and args.get("key_code") is None:
            raise _err("INVALID_ARGUMENT", "act keyevent requires `key_code`.",
                       "Pass a key name or numeric code.")
        if action in ("swipe", "scroll") and args.get("direction") not in (
                "up", "down", "left", "right"):
            raise _err("INVALID_ARGUMENT", f"act {action} requires `direction`.",
                       "Use up|down|left|right.")
        self._require_online()
        before_rev = session.rev_id
        before, node = None, None
        if args.get("selector") is not None or args.get("return_diff", True):
            before, _pkg = self._capture(session)
            before_rev = session.rev_id
        if args.get("selector") is not None:
            node = self._resolve(before, args["selector"])  # type: ignore[arg-type]
            if not node["state"]["visible"]:
                raise _err("ELEMENT_NOT_ACTIONABLE",
                           "Selector matched a non-visible/zero-area node.",
                           "Re-read the tree and pick a visible node.",
                           ref=node["ref"])
        coords = args.get("coords") if isinstance(args.get("coords"), dict) else None
        point = None
        if node is not None:
            b = node["bounds"]
            point = ((b["left"] + b["right"]) // 2, (b["top"] + b["bottom"]) // 2)
        elif coords is not None:
            point = (int(coords.get("x", 0)), int(coords.get("y", 0)))
        redacted = bool(node and node["state"]["password"]
                        and action in ("type", "clear"))
        duration = int(args.get("duration_ms") or 300)
        if action in ("tap", "long_press", "double_tap", "type", "clear") \
                and point is None:
            raise _err("INVALID_ARGUMENT", f"act {action} requires selector or coords.",
                       "Pass a semantic selector (preferred) or coords.")
        if action == "tap":
            self._input("tap", *map(str, point))  # type: ignore[arg-type]
        elif action == "double_tap":
            self._input("tap", *map(str, point)); self._input("tap", *map(str, point))  # type: ignore[arg-type]
        elif action == "long_press":
            self._input("swipe", *map(str, point), *map(str, point),  # type: ignore[arg-type]
                        str(max(duration, 600)))
        elif action in ("type", "clear"):
            self._input("tap", *map(str, point))  # type: ignore[arg-type]
            if action == "clear" or args.get("clear_before_type"):
                self._adb_run("shell", "input", "keycombination", "113", "29")
                self._input("keyevent", "67")
            if action == "type":
                text = args["text"].replace("%", "%%").replace(" ", "%s")
                self._input("text", shlex.quote(text))
        elif action in ("swipe", "scroll"):
            bounds = node["bounds"] if node else (before or {}).get("bounds") or \
                {"left": 0, "top": 0, "right": 720, "bottom": 1280}
            cx = (bounds["left"] + bounds["right"]) // 2
            cy = (bounds["top"] + bounds["bottom"]) // 2
            ratio = float(args.get("distance_ratio") or 0.6)
            dx = int((bounds["right"] - bounds["left"]) * ratio / 2)
            dy = int((bounds["bottom"] - bounds["top"]) * ratio / 2)
            direction = args["direction"]
            if action == "scroll":  # scroll down = finger swipes up
                direction = {"up": "down", "down": "up",
                             "left": "right", "right": "left"}[direction]
            delta = {"up": (0, -dy), "down": (0, dy),
                     "left": (-dx, 0), "right": (dx, 0)}[direction]
            self._input("swipe", str(cx), str(cy), str(cx + delta[0]),
                        str(cy + delta[1]), str(duration))
        elif action in ("back", "home"):
            self._input("keyevent", _KEYCODES[action])
        elif action == "keyevent":
            code = args["key_code"]
            name = str(code).lower().removeprefix("keycode_")
            self._input("keyevent", _KEYCODES.get(name, str(code)))
        wait_ms = args.get("wait_idle_ms")
        if isinstance(wait_ms, int) and wait_ms > 0:
            self._sleep(min(wait_ms, 15000) / 1000)
        diff = None
        if args.get("return_diff", True):
            after, _pkg = self._capture(session)
            diff = diff_trees(before, after) if before is not None else None
        else:
            session.rev_id += 1
        return {**self._base(session), "idempotency_replayed": False,
                "input_source": "adb_input", "action": action,
                "target_ref": node["ref"] if node else None,
                "target_bounds": node["bounds"] if node else (
                    {"left": point[0], "top": point[1],
                     "right": point[0], "bottom": point[1]} if point else None),
                "redacted_echo": redacted, "before_rev_id": before_rev,
                "after_rev_id": session.rev_id, "diff": diff}

