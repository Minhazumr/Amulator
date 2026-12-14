"""Phase 0 walking-slice stub for render_bridge."""

from __future__ import annotations

from typing import Any

from .screenshot import render_stub_png
from .tree import build_sample_raw_tree, normalize_tree


def render_phase0_spike(width: int = 412, height: int = 915) -> dict[str, Any]:
    """Run the Phase 0 render-bridge stub returning sample tree + 1:1 PNG stub."""
    raw = build_sample_raw_tree(width=width, height=height)
    root, pruned_count = normalize_tree(raw)
    if root is None:
        raise RuntimeError("Sample root tree unexpectedly pruned")

    bounds = root["bounds"]
    root_w = bounds["right"] - bounds["left"]
    root_h = bounds["bottom"] - bounds["top"]
    screenshot = render_stub_png(root_w, root_h)

    return {
        "ok": True,
        "stub": True,
        "is_sample_data": True,
        "mode": "render",
        "mode_fidelity": "software_layout_approx",
        "engine": "python-phase0-stub",
        "note": "Phase 0 stub: synthetic sample data only; not real Robolectric/Android.",
        "screen_id": "sample_note_list",
        "persona": "typical",
        "rev_id": 1,
        "pruned_node_count": pruned_count,
        "root": root,
        "screenshot": screenshot,
    }
