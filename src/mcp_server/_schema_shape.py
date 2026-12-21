"""Helpers that shape stub outputs to match spec/tools.schema.json."""

from __future__ import annotations

import copy
import hashlib
import json
import pathlib
from typing import Any

from render_bridge import StubRenderSession, load_fixture_doc
from render_bridge.fixture import FIXTURES
from render_bridge.logs import utc_now_rfc3339

NODE_ROLES = frozenset({
    "window", "container", "button", "text", "input", "checkbox", "switch",
    "radio", "image", "list", "list_item", "tab", "dialog", "webview",
    "canvas", "unknown",
})
_ROLE_FALLBACK = {"card": "container"}


def schema_tree_node(node: dict[str, Any]) -> dict[str, Any]:
    """Return a TreeNode-compliant copy (maps test_tag -> resource_id, clamps role)."""
    raw_role = str(node.get("role", "unknown"))
    role = raw_role if raw_role in NODE_ROLES else _ROLE_FALLBACK.get(raw_role, "unknown")
    return {
        "ref": node["ref"],
        "role": role,
        "resource_id": node.get("resource_id") or node.get("test_tag"),
        "text": node.get("text"),
        "content_desc": node.get("content_desc"),
        "hint": node.get("hint"),
        "class_name": node.get("class_name"),
        "bounds": copy.deepcopy(node["bounds"]),
        "state": copy.deepcopy(node["state"]),
        "children": [schema_tree_node(c) for c in (node.get("children") or [])],
    }


def schema_tree_diff(diff: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a TreeDiff-compliant copy with TreeNode-compliant added/changed nodes."""
    if diff is None:
        return None
    return {
        "screen_changed": bool(diff["screen_changed"]),
        "added": [
            {"parent_ref": item["parent_ref"], "node": schema_tree_node(item["node"])}
            for item in diff["added"]
        ],
        "removed": list(diff["removed"]),
        "changed": [
            {
                "ref": item["ref"],
                "changed_fields": list(item["changed_fields"]),
                "node": schema_tree_node(item["node"]),
            }
            for item in diff["changed"]
        ],
        "unchanged_count": int(diff["unchanged_count"]),
    }


def install_metadata(
    apk_path: str,
    session: StubRenderSession,
    sample_packages: tuple[str, ...],
    fixture_packages: tuple[str, ...],
) -> dict[str, Any]:
    """Compute spec-required InstallOutput metadata for sample or fixture sessions."""
    if apk_path in sample_packages:
        raw_bytes = json.dumps(session.root, sort_keys=True).encode("utf-8")
        return {
            "version_code": 0,
            "version_name": "0.1.0-stub",
            "apk_sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "abi_selected": "stub",
            "granted_permissions": [],
        }

    if apk_path in fixture_packages:
        path = FIXTURES[apk_path]
        doc = load_fixture_doc(apk_path)
    else:
        path = pathlib.Path(apk_path)
        if path.is_dir() and (path / "render-fixture.json").is_file():
            path = path / "render-fixture.json"
        doc = load_fixture_doc(path=path)

    raw_bytes = path.read_bytes()
    raw_vc = doc.get("version_code", 0)
    version_code = raw_vc if isinstance(raw_vc, int) and raw_vc >= 0 else 0
    return {
        "version_code": version_code,
        "version_name": str(doc.get("version_name", "fixture")),
        "apk_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "abi_selected": "fixture",
        "granted_permissions": [],
    }


def format_launch_output(
    base: dict[str, Any],
    session: StubRenderSession,
    report: dict[str, Any],
    include_tree: bool,
    duration_ms: int,
) -> dict[str, Any]:
    initial_tree = (
        {
            "rev_id": session.rev_id,
            "root_package": session.package_name,
            "root_activity": session.activity,
            "root": schema_tree_node(session.root),
        }
        if include_tree
        else None
    )
    return {
        **base,
        "idempotency_replayed": False,
        "package_name": session.package_name,
        "activity": session.activity,
        "pid": None,
        "launch_duration_ms": duration_ms,
        "capability_report": report,
        "initial_tree": initial_tree,
    }


def format_tree_output(
    base: dict[str, Any], session: StubRenderSession, root_node: dict[str, Any]
) -> dict[str, Any]:
    return {
        **base,
        "tree_source": "robolectric_shadow",
        "rev_id": session.rev_id,
        "base_rev_id": None,
        "format_returned": "full",
        "fallback_reason": None,
        "root_package": session.package_name,
        "root_activity": session.activity,
        "captured_at": utc_now_rfc3339(),
        "pruned_node_count": session.pruned_node_count,
        "truncated": False,
        "root": schema_tree_node(root_node),
        "diff": None,
    }


def format_act_output(
    base: dict[str, Any], out: dict[str, Any], return_diff: bool
) -> dict[str, Any]:
    return {
        **base,
        "idempotency_replayed": False,
        "input_source": "robolectric_dispatch",
        "action": out["action"],
        "target_ref": out["target_ref"],
        "target_bounds": out["target_bounds"],
        "redacted_echo": out["redacted_echo"],
        "before_rev_id": out["before_rev_id"],
        "after_rev_id": out["after_rev_id"],
        "diff": schema_tree_diff(out["diff"]) if return_diff else None,
    }


def format_snapshot_output(
    base: dict[str, Any], session: StubRenderSession, out: dict[str, Any]
) -> dict[str, Any]:
    return {
        **base,
        "idempotency_replayed": False,
        "snapshot_scope": out["snapshot_scope"],
        "name": out["name"],
        "created_at": utc_now_rfc3339(),
        "size_bytes": len(json.dumps(session.root).encode("utf-8")),
    }


def format_reset_output(
    base: dict[str, Any],
    *,
    reset_scope: str,
    target: str,
    snapshot_name: str | None,
    session_closed: bool,
    duration_ms: int,
    rev_id: int | None,
) -> dict[str, Any]:
    return {
        **base,
        "idempotency_replayed": False,
        "reset_scope": reset_scope,
        "target": target,
        "snapshot_name": snapshot_name,
        "session_closed": session_closed,
        "duration_ms": duration_ms,
        "rev_id": rev_id,
    }
