"""In-memory render-session stub: act-by-selector, snapshot/reset contract.

Honesty notice: this simulates the *contract* (rev_id monotonicity, diff
return, password redaction, snapshot restore) over the synthetic sample
tree. It executes no Android/Compose code. The real worker implements the
same semantics against Robolectric; snapshot there is a checkpoint of
fixture+env+DB-dump+nav state, never a serialized JVM heap (see
docs/RENDER-SPIKE-PLAN.md section 7).
"""

from __future__ import annotations

import copy
import re
from typing import Any

from .selector import SelectorError, diff_trees, require_actionable, resolve
from .tree import REDACTED_TEXT, build_sample_raw_tree, normalize_tree

_SNAPSHOT_NAME = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


class StubRenderSession:
    """Sample-data session proving act/snapshot/reset contract semantics."""

    def __init__(self, width: int = 412, height: int = 915):
        self.stub = True
        self.is_sample_data = True
        self.engine = "python-contract-stub"
        self.rev_id = 0
        self.generation = 1  # bumped on hard reset (worker recycle analogue)
        self.env: dict[str, Any] = {"theme": "light", "locale": "en-US",
                                    "font_scale": 1.0}
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._width, self._height = width, height
        self.root = self._fresh_tree()
        self.rev_id = 1

    def _fresh_tree(self) -> dict[str, Any]:
        root, _ = normalize_tree(
            build_sample_raw_tree(width=self._width, height=self._height))
        assert root is not None
        return root

    def tree(self) -> dict[str, Any]:
        return {"rev_id": self.rev_id, "mode": "render", "stub": True,
                "is_sample_data": True, "root": copy.deepcopy(self.root)}

    def act(self, action: str, selector: dict[str, Any],
            text: str | None = None) -> dict[str, Any]:
        """Resolve selector, validate actionability, mutate sample state."""
        before = copy.deepcopy(self.root)
        before_rev = self.rev_id
        node = resolve(self.root, selector)
        require_actionable(node, action)
        redacted_echo = False
        if action in ("type", "clear"):
            if action == "type" and text is None:
                raise SelectorError("INVALID_ARGUMENT",
                                    "act type requires `text`.",
                                    "Pass the text to type.")
            redacted_echo = bool((node.get("state") or {}).get("password"))
            node["text"] = (REDACTED_TEXT if redacted_echo
                            else (text or "") if action == "type" else "")
            node.setdefault("state", {})["focused"] = True
        elif action in ("tap", "long_press", "double_tap"):
            node.setdefault("state", {})["focused"] = True
            if node.get("role") in ("checkbox", "switch", "toggle"):
                state = node["state"]
                state["checked"] = not state.get("checked", False)
        elif action in ("scroll", "swipe", "back", "wait_idle"):
            pass  # sample tree has no scroll offset / nav stack to mutate
        else:
            raise SelectorError("INVALID_ARGUMENT", f"Unknown action {action!r}.",
                                "Use tap|long_press|double_tap|type|clear|"
                                "scroll|swipe|back|wait_idle.")
        self.rev_id += 1
        return {
            "ok": True, "stub": True, "is_sample_data": True,
            "action": action, "target_ref": node["ref"],
            "target_bounds": copy.deepcopy(node["bounds"]),
            "redacted_echo": redacted_echo,
            "before_rev_id": before_rev, "after_rev_id": self.rev_id,
            "diff": diff_trees(before, self.root),
        }

    def snapshot(self, name: str, overwrite: bool = False) -> dict[str, Any]:
        if not _SNAPSHOT_NAME.match(name):
            raise SelectorError("INVALID_ARGUMENT", f"Bad snapshot name {name!r}.",
                                "Use ^[a-zA-Z0-9._-]{1,64}$.")
        if name in self._snapshots and not overwrite:
            raise SelectorError("SNAPSHOT_EXISTS", f"Snapshot {name!r} exists.",
                                "Pass overwrite=true or pick another name.")
        self._snapshots[name] = {
            "root": copy.deepcopy(self.root),
            "env": copy.deepcopy(self.env),
            "rev_id": self.rev_id,
        }
        return {"ok": True, "stub": True, "name": name,
                "snapshot_scope": "jvm_memory", "rev_id": self.rev_id}

    def reset(self, target: str, snapshot_name: str | None = None) -> dict[str, Any]:
        if target == "snapshot":
            snap = self._snapshots.get(snapshot_name or "")
            if snap is None:
                raise SelectorError(
                    "SNAPSHOT_NOT_FOUND", f"No snapshot {snapshot_name!r}.",
                    "List/take a snapshot first, or reset to clean_boot.")
            self.root = copy.deepcopy(snap["root"])
            self.env = copy.deepcopy(snap["env"])
        elif target in ("clean_boot", "app_data"):
            self.root = self._fresh_tree()
            if target == "clean_boot":
                self.generation += 1  # hard reset: worker recycled
                self._snapshots.clear()
        else:
            raise SelectorError("INVALID_ARGUMENT", f"Unknown reset target {target!r}.",
                                "Use snapshot|clean_boot|app_data.")
        self.rev_id += 1  # rev never goes backwards, even across restore
        return {"ok": True, "stub": True, "target": target,
                "snapshot_name": snapshot_name, "rev_id": self.rev_id,
                "generation": self.generation}
