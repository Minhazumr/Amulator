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

from .logs import LogBuffer
from .selector import SelectorError, diff_trees, require_actionable, resolve
from .tree import REDACTED_TEXT, build_sample_raw_tree, normalize_tree

_SNAPSHOT_NAME = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


class StubRenderSession:
    """Sample-data session proving act/snapshot/reset/logs contract semantics."""

    def __init__(
        self,
        width: int = 412,
        height: int = 915,
        raw_tree: dict[str, Any] | None = None,
        label: str = "sample-notes",
        package_name: str | None = None,
        activity: str = ".MainActivity",
        seed_logs: list[dict[str, Any]] | None = None,
        transitions: list[dict[str, Any]] | None = None,
        max_logs: int = 1000,
    ):
        self.stub = True
        self.is_sample_data = True
        self.engine = "python-contract-stub"
        self.label = label
        self.package_name = package_name or label
        self.activity = activity
        self._raw_tree = copy.deepcopy(raw_tree) if raw_tree else None
        self._seed_logs = copy.deepcopy(seed_logs) if seed_logs else []
        self._transitions = copy.deepcopy(transitions) if transitions else []
        self._added_counter = 0
        self.rev_id = 0
        self.generation = 1  # bumped on hard reset (worker recycle analogue)
        self.env: dict[str, Any] = {"theme": "light", "locale": "en-US",
                                    "font_scale": 1.0}
        self._snapshots: dict[str, dict[str, Any]] = {}
        self.width, self.height = width, height
        self._width, self._height = width, height
        self._logs = LogBuffer(max_entries=max_logs)
        self.pruned_node_count = 0
        self.root = self._fresh_tree()
        self.rev_id = 1
        self._seed_initial_logs()

    def _seed_initial_logs(self) -> None:
        if self._seed_logs:
            for item in self._seed_logs:
                self.append_log(
                    str(item.get("level", "info")),
                    str(item.get("tag", "Fixture")),
                    str(item.get("message", "")),
                )
        else:
            self.append_log(
                "info",
                "StubRender",
                f"fixture session initialized ({self.label}; sample data, not real Android)",
            )

    def append_log(self, level: str, tag: str, message: str) -> dict[str, Any]:
        return self._logs.append(
            level, tag, message, package_name=self.package_name
        )

    def query_logs(self, **kwargs: Any) -> dict[str, Any]:
        return self._logs.query(**kwargs)

    def _fresh_tree(self) -> dict[str, Any]:
        raw = (copy.deepcopy(self._raw_tree) if self._raw_tree is not None
               else build_sample_raw_tree(width=self._width, height=self._height))
        root, pruned = normalize_tree(raw)
        assert root is not None
        self.pruned_node_count = pruned
        return root

    def _siblings_of(self, target: dict[str, Any]) -> list[dict[str, Any]]:
        stack = [self.root]
        while stack:
            parent = stack.pop()
            kids = parent.get("children") or []
            if any(k is target for k in kids):
                return kids
            stack.extend(kids)
        return [target]

    def tree(self) -> dict[str, Any]:
        return {"rev_id": self.rev_id, "mode": "render", "stub": True,
                "is_sample_data": True, "label": self.label,
                "root": copy.deepcopy(self.root)}

    def act(self, action: str, selector: dict[str, Any] | None = None,
            text: str | None = None) -> dict[str, Any]:
        """Resolve selector, validate actionability, mutate sample state.

        Selector may be omitted only for no-target actions
        (back/home/keyevent/wait_idle), mirroring the Rust engine.
        """
        before = copy.deepcopy(self.root)
        before_rev = self.rev_id
        if selector is None:
            if action not in ("back", "home", "keyevent", "wait_idle"):
                raise SelectorError(
                    "INVALID_ARGUMENT", f"act {action} requires `selector`.",
                    "Pass a semantic selector (preferred) or coords.")
            self.rev_id += 1
            self.append_log("info", "StubAct", f"act {action} rev {before_rev}->{self.rev_id}")
            return {
                "ok": True, "stub": True, "is_sample_data": True,
                "action": action, "target_ref": None,
                "target_test_tag": None, "target_bounds": None,
                "redacted_echo": False,
                "before_rev_id": before_rev, "after_rev_id": self.rev_id,
                "diff": diff_trees(before, self.root),
            }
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
            if node.get("role") == "tab":
                # Selecting a tab deselects sibling tabs (fixture contract;
                # real worker gets this from Compose semantics state).
                for sib in self._siblings_of(node):
                    if sib.get("role") == "tab":
                        sib.setdefault("state", {})["selected"] = sib is node
            if node.get("role") in ("checkbox", "switch", "toggle"):
                state = node["state"]
                state["checked"] = not state.get("checked", False)
        elif action in ("scroll", "swipe", "back", "home", "keyevent",
                        "wait_idle"):
            pass  # sample tree has no scroll offset / nav stack to mutate
        else:
            raise SelectorError("INVALID_ARGUMENT", f"Unknown action {action!r}.",
                                "Use tap|long_press|double_tap|type|clear|"
                                "scroll|swipe|back|home|keyevent|wait_idle.")
        self._apply_transitions(action, node)
        self.rev_id += 1
        self.append_log("info", "StubAct", f"act {action} rev {before_rev}->{self.rev_id}")
        return {
            "ok": True, "stub": True, "is_sample_data": True,
            "action": action, "target_ref": node["ref"],
            "target_test_tag": node.get("test_tag"),
            "target_bounds": copy.deepcopy(node["bounds"]),
            "redacted_echo": redacted_echo,
            "before_rev_id": before_rev, "after_rev_id": self.rev_id,
            "diff": diff_trees(before, self.root),
        }

    def _find_by_rid(self, rid: str) -> dict[str, Any] | None:
        stack = [self.root]
        while stack:
            cur = stack.pop(0)
            if cur.get("resource_id") == rid or cur.get("test_tag") == rid:
                return cur
            stack.extend(cur.get("children") or [])
        return None

    def _apply_transitions(self, action: str, target: dict[str, Any]) -> None:
        rid = target.get("resource_id") or target.get("test_tag")
        if not rid or not self._transitions:
            return
        for tr in self._transitions:
            if tr.get("action") != action or tr.get("resource_id") != rid:
                continue
            for node_id, new_text in (tr.get("set_text") or {}).items():
                found = self._find_by_rid(node_id)
                if found is not None:
                    found["text"] = new_text
            add = tr.get("add_child")
            if isinstance(add, dict) and isinstance(add.get("node"), dict):
                self._added_counter += 1
                raw_child = copy.deepcopy(add["node"])
                base_rid = raw_child.get("resource_id")
                if isinstance(base_rid, str):
                    raw_child["resource_id"] = f"{base_rid}_{self._added_counter}"
                child_norm, _ = normalize_tree(raw_child)
                parent_id = add.get("parent_resource_id")
                parent = self._find_by_rid(parent_id) if isinstance(parent_id, str) else None
                if child_norm is not None and parent is not None:
                    parent.setdefault("children", []).append(child_norm)
            log_spec = tr.get("log")
            if isinstance(log_spec, dict):
                self.append_log(
                    str(log_spec.get("level", "info")),
                    str(log_spec.get("tag", "Fixture")),
                    str(log_spec.get("message", "")),
                )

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
        self.append_log("info", "StubSnapshot", f"snapshot {name!r} saved rev={self.rev_id}")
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
        self.append_log("info", "StubReset", f"reset target={target} rev->{self.rev_id}")
        return {"ok": True, "stub": True, "target": target,
                "snapshot_name": snapshot_name, "rev_id": self.rev_id,
                "generation": self.generation}
