"""BASE dashboard fixture: transcribed Roborazzi tree + selector act.

Proves contract behavior on a realistic screen shape only. No Android,
no Robolectric, no live BASE app is executed (see fixtures/base/README.md).
"""
import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from render_bridge import SelectorError, fixture_session, load_fixture_doc  # noqa: E402
from render_bridge.selector import find_all, flatten, resolve  # noqa: E402


class BaseFixtureTest(unittest.TestCase):
    def setUp(self):
        self.s = fixture_session()
        self.root = self.s.tree()["root"]

    def test_provenance_and_screenshot_hash(self):
        doc = load_fixture_doc()
        self.assertTrue(doc["is_sample_data"])
        self.assertFalse(doc["live_android"])
        png = ROOT / "fixtures" / "base" / "dashboard_overview_light.png"
        self.assertEqual(
            hashlib.sha256(png.read_bytes()).hexdigest(),
            "816d06727157269f2872b3bbede671e9f8fcb218dfe23da6512469a6224c6fac")
        render_doc = load_fixture_doc("render-app")
        self.assertTrue(render_doc["is_sample_data"])
        self.assertIn("Not a real Android app", render_doc["note"])
        self.assertIn(
            "sample/fixture JSON only",
            (ROOT / "README.md").read_text(encoding="utf-8"),
        )

    def test_tree_shape_and_test_tags_preserved(self):
        nodes = flatten(self.root)
        self.assertGreaterEqual(len(nodes), 40)
        tags = {n.get("test_tag") for n in nodes}
        for tag in ("nav_tab_overview", "settings_button",
                    "account_balance_strip", "chat_input"):
            self.assertIn(tag, tags)
        # refs unique after normalization
        refs = [n["ref"] for n in nodes]
        self.assertEqual(len(refs), len(set(refs)))

    def test_act_tap_tab_by_test_tag_switches_selection(self):
        out = self.s.act("tap", {"test_tag": "nav_tab_history"})
        self.assertTrue(out["ok"] and out["stub"] and out["is_sample_data"])
        self.assertEqual(out["target_test_tag"], "nav_tab_history")
        self.assertEqual(out["after_rev_id"], out["before_rev_id"] + 1)
        root = self.s.tree()["root"]
        self.assertTrue(resolve(root, {"test_tag": "nav_tab_history"})
                        ["state"]["selected"])
        self.assertFalse(resolve(root, {"test_tag": "nav_tab_overview"})
                         ["state"]["selected"])
        changed = {c["ref"] for c in out["diff"]["changed"]}
        self.assertGreaterEqual(len(changed), 2)  # both tabs in diff

    def test_act_type_into_chat_input_by_within(self):
        out = self.s.act("type", {"role": "input",
                                  "within": {"test_tag": "chat_bottom_sheet"}},
                         text="বাজারে ৫০০ টাকা খরচ")
        self.assertFalse(out["redacted_echo"])
        node = resolve(self.s.tree()["root"], {"test_tag": "chat_input"})
        self.assertEqual(node["text"], "বাজারে ৫০০ টাকা খরচ")

    def test_selector_errors_on_fixture(self):
        with self.assertRaises(SelectorError) as cm:
            resolve(self.root, {"role": "button"})
        self.assertEqual(cm.exception.code, "AMBIGUOUS_SELECTOR")
        with self.assertRaises(SelectorError) as cm:
            self.s.act("tap", {"test_tag": "does_not_exist"})
        self.assertEqual(cm.exception.code, "ELEMENT_NOT_FOUND")
        with self.assertRaises(SelectorError) as cm:
            self.s.act("type", {"test_tag": "settings_button"}, text="x")
        self.assertEqual(cm.exception.code, "ELEMENT_NOT_ACTIONABLE")

    def test_text_selector_and_reset_restores_fixture(self):
        self.assertEqual(len(find_all(self.root, {"text": "Collect"})), 1)
        self.s.act("tap", {"test_tag": "nav_tab_analytics"})
        self.s.reset("app_data")
        root = self.s.tree()["root"]
        self.assertTrue(resolve(root, {"test_tag": "nav_tab_overview"})
                        ["state"]["selected"])


if __name__ == "__main__":
    unittest.main()
