"""Load transcribed or declarative tree fixtures into a contract session.

Honesty: a fixture is hand-transcribed or declarative sample data, not a
captured live Android semantics tree. It exists so selector/act/diff/logs/
assert contract work can run against realistic screen shapes before the
Robolectric worker (M1-M3) can produce real trees.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .session import StubRenderSession

_REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = {
    "base-dashboard": _REPO_ROOT / "fixtures" / "base" / "dashboard.tree.json",
    "render-app": _REPO_ROOT / "fixtures" / "render-app" / "render-fixture.json",
}


def _bad(p: Path, field: str, want: str) -> ValueError:
    return ValueError(f"fixture {p}: {field} must be {want}")


def _require_dict(value: Any, p: Path, field: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not value:
        raise _bad(p, field, "a non-empty object")
    return value


def _require_name(value: Any, p: Path, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _bad(p, field, "a non-empty string")
    return value


def _dim(value: Any, p: Path, field: str, default: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise _bad(p, field, "a number")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise _bad(p, field, "a number") from None
    return number if number > 0 else default


def _validate_bounds(value: Any, p: Path, field: str) -> dict[str, int]:
    bounds = _require_dict(value, p, field)
    parsed: dict[str, int] = {}
    for key in ("left", "top", "right", "bottom"):
        if key not in bounds or bounds[key] is None:
            raise _bad(p, f"{field}.{key}", "a number")
        parsed[key] = _dim(bounds[key], p, f"{field}.{key}", 0)
        # _dim returns the default for non-positive values; bounds
        # coordinates may legitimately be 0, so re-parse strictly.
        try:
            parsed[key] = int(bounds[key])
        except (TypeError, ValueError):
            raise _bad(p, f"{field}.{key}", "a number") from None
        if isinstance(bounds[key], bool):
            raise _bad(p, f"{field}.{key}", "a number")
    return parsed


def _validate_node(node: Any, p: Path, field: str,
                   top: bool = False) -> dict[str, Any]:
    node = _require_dict(node, p, field)
    if top and "bounds" not in node:
        raise _bad(p, f"{field}.bounds", "present")
    if "bounds" in node:
        bounds = _validate_bounds(node["bounds"], p, f"{field}.bounds")
        if top and (bounds["right"] <= bounds["left"]
                    or bounds["bottom"] <= bounds["top"]):
            raise _bad(p, f"{field}.bounds", "a non-zero area")
    if "state" in node and node["state"] is not None:
        if not isinstance(node["state"], dict):
            raise _bad(p, f"{field}.state", "an object")
    children = node.get("children")
    if children is not None:
        if not isinstance(children, list):
            raise _bad(p, f"{field}.children", "a list")
        for idx, child in enumerate(children):
            _validate_node(child, p, f"{field}.children[{idx}]")
    return node


def _validate_doc(doc: Any, p: Path) -> dict[str, Any]:
    if not isinstance(doc, dict) or not doc:
        raise _bad(p, "document", "a non-empty object")
    if "package_name" in doc:
        _require_name(doc["package_name"], p, "package_name")
    if "viewport" in doc:
        vp = _require_dict(doc["viewport"], p, "viewport")
        _dim(vp.get("width"), p, "viewport.width", 412)
        _dim(vp.get("height"), p, "viewport.height", 915)
    for field in ("fixture", "activity"):
        if field in doc:
            _require_name(doc[field], p, field)
    for field in ("seed_logs", "transitions"):
        value = doc.get(field)
        if value is not None and (
            not isinstance(value, list)
            or any(not isinstance(item, dict) for item in value)
        ):
            raise _bad(p, field, "a list of objects")
    if "root" in doc:
        _validate_node(doc["root"], p, "root", top=True)
    if "tree" in doc:
        _validate_node(doc["tree"], p, "tree", top=True)
    if "root" not in doc and not ("tree" in doc and "package_name" in doc):
        raise ValueError(f"fixture {p} has no root or package_name+tree")
    return doc


def load_fixture_doc(name: str = "base-dashboard",
                     path: str | Path | None = None) -> dict[str, Any]:
    """Return the raw fixture document ({fixture|package_name, root|tree, ...})."""
    p = Path(path) if path else FIXTURES.get(name)
    if p is None:
        raise KeyError(f"unknown fixture {name!r}; known: {sorted(FIXTURES)}")
    if p.is_dir() and (p / "render-fixture.json").is_file():
        p = p / "render-fixture.json"
    doc = json.loads(p.read_text(encoding="utf-8"))
    return _validate_doc(doc, p)


def fixture_session(name: str = "base-dashboard",
                    path: str | Path | None = None) -> StubRenderSession:
    """A contract-stub session over a fixture tree (sample data labeled)."""
    doc = load_fixture_doc(name, path)
    p = Path(path) if path else FIXTURES[name]
    if "root" in doc:
        raw_tree = doc["root"]
        bounds = raw_tree.get("bounds") or {}
        width = _dim(bounds.get("right"), p, "root.bounds.right", 412)
        height = _dim(bounds.get("bottom"), p, "root.bounds.bottom", 915)
        label = doc.get("fixture", name)
        safe_name = re.sub(r"[^a-zA-Z0-9]", "_", label)
        return StubRenderSession(
            width=width,
            height=height,
            raw_tree=raw_tree,
            label=label,
            package_name=f"fixture.{safe_name}",
        )
    vp = doc.get("viewport") or {}
    return StubRenderSession(
        width=_dim(vp.get("width"), p, "viewport.width", 412),
        height=_dim(vp.get("height"), p, "viewport.height", 915),
        raw_tree=doc["tree"],
        label=doc["package_name"],
        package_name=doc["package_name"],
        activity=doc.get("activity", ".MainActivity"),
        seed_logs=doc.get("seed_logs"),
        transitions=doc.get("transitions"),
    )
