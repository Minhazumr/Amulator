"""Render bridge Phase 0 walking-slice stub (Python stdlib only).

Honesty notice: This is a Phase 0 Python stub emitting synthetic sample data,
not a live Robolectric JVM or Android runtime.
"""

from .screenshot import render_stub_png
from .spike import render_phase0_spike
from .tree import build_sample_raw_tree, normalize_tree, stable_ref

__all__ = [
    "build_sample_raw_tree",
    "normalize_tree",
    "render_phase0_spike",
    "render_stub_png",
    "stable_ref",
]
