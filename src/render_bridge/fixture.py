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


def load_fixture_doc(name: str = "base-dashboard",
                     path: str | Path | None = None) -> dict[str, Any]:
    """Return the raw fixture document ({fixture|package_name, root|tree, ...})."""
    p = Path(path) if path else FIXTURES.get(name)
    if p is None:
        raise KeyError(f"unknown fixture {name!r}; known: {sorted(FIXTURES)}")
    if p.is_dir() and (p / "render-fixture.json").is_file():
        p = p / "render-fixture.json"
    doc = json.loads(p.read_text(encoding="utf-8"))
    if "root" not in doc and not ("tree" in doc and "package_name" in doc):
        raise ValueError(f"fixture {p} has no root or package_name+tree")
    return doc


def fixture_session(name: str = "base-dashboard",
                    path: str | Path | None = None) -> StubRenderSession:
    """A contract-stub session over a fixture tree (sample data labeled)."""
    doc = load_fixture_doc(name, path)
    if "root" in doc:
        raw_tree = doc["root"]
        bounds = raw_tree.get("bounds") or {}
        width = int(bounds.get("right", 412)) or 412
        height = int(bounds.get("bottom", 915)) or 915
        label = str(doc.get("fixture", name))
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
        width=int(vp.get("width", 412)),
        height=int(vp.get("height", 915)),
        raw_tree=doc["tree"],
        label=str(doc["package_name"]),
        package_name=str(doc["package_name"]),
        activity=str(doc.get("activity", ".MainActivity")),
        seed_logs=doc.get("seed_logs"),
        transitions=doc.get("transitions"),
    )
