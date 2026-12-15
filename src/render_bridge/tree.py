"""Canonical semantic UI tree normalization, pruning, and password redaction."""

from __future__ import annotations

import hashlib
from typing import Any


REDACTED_TEXT = "[REDACTED]"
DEFAULT_MAX_TEXT_LEN = 200

_INTERACTIVE_STATE_KEYS = (
    "clickable",
    "editable",
    "scrollable",
    "checked",
    "selected",
    "focused",
    "password",
)


def stable_ref(
    role: str,
    resource_id: str | None = None,
    test_tag: str | None = None,
    sibling_index: int = 0,
    path: str = "",
) -> str:
    """Compute a deterministic `n_<6hex>` node ref."""
    identity = test_tag or resource_id or path or "node"
    raw = f"{identity}|{role}|{sibling_index}".encode("utf-8")
    digest = hashlib.sha1(raw).hexdigest()[:6]
    return f"n_{digest}"


def _default_state(raw_state: dict[str, Any] | None) -> dict[str, bool]:
    src = raw_state or {}
    return {
        "visible": bool(src.get("visible", True)),
        "enabled": bool(src.get("enabled", True)),
        "clickable": bool(src.get("clickable", False)),
        "editable": bool(src.get("editable", False)),
        "scrollable": bool(src.get("scrollable", False)),
        "checked": bool(src.get("checked", False)),
        "selected": bool(src.get("selected", False)),
        "focused": bool(src.get("focused", False)),
        "password": bool(src.get("password", False)),
    }


def _has_zero_area(bounds: dict[str, int]) -> bool:
    return bounds["right"] <= bounds["left"] or bounds["bottom"] <= bounds["top"]


def _is_decorative_container(node: dict[str, Any]) -> bool:
    if node["role"] != "container":
        return False
    if any(node.get(k) for k in ("resource_id", "test_tag", "text", "content_desc", "hint")):
        return False
    state = node["state"]
    return not any(state[k] for k in _INTERACTIVE_STATE_KEYS)


def _normalize_node(
    raw: dict[str, Any],
    path: str,
    sibling_index: int,
    max_text_len: int,
    stats: dict[str, int],
) -> list[dict[str, Any]]:
    bounds_raw = raw.get("bounds") or {"left": 0, "top": 0, "right": 0, "bottom": 0}
    bounds = {
        "left": max(0, int(bounds_raw["left"])),
        "top": max(0, int(bounds_raw["top"])),
        "right": max(0, int(bounds_raw["right"])),
        "bottom": max(0, int(bounds_raw["bottom"])),
    }
    state = _default_state(raw.get("state"))

    if not state["visible"] or _has_zero_area(bounds):
        stats["pruned"] += 1
        return []

    role = str(raw.get("role", "unknown"))
    resource_id = raw.get("resource_id")
    test_tag = raw.get("test_tag")
    content_desc = raw.get("content_desc")
    hint = raw.get("hint")
    class_name = raw.get("class_name")
    text = raw.get("text")

    if state["password"]:
        text = REDACTED_TEXT
    elif isinstance(text, str) and len(text) > max_text_len:
        text = text[:max_text_len]

    node_path = f"{path}/{role}[{sibling_index}]"
    norm_children: list[dict[str, Any]] = []
    for idx, child in enumerate(raw.get("children") or []):
        norm_children.extend(_normalize_node(child, node_path, idx, max_text_len, stats))

    node = {
        "ref": raw.get("ref") or stable_ref(role, resource_id, test_tag, sibling_index, node_path),
        "role": role,
        "resource_id": resource_id,
        "test_tag": test_tag,
        "text": text,
        "content_desc": content_desc,
        "hint": hint,
        "class_name": class_name,
        "bounds": bounds,
        "state": state,
        "children": norm_children,
    }

    if _is_decorative_container(node):
        stats["pruned"] += 1
        return norm_children

    return [node]


def normalize_tree(
    raw_root: dict[str, Any],
    max_text_len: int = DEFAULT_MAX_TEXT_LEN,
) -> tuple[dict[str, Any] | None, int]:
    """Normalize, prune invisible/zero-area/decorative nodes, and redact passwords."""
    stats = {"pruned": 0}
    nodes = _normalize_node(raw_root, "root", 0, max_text_len, stats)
    if not nodes:
        return None, stats["pruned"]
    return nodes[0], stats["pruned"]


def build_sample_raw_tree(width: int = 412, height: int = 915) -> dict[str, Any]:
    """Return a synthetic Phase 0 sample screen tree (labeled as sample data)."""
    return {
        "role": "window",
        "resource_id": "sample_root_window",
        "text": None,
        "content_desc": "Sample Note List (Phase 0 stub)",
        "class_name": "androidx.compose.ui.platform.AndroidComposeView",
        "bounds": {"left": 0, "top": 0, "right": width, "bottom": height},
        "state": {"visible": True, "enabled": True},
        "children": [
            {
                "role": "container",
                "bounds": {"left": 0, "top": 0, "right": width, "bottom": height},
                "state": {"visible": True, "enabled": True},
                "children": [
                    {
                        "role": "text",
                        "resource_id": "header_title",
                        "text": "Sample Notes (Stub)",
                        "class_name": "android.widget.TextView",
                        "bounds": {"left": 24, "top": 48, "right": width - 24, "bottom": 104},
                        "state": {"visible": True, "enabled": True},
                        "children": [],
                    },
                    {
                        "role": "input",
                        "resource_id": "pin_input",
                        "text": "super-secret-pin-1234",
                        "content_desc": "PIN entry",
                        "hint": "Enter PIN",
                        "class_name": "android.widget.EditText",
                        "bounds": {"left": 24, "top": 128, "right": width - 24, "bottom": 196},
                        "state": {
                            "visible": True,
                            "enabled": True,
                            "clickable": True,
                            "editable": True,
                            "focused": True,
                            "password": True,
                        },
                        "children": [],
                    },
                    {
                        "role": "button",
                        "resource_id": "new_note_btn",
                        "text": "New Sample Note",
                        "class_name": "android.widget.Button",
                        "bounds": {"left": 24, "top": 220, "right": 240, "bottom": 284},
                        "state": {"visible": True, "enabled": True, "clickable": True},
                        "children": [],
                    },
                    {
                        "role": "text",
                        "resource_id": "hidden_debug_label",
                        "text": "Should be pruned",
                        "bounds": {"left": 0, "top": 0, "right": 0, "bottom": 0},
                        "state": {"visible": True, "enabled": True},
                        "children": [],
                    },
                ],
            }
        ],
    }
