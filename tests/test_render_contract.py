"""Contract tests: intake, selector/diff, RPC framing, snapshot/reset stub.

All fixtures are synthetic sample data. Nothing here runs Android,
Robolectric, or a JVM (none exists on this VM; see RENDER-SPIKE-PLAN.md).
"""

from __future__ import annotations

import io
import json
import pathlib
import sys
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from render_bridge import (  # noqa: E402
    FrameDecoder,
    FrameError,
    SelectorError,
    StubRenderSession,
    classify_archive,
    diff_trees,
    encode_frame,
    make_request,
    normalize_tree,
    resolve,
)
from render_bridge.tree import build_sample_raw_tree  # noqa: E402

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "render" / "worker-rpc.json"


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _codes(report: dict) -> list[str]:
    return [e["code"] for e in report["errors"]]


class IntakeTests(unittest.TestCase):
    def test_apk_is_inspect_only_and_opaque_to_render(self) -> None:
        apk = _zip_bytes({
            "AndroidManifest.xml": b"\x03\x00\x08\x00binary-axml",
            "classes.dex": b"dex\n035\x00",
            "classes2.dex": b"dex\n035\x00",
            "resources.arsc": b"\x02\x00\x0c\x00",
            "lib/arm64-v8a/libnative.so": b"\x7fELF",
        })
        r = classify_archive(apk, "app-debug.apk")
        self.assertEqual(r["kind"], "apk")
        self.assertFalse(r["renderable_as_is"])
        self.assertTrue(r["inspect_only"])
        self.assertEqual(r["dex_files"], ["classes.dex", "classes2.dex"])
        self.assertEqual(r["native_abis"], ["arm64-v8a"])
        self.assertIn("CAPABILITY_UNSUPPORTED", _codes(r))
        self.assertEqual(r["errors"][-1]["capability_gap"], "robolectric_classpath")
        self.assertEqual(r["errors"][-1]["details"]["intake_code"], "RENDER_APK_ONLY_OPAQUE")
        self.assertTrue(any("RENDER_NATIVE_SO_UNSUPPORTED" in w
                            for w in r["warnings"]))

    def test_aab_detected_and_routed_to_bundletool(self) -> None:
        aab = _zip_bytes({
            "BundleConfig.pb": b"\x08\x01",
            "base/manifest/AndroidManifest.xml": b"\x03\x00",
            "base/dex/classes.dex": b"dex\n035\x00",
            "base/resources.pb": b"\x08\x01",
        })
        r = classify_archive(aab, "app-release.aab")
        self.assertEqual(r["kind"], "aab")
        self.assertFalse(r["renderable_as_is"])
        self.assertIn("CAPABILITY_UNSUPPORTED", _codes(r))
        self.assertEqual(r["errors"][-1]["capability_gap"], "robolectric_classpath")
        self.assertEqual(r["errors"][-1]["details"]["intake_code"], "RENDER_APK_ONLY_OPAQUE")
        self.assertIn("bundletool", r["errors"][-1]["hint"])

    def test_invalid_and_traversal_archives_rejected(self) -> None:
        self.assertIn("APK_INVALID", _codes(classify_archive(b"not a zip", "x.apk")))
        evil = _zip_bytes({"../escape.txt": b"x", "AndroidManifest.xml": b"x"})
        self.assertIn("PATH_TRAVERSAL_BLOCKED", _codes(classify_archive(evil, "x.apk")))
        plain = _zip_bytes({"readme.txt": b"hi"})
        self.assertIn("APK_INVALID", _codes(classify_archive(plain, "x.zip")))


class SelectorDiffTests(unittest.TestCase):
    def setUp(self) -> None:
        root, _ = normalize_tree(build_sample_raw_tree())
        assert root is not None
        self.root = root

    def test_resolve_by_id_text_role_and_within(self) -> None:
        btn = resolve(self.root, {"resource_id": "new_note_btn", "role": "button"})
        self.assertEqual(btn["text"], "New Sample Note")
        by_text = resolve(self.root, {"text": "Sample Notes", "text_match": "contains"})
        self.assertEqual(by_text["resource_id"], "header_title")
        pin = resolve(self.root, {"content_desc": "PIN entry"})
        self.assertEqual(pin["text"], "[REDACTED]")
        nested = resolve(self.root, {
            "role": "button",
            "within": {"resource_id": "sample_root_window"},
        })
        self.assertEqual(nested["ref"], btn["ref"])

    def test_not_found_and_ambiguous_are_structured(self) -> None:
        with self.assertRaises(SelectorError) as ctx:
            resolve(self.root, {"resource_id": "nope"})
        self.assertEqual(ctx.exception.code, "ELEMENT_NOT_FOUND")
        self.assertTrue(ctx.exception.to_dict()["retryable"])
        # Two text-role nodes? header only after pruning; use role=input+button
        # ambiguity via a synthetic tree instead.
        raw = {"role": "window", "resource_id": "w",
               "bounds": {"left": 0, "top": 0, "right": 100, "bottom": 100},
               "state": {"visible": True},
               "children": [
                   {"role": "button", "text": "Save",
                    "bounds": {"left": 0, "top": 0, "right": 50, "bottom": 20},
                    "state": {"visible": True, "clickable": True}},
                   {"role": "button", "text": "Save",
                    "bounds": {"left": 0, "top": 30, "right": 50, "bottom": 50},
                    "state": {"visible": True, "clickable": True}},
               ]}
        root, _ = normalize_tree(raw)
        assert root is not None
        with self.assertRaises(SelectorError) as ctx2:
            resolve(root, {"text": "Save"})
        self.assertEqual(ctx2.exception.code, "AMBIGUOUS_SELECTOR")
        self.assertEqual(ctx2.exception.details["match_count"], 2)
        second = resolve(root, {"text": "Save", "index": 1})
        self.assertEqual(second["bounds"]["top"], 30)

    def test_invalid_regex_and_mode_are_structured_not_crashes(self) -> None:
        # AM-03: "[" used to raise raw re.error out of resolve().
        for sel in ({"text": "[", "text_match": "regex"},
                    {"content_desc": "(", "content_desc_match": "regex"},
                    {"text": "Sample", "text_match": "bogus"},
                    {"text": 3, "text_match": "regex"},
                    {"text": "Save", "index": "1"}):
            with self.assertRaises(SelectorError) as ctx:
                resolve(self.root, sel)
            self.assertEqual(ctx.exception.code, "INVALID_ARGUMENT", sel)
        # Valid regex still matches.
        btn = resolve(self.root, {"text": r"New .* Note",
                                  "text_match": "regex"})
        self.assertEqual(btn["resource_id"], "new_note_btn")

    def test_diff_reports_changed_and_removed(self) -> None:
        import copy
        new = copy.deepcopy(self.root)
        btn = resolve(new, {"resource_id": "new_note_btn"})
        btn["state"]["enabled"] = False
        new["children"] = [c for c in new["children"]
                           if c.get("resource_id") != "header_title"]
        d = diff_trees(self.root, new)
        self.assertFalse(d["screen_changed"])
        self.assertEqual(len(d["removed"]), 1)
        self.assertEqual(d["changed"][0]["changed_fields"], ["state.enabled"])
        self.assertGreaterEqual(d["unchanged_count"], 1)


class ProtocolTests(unittest.TestCase):
    def test_fixture_frames_roundtrip_through_chunked_decoder(self) -> None:
        fixture = json.loads(FIXTURE.read_text())
        self.assertTrue(fixture["is_sample_data"])
        blob = b"".join(
            encode_frame(make_request(r["id"], r["method"], r["params"]))
            for r in fixture["requests"]
        )
        decoder = FrameDecoder()
        got: list[dict] = []
        for i in range(0, len(blob), 7):  # arbitrary chunk boundaries
            got.extend(decoder.feed(blob[i:i + 7]))
        self.assertEqual([g["id"] for g in got],
                         [r["id"] for r in fixture["requests"]])
        self.assertEqual(decoder.buffered_bytes, 0)

    def test_oversized_and_garbage_frames_rejected(self) -> None:
        with self.assertRaises(FrameError):
            FrameDecoder(max_frame_bytes=8).feed(encode_frame({"id": "x" * 64}))
        with self.assertRaises(FrameError):
            make_request("r1", "rm_rf", {})


class SessionStubTests(unittest.TestCase):
    def test_act_type_into_password_redacts_and_diffs(self) -> None:
        s = StubRenderSession()
        out = s.act("type", {"resource_id": "pin_input"}, text="1234")
        self.assertTrue(out["stub"])
        self.assertTrue(out["redacted_echo"])
        self.assertEqual(out["after_rev_id"], out["before_rev_id"] + 1)
        self.assertNotIn("1234", json.dumps(out))
        pin = resolve(s.root, {"resource_id": "pin_input"})
        self.assertEqual(pin["text"], "[REDACTED]")

    def test_act_rejects_non_editable_and_unknown(self) -> None:
        s = StubRenderSession()
        with self.assertRaises(SelectorError) as ctx:
            s.act("type", {"resource_id": "new_note_btn"}, text="x")
        self.assertEqual(ctx.exception.code, "ELEMENT_NOT_ACTIONABLE")

    def test_act_tap_rejects_non_clickable(self) -> None:
        # AM-03: header text is enabled+visible but clickable=false.
        s = StubRenderSession()
        for action in ("tap", "long_press", "double_tap"):
            with self.assertRaises(SelectorError) as ctx:
                s.act(action, {"resource_id": "header_title"})
            self.assertEqual(ctx.exception.code, "ELEMENT_NOT_ACTIONABLE")
            self.assertIn("not clickable", ctx.exception.message)
        # Clickable button still taps; no-target action needs no selector.
        self.assertTrue(s.act("tap", {"resource_id": "new_note_btn"})["ok"])
        self.assertTrue(s.act("back")["ok"])

    def test_snapshot_reset_restores_and_rev_never_rewinds(self) -> None:
        s = StubRenderSession()
        s.snapshot("seeded")
        with self.assertRaises(SelectorError) as ctx:
            s.snapshot("seeded")
        self.assertEqual(ctx.exception.code, "SNAPSHOT_EXISTS")
        s.act("tap", {"resource_id": "new_note_btn"})
        rev_after_act = s.rev_id
        out = s.reset("snapshot", "seeded")
        self.assertGreater(out["rev_id"], rev_after_act)
        btn = resolve(s.root, {"resource_id": "new_note_btn"})
        self.assertFalse(btn["state"]["focused"])
        with self.assertRaises(SelectorError) as ctx2:
            s.reset("snapshot", "missing")
        self.assertEqual(ctx2.exception.code, "SNAPSHOT_NOT_FOUND")

    def test_clean_boot_recycles_generation_and_clears_snapshots(self) -> None:
        s = StubRenderSession()
        s.snapshot("a")
        out = s.reset("clean_boot")
        self.assertEqual(out["generation"], 2)
        with self.assertRaises(SelectorError):
            s.reset("snapshot", "a")


if __name__ == "__main__":
    unittest.main()
