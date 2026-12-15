"""Load transcribed tree fixtures (e.g. BASE dashboard) into a session.

Honesty: a fixture is hand-transcribed from a Roborazzi screenshot, not a
captured semantics tree and not live Android. It exists so selector/act/
diff contract work can run against a realistic screen shape before the
Robolectric worker (M1-M3) can produce the real tree.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .session import StubRenderSession

_REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = {
    "base-dashboard": _REPO_ROOT / "fixtures" / "base" / "dashboard.tree.json",
}


def load_fixture_doc(name: str = "base-dashboard",
                     path: str | Path | None = None) -> dict[str, Any]:
    """Return the raw fixture document ({fixture, provenance, root, ...})."""
    p = Path(path) if path else FIXTURES.get(name)
    if p is None:
        raise KeyError(f"unknown fixture {name!r}; known: {sorted(FIXTURES)}")
    doc = json.loads(p.read_text(encoding="utf-8"))
    if "root" not in doc:
        raise ValueError(f"fixture {p} has no root tree")
    return doc


def fixture_session(name: str = "base-dashboard",
                    path: str | Path | None = None) -> StubRenderSession:
    """A contract-stub session over the fixture tree (sample data labeled)."""
    doc = load_fixture_doc(name, path)
    return StubRenderSession(raw_tree=doc["root"],
                             label=str(doc.get("fixture", name)))
