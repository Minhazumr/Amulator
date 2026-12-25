"""Semantic selector resolution + structural tree diff (contract layer).

Implements the Selector semantics of spec/MCP-API.md section 5.4 over an
already-normalized canonical tree (see tree.py), so the future JVM worker
and this Python stub share one tested contract. No Android is executed.
"""

from __future__ import annotations

import copy
import re
import uuid
from typing import Any

Node = dict[str, Any]

ERROR_CATEGORIES = {
    "INVALID_ARGUMENT": "validation",
    "IDEMPOTENCY_CONFLICT": "validation",
    "SESSION_NOT_FOUND": "session",
    "SESSION_EXPIRED": "session",
    "SESSION_BUSY": "session",
    "CAPABILITY_UNSUPPORTED": "capability",
    "NO_HARDWARE_VIRT": "capability",
    "NO_ADB_DEVICE": "capability",
    "DEVICE_UNAUTHORIZED": "capability",
    "DEVICE_OFFLINE": "target",
    "RAM_GATE_BLOCKED": "capability",
    "ABI_MISMATCH": "target",
    "APK_INVALID": "validation",
    "INSTALL_FAILED": "target",
    "LAUNCH_FAILED": "target",
    "APP_CRASHED": "target",
    "ELEMENT_NOT_FOUND": "selector",
    "AMBIGUOUS_SELECTOR": "selector",
    "ELEMENT_NOT_ACTIONABLE": "selector",
    "SNAPSHOT_NOT_FOUND": "target",
    "SNAPSHOT_EXISTS": "validation",
    "ASSERTION_FAILED": "target",
    "TIMEOUT": "timeout",
    "PATH_TRAVERSAL_BLOCKED": "security",
    "SECURITY_POLICY_DENIED": "security",
    "INTERNAL_ERROR": "internal",
}
_RETRYABLE_CODES = frozenset({
    "SESSION_BUSY",
    "NO_ADB_DEVICE",
    "DEVICE_UNAUTHORIZED",
    "DEVICE_OFFLINE",
    "RAM_GATE_BLOCKED",
    "LAUNCH_FAILED",
    "APP_CRASHED",
    "ELEMENT_NOT_FOUND",
    "ELEMENT_NOT_ACTIONABLE",
    "TIMEOUT",
    "INTERNAL_ERROR",
})


class SelectorError(Exception):
    """Structured error matching spec/tools.schema.json StructuredError fields."""

    def __init__(self, code: str, message: str, hint: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.category = ERROR_CATEGORIES.get(code, "selector")
        self.retryable = code in _RETRYABLE_CODES
        self.mode = details.pop("mode", "render")
        cap_gap = details.pop("capability_gap", None)
        if code == "CAPABILITY_UNSUPPORTED" and cap_gap is None:
            cap_gap = "stub_unimplemented"
        self.capability_gap = cap_gap
        self.audit_id = details.pop("audit_id", None) or f"aud_{uuid.uuid4().hex[:16]}"
        self.message = message
        self.hint = hint
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "code": self.code,
            "category": self.category,
            "retryable": self.retryable,
            "mode": self.mode,
            "capability_gap": self.capability_gap,
            "message": self.message,
            "hint": self.hint,
            "audit_id": self.audit_id,
        }
        if self.details:
            out["details"] = dict(self.details)
        return out


def flatten(root: Node) -> list[Node]:
    out = [root]
    for child in root.get("children") or []:
        out.extend(flatten(child))
    return out


_MATCH_MODES = ("exact", "contains", "regex")


def _validate_text_selector(sel: dict[str, Any]) -> None:
    """Fail fast (structured) on a bad match mode / invalid regex.

    AM-03: an invalid pattern (e.g. "[") used to crash resolve() with a
    raw re.error, and an unknown mode silently fell back to exact. Both
    are caller errors -> INVALID_ARGUMENT, checked before scanning so a
    tree with no text nodes cannot mask them as ELEMENT_NOT_FOUND.
    """
    for field, mode_field in (("text", "text_match"),
                              ("content_desc", "content_desc_match")):
        if field not in sel:
            continue
        wanted, mode = sel[field], sel.get(mode_field, "exact")
        if not isinstance(wanted, str):
            raise SelectorError(
                "INVALID_ARGUMENT", f"Selector `{field}` must be a string.",
                f"Pass a string for `{field}` (see Selector schema).")
        if mode not in _MATCH_MODES:
            raise SelectorError(
                "INVALID_ARGUMENT", f"Unknown {mode_field} {mode!r}.",
                "Use exact|contains|regex.")
        if mode == "regex":
            try:
                re.compile(wanted)
            except re.error as exc:
                raise SelectorError(
                    "INVALID_ARGUMENT",
                    f"Invalid regex in selector `{field}`: {exc}.",
                    "Fix the pattern, or use exact|contains matching.",
                ) from exc


def _text_match(value: str | None, wanted: str, mode: str) -> bool:
    if value is None:
        return False
    if mode == "contains":
        return wanted in value
    if mode == "regex":
        # Pattern pre-validated by _validate_text_selector in find_all.
        return re.search(wanted, value) is not None
    return value == wanted


def _matches(node: Node, sel: dict[str, Any]) -> bool:
    if "node_ref" in sel and node.get("ref") != sel["node_ref"]:
        return False
    if "resource_id" in sel:
        rid = node.get("resource_id") or node.get("test_tag") or ""
        # Accept short ("login_btn") and full ("pkg:id/login_btn") forms.
        if rid != sel["resource_id"] and rid.rsplit("/", 1)[-1] != sel["resource_id"]:
            return False
    if "test_tag" in sel and node.get("test_tag") != sel["test_tag"]:
        return False
    if "text" in sel and not _text_match(
        node.get("text"), sel["text"], sel.get("text_match", "exact")
    ):
        return False
    if "content_desc" in sel and not _text_match(
        node.get("content_desc"), sel["content_desc"],
        sel.get("content_desc_match", "exact"),
    ):
        return False
    if "role" in sel and node.get("role") != sel["role"]:
        return False
    if "class_name" in sel and node.get("class_name") != sel["class_name"]:
        return False
    state = node.get("state") or {}
    if sel.get("must_be_visible", True) and not state.get("visible", True):
        return False
    if sel.get("must_be_enabled", False) and not state.get("enabled", True):
        return False
    return True


def find_all(root: Node, selector: dict[str, Any]) -> list[Node]:
    """All nodes matching `selector` (honoring nested `within`)."""
    if not isinstance(selector, dict) or not selector:
        raise SelectorError("INVALID_ARGUMENT", "Empty selector.",
                            "Provide at least one selector field.")
    _validate_text_selector(selector)
    scope = root
    if "within" in selector:
        scope = resolve(root, selector["within"])
        candidates = flatten(scope)[1:]  # descendants only, not the scope itself
    else:
        candidates = flatten(scope)
    return [n for n in candidates if _matches(n, selector)]


def resolve(root: Node, selector: dict[str, Any]) -> Node:
    """Resolve to exactly one node or raise a structured SelectorError."""
    index = selector.get("index") if isinstance(selector, dict) else None
    if index is not None and (not isinstance(index, int)
                              or isinstance(index, bool)):
        raise SelectorError(
            "INVALID_ARGUMENT", "Selector `index` must be an integer.",
            "Pass a 0-based integer index, or narrow the selector.")
    matches = find_all(root, selector)
    if not matches:
        raise SelectorError(
            "ELEMENT_NOT_FOUND", "Selector matched 0 nodes.",
            "Re-read the tree (refs may be stale after an action) and retry.",
            match_count=0,
        )
    if index is not None:
        if not 0 <= index < len(matches):
            raise SelectorError(
                "ELEMENT_NOT_FOUND",
                f"Selector index {index} out of range ({len(matches)} matches).",
                "Use an index within the match count, or narrow the selector.",
                match_count=len(matches),
            )
        return matches[index]
    if len(matches) > 1:
        raise SelectorError(
            "AMBIGUOUS_SELECTOR",
            f"Selector matched {len(matches)} nodes without an index.",
            "Add `index`, a `within` ancestor, or a more specific field.",
            match_count=len(matches),
            sample_refs=[n.get("ref") for n in matches[:5]],
        )
    return matches[0]


def require_actionable(node: Node, action: str) -> None:
    """Fail fast when `action` cannot apply to `node` (spec 5.4)."""
    state = node.get("state") or {}
    bounds = node.get("bounds") or {}
    zero_area = (bounds.get("right", 0) <= bounds.get("left", 0)
                 or bounds.get("bottom", 0) <= bounds.get("top", 0))
    problem = None
    if not state.get("visible", True) or zero_area:
        problem = "node is not visible / has zero area"
    elif action in ("tap", "long_press", "double_tap") and not state.get("enabled", True):
        problem = "node is disabled"
    elif action in ("tap", "long_press", "double_tap") and not state.get("clickable", False):
        # AM-03: spec 5.4 ELEMENT_NOT_ACTIONABLE covers not-clickable;
        # enabled alone let taps land on plain text/container nodes.
        problem = "node is not clickable"
    elif action in ("type", "clear") and not state.get("editable", False):
        problem = "node is not editable"
    elif action in ("scroll", "swipe") and not state.get("scrollable", False):
        problem = "node is not scrollable"
    if problem:
        raise SelectorError(
            "ELEMENT_NOT_ACTIONABLE", f"Cannot {action}: {problem}.",
            "Pick an actionable node, or escalate the flow to emulator/device.",
            ref=node.get("ref"),
        )


_DIFF_FIELDS = ("role", "resource_id", "test_tag", "text", "content_desc",
                "hint", "class_name", "bounds", "state")


def _index_by_ref(root: Node) -> dict[str, tuple[str | None, Node]]:
    out: dict[str, tuple[str | None, Node]] = {}

    def walk(node: Node, parent_ref: str | None) -> None:
        out[node["ref"]] = (parent_ref, node)
        for child in node.get("children") or []:
            walk(child, node["ref"])

    walk(root, None)
    return out


def diff_trees(old: Node, new: Node, screen_changed: bool = False) -> dict[str, Any]:
    """Structural diff by stable ref (spec TreeDiff shape)."""
    old_idx, new_idx = _index_by_ref(old), _index_by_ref(new)
    added, changed, unchanged = [], [], 0
    for ref, (parent_ref, node) in new_idx.items():
        if ref not in old_idx:
            added.append({"parent_ref": parent_ref,
                          "node": copy.deepcopy({**node, "children": []})})
            continue
        prev = old_idx[ref][1]
        fields = [f for f in _DIFF_FIELDS if prev.get(f) != node.get(f)]
        # state sub-fields are reported dotted, e.g. "state.enabled".
        if "state" in fields:
            fields.remove("state")
            fields += [f"state.{k}" for k in (node.get("state") or {})
                       if (prev.get("state") or {}).get(k) != node["state"][k]]
        if fields:
            changed.append({"ref": ref, "changed_fields": fields,
                            "node": copy.deepcopy({**node, "children": []})})
        else:
            unchanged += 1
    removed = [ref for ref in old_idx if ref not in new_idx]
    return {
        "screen_changed": screen_changed,
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged_count": unchanged,
    }
