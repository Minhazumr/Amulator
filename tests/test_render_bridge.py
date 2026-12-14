"""Unit and CLI tests for render_bridge Phase 0 stub."""

from __future__ import annotations

import base64
import hashlib
import json
import pathlib
import struct
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from render_bridge import normalize_tree, render_phase0_spike, stable_ref  # noqa: E402


def _collect_nodes(node: dict[str, object]) -> list[dict[str, object]]:
    out = [node]
    for child in node.get("children", []):  # type: ignore[attr-defined]
        out.extend(_collect_nodes(child))
    return out


class RenderBridgePhase0Tests(unittest.TestCase):
    def test_phase0_spike_is_honestly_labeled_as_sample_stub(self) -> None:
        res = render_phase0_spike(width=412, height=915)
        self.assertTrue(res["ok"])
        self.assertTrue(res["stub"])
        self.assertTrue(res["is_sample_data"])
        self.assertEqual(res["mode"], "render")
        self.assertEqual(res["mode_fidelity"], "software_layout_approx")
        self.assertEqual(res["engine"], "python-phase0-stub")

    def test_password_field_is_redacted_and_zero_area_pruned(self) -> None:
        res = render_phase0_spike()
        nodes = _collect_nodes(res["root"])
        by_id = {n.get("resource_id"): n for n in nodes}

        self.assertIn("pin_input", by_id)
        self.assertTrue(by_id["pin_input"]["state"]["password"])  # type: ignore[index]
        self.assertEqual(by_id["pin_input"]["text"], "[REDACTED]")

        # Zero-area node and decorative container were pruned.
        self.assertNotIn("hidden_debug_label", by_id)
        self.assertGreaterEqual(res["pruned_node_count"], 2)

    def test_screenshot_png_dimensions_match_root_bounds_1_to_1(self) -> None:
        res = render_phase0_spike(width=360, height=740)
        bounds = res["root"]["bounds"]
        expected_w = bounds["right"] - bounds["left"]
        expected_h = bounds["bottom"] - bounds["top"]

        shot = res["screenshot"]
        self.assertEqual(shot["format"], "png")
        self.assertEqual(shot["mime_type"], "image/png")
        self.assertEqual(shot["width"], expected_w)
        self.assertEqual(shot["height"], expected_h)

        raw = base64.b64decode(shot["data_base64"])
        self.assertEqual(len(raw), shot["bytes"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), shot["sha256"])
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))

        png_w, png_h = struct.unpack(">II", raw[16:24])
        self.assertEqual((png_w, png_h), (expected_w, expected_h))

    def test_stable_ref_and_invisible_pruning(self) -> None:
        r1 = stable_ref("button", resource_id="save_btn", sibling_index=0)
        r2 = stable_ref("button", resource_id="save_btn", sibling_index=0)
        self.assertEqual(r1, r2)
        self.assertRegex(r1, r"^n_[0-9a-f]{6}$")

        raw = {
            "role": "window",
            "bounds": {"left": 0, "top": 0, "right": 100, "bottom": 100},
            "state": {"visible": True},
            "children": [
                {
                    "role": "text",
                    "text": "Invisible",
                    "bounds": {"left": 0, "top": 0, "right": 50, "bottom": 20},
                    "state": {"visible": False},
                }
            ],
        }
        norm, pruned = normalize_tree(raw)
        self.assertIsNotNone(norm)
        self.assertEqual(pruned, 1)
        self.assertEqual(norm["children"], [])  # type: ignore[index]

    def test_cli_runs_and_emits_valid_json(self) -> None:
        repo_root = pathlib.Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-m", "render_bridge", "--width", "320", "--height", "480"],
            cwd=str(repo_root),
            env={"PYTHONPATH": str(repo_root / "src"), "PATH": "/usr/bin:/bin"},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["screenshot"]["width"], 320)
        self.assertEqual(data["screenshot"]["height"], 480)


if __name__ == "__main__":
    unittest.main()
