"""Render bridge Phase 0 walking-slice stub (Python stdlib only).

Honesty notice: This is a Phase 0 Python stub emitting synthetic sample data,
not a live Robolectric JVM or Android runtime. Per ADR-001 these modules are
the reference contract to port into the Rust core / JVM sidecar.
"""

from .fixture import fixture_session, load_fixture_doc
from .intake import classify_archive, classify_path
from .protocol import FrameDecoder, FrameError, encode_frame, make_request
from .screenshot import render_stub_png
from .selector import SelectorError, diff_trees, find_all, resolve
from .session import StubRenderSession
from .spike import render_phase0_spike
from .tree import build_sample_raw_tree, normalize_tree, stable_ref

__all__ = [
    "FrameDecoder",
    "FrameError",
    "SelectorError",
    "StubRenderSession",
    "build_sample_raw_tree",
    "classify_archive",
    "classify_path",
    "diff_trees",
    "encode_frame",
    "fixture_session",
    "find_all",
    "load_fixture_doc",
    "make_request",
    "normalize_tree",
    "render_phase0_spike",
    "render_stub_png",
    "resolve",
    "stable_ref",
]
