"""AG-AM-02 tests: logs, assert, network, and env over fixture sessions.

Honesty: tests verify logs and UI/log assertions against StubRenderSession
(sample/fixture data, labelled stub), and verify network, env, and
assert(network_*) fail fast with structured CAPABILITY_UNSUPPORTED errors.
"""

from __future__ import annotations

import io
import json
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from _schema_check import validate  # noqa: E402
from mcp_server.server import McpStdioServer  # noqa: E402
from render_bridge import (  # noqa: E402
    SelectorError,
    StubRenderSession,
    evaluate_assertions,
    fixture_session,
)
from render_bridge.fixture import FIXTURES  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "spec" / "tools.schema.json").read_text(encoding="utf-8"))
DEFS = SPEC["$defs"]

FAKE_REPORT = {
    "selected_mode": "render",
    "reason": "Test fixture report (sample data, not real Android)",
    "probed_at": "2026-12-16T10:00:00Z",
    "modes": {
        "render": {"available": True, "features": ["ui_tree", "logs"], "blocker": None, "hint": None},
        "emulator": {"available": False, "features": [], "blocker": "NO_HARDWARE_VIRT", "hint": "stub"},
        "device": {"available": False, "features": [], "blocker": "NO_ADB_DEVICE", "hint": "stub"},
        "atl": {"available": False, "features": [], "blocker": "CAPABILITY_UNSUPPORTED", "hint": "stub"},
    },
    "unsupported_in_selected_mode": ["network_mock", "time_mock", "locale_mock", "location_mock"],
}


class LogsBufferTests(unittest.TestCase):
    def test_ring_buffer_eviction_cursor_and_redaction(self) -> None:
        s = StubRenderSession(max_logs=5)  # seq 1 is init log
        s.append_log("debug", "Noise", "old diagnostic line")
        s.append_log("debug", "Auth", "Authorization: Bearer secret-jwt-123")
        s.append_log("info", "Http", "Cookie: sid=abc\nX-API-Key: key999")
        s.append_log("warn", "Login", "token=topsecret password=hunter2")
        s.append_log("error", "Jwt", "raw=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.sig12345678")
        s.append_log("info", "App", "normal message")

        # 7 entries added with max_logs=5 -> seq 1 and 2 evicted.
        res = s.query_logs(cursor="0", level_min="verbose")
        self.assertEqual(res["dropped_count"], 2)
        self.assertEqual([e["seq"] for e in res["entries"]], [3, 4, 5, 6, 7])
        self.assertEqual(res["redactions_applied"], 6)
        joined = json.dumps(res["entries"])
        for secret in ("secret-jwt-123", "sid=abc", "key999", "topsecret", "hunter2", "eyJhbGciOi"):
            self.assertNotIn(secret, joined)

        # Query cannot probe redacted secret text.
        oracle = s.query_logs(level_min="verbose", query="hunter2")
        self.assertEqual(oracle["entries"], [])


class McpObserveToolsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = McpStdioServer(probe_fn=lambda: FAKE_REPORT, err_stream=io.StringIO())

    def _call(self, name: str, arguments: dict, req_id: int = 1) -> dict:
        resp = self.server.handle_message({
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })
        return resp["result"]  # type: ignore[index]

    def _ok(self, name: str, arguments: dict, req_id: int = 1) -> dict:
        res = self._call(name, arguments, req_id)
        self.assertIs(res["isError"], False, f"{name} failed: {res}")
        self.assertEqual(validate(res["structuredContent"], DEFS["ToolOutputEnvelope"], SPEC), [])
        return res["structuredContent"]["output"]

    def _err(self, name: str, arguments: dict, req_id: int = 1) -> dict:
        res = self._call(name, arguments, req_id)
        self.assertIs(res["isError"], True, f"{name} unexpectedly succeeded: {res}")
        env = res["structuredContent"]
        self.assertEqual(validate(env, DEFS["ErrorEnvelope"], SPEC), [])
        return env["error"]

    def test_logs_and_assert_over_render_fixture_end_to_end(self) -> None:
        inst = self._ok("install", {"apk_path": "render-app"}, 1)
        sid = inst["session_id"]
        self.assertEqual(inst["package_name"], "com.example.notes.fixture")
        self._ok("launch", {"session_id": sid, "package_name": "com.example.notes.fixture"}, 2)

        # Trigger transition on render-fixture.json: tap new_note_btn adds child + log.
        self._ok("act", {
            "session_id": sid,
            "action": "tap",
            "selector": {"resource_id": "new_note_btn"},
        }, 3)

        # Logs: filter, cursor, tail, limit.
        logs_res = self._call("logs", {"session_id": sid, "level_min": "debug"}, 4)
        self.assertIs(logs_res["isError"], False)
        self.assertTrue(logs_res["_meta"]["stub"] and logs_res["_meta"]["is_sample_data"])
        debug_logs = logs_res["structuredContent"]["output"]
        self.assertEqual(debug_logs["log_source"], "jvm_shadow_log")
        self.assertTrue(any("seed persona" in e["message"] for e in debug_logs["entries"]))
        self.assertTrue(any("note created via new_note_btn" in e["message"]
                            for e in debug_logs["entries"]))

        cursor = debug_logs["next_cursor"]
        empty_poll = self._ok("logs", {"session_id": sid, "cursor": cursor}, 5)
        self.assertEqual(empty_poll["entries"], [])
        self.assertFalse(empty_poll["has_more"])

        tailed = self._ok("logs", {"session_id": sid, "level_min": "verbose", "tail": 1, "limit": 1}, 6)
        self.assertEqual(len(tailed["entries"]), 1)

        # Assert: all honest UI + log predicates pass.
        passed = self._ok("assert", {
            "session_id": sid,
            "match": "all",
            "assertions": [
                {"id": "hdr", "kind": "tree_exists", "selector": {"resource_id": "header_title"}},
                {"kind": "tree_not_exists", "selector": {"resource_id": "missing_id"}},
                {"kind": "text_equals", "selector": {"resource_id": "status_text"},
                 "expected_text": "Note created (fixture)"},
                {"kind": "text_contains", "selector": {"resource_id": "header_title"},
                 "expected_text": "Fixture"},
                {"kind": "node_state", "selector": {"resource_id": "sync_toggle"},
                 "expected_state": {"checked": False, "enabled": True}},
                {"kind": "node_count", "selector": {"role": "list_item"},
                 "expected_count": 3, "count_op": "eq"},
                {"kind": "node_count", "selector": {"role": "list_item"},
                 "expected_count": 2, "count_op": "gte"},
                {"kind": "node_count", "selector": {"role": "list_item"},
                 "expected_count": 3, "count_op": "lte"},
                {"kind": "package_is", "expected_value": "com.example.notes.fixture"},
                {"kind": "activity_is", "expected_value": ".MainActivity"},
                {"kind": "log_contains", "expected_text": "note created", "log_tag": "FixtureNotes"},
                {"kind": "log_not_contains", "expected_text": "super-secret-pin"},
            ],
        }, 7)
        self.assertTrue(passed["passed"], passed)
        self.assertIsNone(passed["failure_screenshot"])
        self.assertEqual(len(passed["results"]), 12)
        self.assertEqual(passed["results"][0]["id"], "hdr")

        # Assert failure returns isError=False with failure screenshot (unless disabled).
        failed = self._ok("assert", {
            "session_id": sid, "timeout_ms": 0,
            "assertions": [{"kind": "text_equals", "selector": {"resource_id": "header_title"},
                            "expected_text": "Wrong"}],
        }, 8)
        self.assertFalse(failed["passed"])
        self.assertIsNotNone(failed["failure_screenshot"])
        self.assertEqual(failed["failure_screenshot"]["format"], "png")

        failed_no_shot = self._ok("assert", {
            "session_id": sid, "timeout_ms": 0,
            "match": "any",
            "capture_screenshot_on_failure": False,
            "assertions": [
                {"kind": "text_equals", "selector": {"resource_id": "header_title"}, "expected_text": "Wrong"},
            ],
        }, 9)
        self.assertFalse(failed_no_shot["passed"])
        self.assertIsNone(failed_no_shot["failure_screenshot"])

        # Assert match="any" passes when one predicate passes.
        any_ok = self._ok("assert", {
            "session_id": sid,
            "match": "any",
            "assertions": [
                {"kind": "text_equals", "selector": {"resource_id": "header_title"}, "expected_text": "Wrong"},
                {"kind": "package_is", "expected_value": "com.example.notes.fixture"},
            ],
        }, 10)
        self.assertTrue(any_ok["passed"])

    def test_network_env_and_assert_network_return_structured_unsupported(self) -> None:
        launch = self._ok("launch", {"package_name": "sample"}, 20)
        sid = launch["session_id"]

        for op, extra in (
            ("list_rules", {}),
            ("get_recorded", {"recorded_limit": 10}),
            ("clear_rules", {}),
            ("set_rules", {"rules": [{"rule_id": "r1", "match": {}, "behavior": {"kind": "mock", "status": 200}}]}),
            ("remove_rules", {"rule_ids": ["r1"]}),
        ):
            err = self._err("network", {"session_id": sid, "operation": op, **extra}, 21)
            self.assertEqual(err["code"], "CAPABILITY_UNSUPPORTED", op)
            self.assertEqual(err["category"], "capability")
            self.assertEqual(err["capability_gap"], "network_mock")
            self.assertEqual(validate(err["capability_report"], DEFS["CapabilityReport"], SPEC), [])

        for args, expected_gap in (
            ({"session_id": sid, "time": {"iso8601": "2026-12-16T09:00:00Z", "freeze": True}}, "time_mock"),
            ({"session_id": sid, "location": {"latitude": 23.81, "longitude": 90.41}}, "location_mock"),
            ({"session_id": sid, "locale": "bn-BD", "timezone": "Asia/Dhaka"}, "locale_mock"),
            ({"session_id": sid, "clear": ["all"]}, "locale_mock"),
        ):
            err = self._err("env", args, 22)
            self.assertEqual(err["code"], "CAPABILITY_UNSUPPORTED")
            self.assertEqual(err["capability_gap"], expected_gap)
            self.assertEqual(validate(err["capability_report"], DEFS["CapabilityReport"], SPEC), [])

        for kind in ("network_called", "network_not_called"):
            err = self._err("assert", {
                "session_id": sid,
                "assertions": [{"kind": kind, "network_match": {"path_pattern": "/v1/login"}}],
            }, 23)
            self.assertEqual(err["code"], "CAPABILITY_UNSUPPORTED")
            self.assertEqual(err["capability_gap"], "network_mock")

    def test_validation_errors_on_logs_network_env_assert(self) -> None:
        sid = self._ok("launch", {"package_name": "sample"}, 30)["session_id"]

        bad_cases = [
            ("logs", {"session_id": sid, "cursor": "abc"}),
            ("logs", {"session_id": sid, "level_min": "trace"}),
            ("logs", {"session_id": sid, "limit": 0}),
            ("logs", {"session_id": sid, "since_ts": "not-a-timestamp"}),
            ("network", {"session_id": sid, "operation": "bogus"}),
            ("network", {"session_id": sid, "operation": "set_rules"}),
            ("network", {"session_id": sid, "operation": "remove_rules", "rule_ids": []}),
            ("env", {"session_id": sid, "locale": "bad locale!"}),
            ("env", {"session_id": sid, "location": {"latitude": 999, "longitude": 0}}),
            ("env", {"session_id": sid, "clear": ["time", "time"]}),
            ("assert", {"session_id": sid, "assertions": []}),
            ("assert", {"session_id": sid, "assertions": [{"kind": "tree_exists", "selector": {"text": "[", "text_match": "regex"}}]}),
        ]
        for idx, (tool, args) in enumerate(bad_cases, start=40):
            with self.subTest(tool=tool, args=args):
                err = self._err(tool, args, idx)
                self.assertEqual(err["code"], "INVALID_ARGUMENT")
                self.assertEqual(err["category"], "validation")


class AssertPollingTests(unittest.TestCase):
    """Spec 5.11: assert polls until timeout_ms (schema default 3000)."""

    def test_late_log_passes_within_timeout(self) -> None:
        session = StubRenderSession()
        timer = threading.Timer(
            0.15, session.append_log, args=("info", "App", "ready-now"))
        timer.start()
        try:
            started = time.monotonic()
            res = evaluate_assertions(session, {
                "timeout_ms": 2000, "poll_interval_ms": 50,
                "assertions": [{"kind": "log_contains",
                                "expected_text": "ready-now"}],
            })
            elapsed = time.monotonic() - started
        finally:
            timer.join()
        self.assertTrue(res["passed"], res)
        self.assertGreaterEqual(elapsed, 0.1)
        self.assertLess(elapsed, 2.0)
        self.assertGreaterEqual(res["duration_ms"], 100)

    def test_failure_waits_timeout_then_returns(self) -> None:
        session = StubRenderSession()
        started = time.monotonic()
        res = evaluate_assertions(session, {
            "timeout_ms": 300, "poll_interval_ms": 50,
            "capture_screenshot_on_failure": False,
            "assertions": [{"kind": "log_contains",
                            "expected_text": "never-appears"}],
        })
        elapsed = time.monotonic() - started
        self.assertFalse(res["passed"], res)
        self.assertGreaterEqual(elapsed, 0.3)
        self.assertLess(elapsed, 1.5)

    def test_zero_timeout_is_single_shot_and_errors_not_retried(self) -> None:
        session = StubRenderSession()
        started = time.monotonic()
        res = evaluate_assertions(session, {
            "timeout_ms": 0, "capture_screenshot_on_failure": False,
            "assertions": [{"kind": "log_contains",
                            "expected_text": "never-appears"}],
        })
        self.assertFalse(res["passed"], res)
        self.assertLess(time.monotonic() - started, 0.25)
        for spec, code in (
            ({"kind": "network_called",
              "network_match": {"path_pattern": "/v1"}}, "CAPABILITY_UNSUPPORTED"),
            ({"kind": "bogus_kind"}, "INVALID_ARGUMENT"),
        ):
            started = time.monotonic()
            with self.assertRaises(SelectorError) as ctx:
                evaluate_assertions(session, {
                    "timeout_ms": 5000, "poll_interval_ms": 50,
                    "assertions": [spec]})
            self.assertEqual(ctx.exception.code, code)
            self.assertLess(time.monotonic() - started, 0.25)


class ObserveToolsImportTests(unittest.TestCase):
    def test_am16_observe_tools_imports_evaluate_assertions(self) -> None:
        import mcp_server.observe_tools as observe_tools
        import render_bridge

        self.assertIs(observe_tools.evaluate_assertions, render_bridge.evaluate_assertions)
        session = StubRenderSession()
        res = observe_tools.handle_assert(
            session,
            {"assertions": [{"kind": "package_is", "expected_value": session.package_name}]},
            {"stub": True, "is_sample_data": True},
        )
        self.assertTrue(res["passed"])


class InvalidFixtureInstallTests(unittest.TestCase):
    """AM-17: malformed fixtures fail as APK_INVALID, never crash/fallback."""

    def setUp(self) -> None:
        self.server = McpStdioServer(probe_fn=lambda: FAKE_REPORT, err_stream=io.StringIO())

    def _install(self, path: str) -> dict:
        resp = self.server.handle_message({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "install", "arguments": {"apk_path": path}},
        })
        return resp["result"]  # type: ignore[index]

    def test_invalid_fixtures_raise_value_error_and_apk_invalid(self) -> None:
        tree = {"role": "window",
                "bounds": {"left": 0, "top": 0, "right": 412, "bottom": 915},
                "children": []}
        cases = {
            "tree_null": {"package_name": "com.example.x", "tree": None},
            "root_null": {"fixture": "x", "root": None},
            "root_string": {"fixture": "x", "root": "nope"},
            "tree_string": {"package_name": "com.example.x", "tree": "nope"},
            "empty_package": {"package_name": "", "tree": tree},
            "blank_package": {"package_name": "  ", "tree": tree},
            "package_not_string": {"package_name": 7, "tree": tree},
            "viewport_string": {"package_name": "com.example.x", "tree": tree,
                                "viewport": "412x915"},
            "viewport_null": {"package_name": "com.example.x", "tree": tree,
                              "viewport": None},
            "bounds_string": {"fixture": "x", "root": {**tree, "bounds": "big"}},
            "bounds_right_null": {"fixture": "x", "root": {**tree, "bounds": {
                "left": 0, "top": 0, "right": None, "bottom": 915}}},
            "bounds_left_null": {"fixture": "x", "root": {**tree, "bounds": {
                "left": None, "top": 0, "right": 412, "bottom": 915}}},
            "child_bounds_null": {"fixture": "x", "root": {**tree, "children": [
                {"role": "button", "bounds": {
                    "left": 0, "top": 0, "right": None, "bottom": 48},
                 "children": []}]}},
            "doc_list": ["not", "a", "doc"],
            "doc_string": "not a doc",
            "doc_null": None,
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, doc in cases.items():
                with self.subTest(case=name):
                    path = pathlib.Path(tmp) / f"{name}.json"
                    path.write_text(json.dumps(doc), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        fixture_session(path=path)
                    res = self._install(str(path))
                    self.assertIs(res["isError"], True, res)
                    self.assertEqual(
                        res["structuredContent"]["error"]["code"], "APK_INVALID")

    def test_base_dashboard_root_shape_installs(self) -> None:
        res = self._install("base-dashboard")
        self.assertIs(res["isError"], False, res)
        out = res["structuredContent"]["output"]
        self.assertEqual(out["package_name"],
                         "fixture.base_dashboard_overview_light")
        session = fixture_session("base-dashboard")
        self.assertEqual((session.width, session.height), (1081, 2401))
        self.assertTrue(session.root["children"])


class NamedFixtureWrappingTests(unittest.TestCase):
    """AM-16/17 residual: malformed *named* fixtures -> APK_INVALID, never uncaught."""

    def setUp(self) -> None:
        self.server = McpStdioServer(probe_fn=lambda: FAKE_REPORT, err_stream=io.StringIO())

    def _call(self, name: str, arguments: dict) -> dict:
        resp = self.server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                           "params": {"name": name, "arguments": arguments}})
        return resp["result"]  # type: ignore[index]

    def _apk_invalid(self, res: dict) -> None:
        self.assertIs(res["isError"], True, res)
        env = res["structuredContent"]
        self.assertEqual(validate(env, DEFS["ErrorEnvelope"], SPEC), [])
        self.assertEqual((env["error"]["code"], env["error"]["category"]), ("APK_INVALID", "validation"))
        self.assertIn("Fixture is not usable", env["error"]["message"])

    def test_malformed_named_fixture_install_and_launch(self) -> None:
        docs = {"render-app": {"package_name": "com.example.notes.fixture", "tree": None},
                "base-dashboard": {"fixture": "x", "root": None}}
        with tempfile.TemporaryDirectory() as tmp:
            for name, doc in docs.items():
                bad = pathlib.Path(tmp) / f"{name}.json"
                bad.write_text(json.dumps(doc), encoding="utf-8")
                with mock.patch.dict(FIXTURES, {name: bad}):
                    for tool, args in (("install", {"apk_path": name}), ("launch", {"package_name": name})):
                        with self.subTest(fixture=name, tool=tool):
                            self._apk_invalid(self._call(tool, args))
            with mock.patch.dict(FIXTURES, {"render-app": pathlib.Path(tmp) / "render-app.json"}):
                self._apk_invalid(self._call("launch", {"package_name": "com.example.notes.fixture"}))

    def test_missing_or_unparseable_named_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            broken = pathlib.Path(tmp) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            for label, path in (("missing", pathlib.Path(tmp) / "nope.json"), ("broken", broken)):
                with mock.patch.dict(FIXTURES, {"render-app": path}):
                    for tool, args in (("install", {"apk_path": "render-app"}), ("launch", {"package_name": "render-app"})):
                        with self.subTest(case=label, tool=tool):
                            self._apk_invalid(self._call(tool, args))

    def test_failed_named_install_no_session_valid_still_works(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = pathlib.Path(tmp) / "render-app.json"
            bad.write_text(json.dumps({"package_name": "com.example.notes.fixture", "tree": None}), encoding="utf-8")
            with mock.patch.dict(FIXTURES, {"render-app": bad}):
                self._apk_invalid(self._call("install", {"apk_path": "render-app"}))
        res = self._call("install", {"apk_path": "render-app"})
        self.assertIs(res["isError"], False, res)
        out = res["structuredContent"]["output"]
        self.assertEqual((out["package_name"], out["session_id"]), ("com.example.notes.fixture", "ses_00000001stub"))
        self.assertIs(self._call("launch", {"package_name": "base-dashboard"})["isError"], False)

    def test_install_metadata_reload_failure(self) -> None:
        with mock.patch("mcp_server.session_tools.install_metadata", side_effect=ValueError("changed")):
            self._apk_invalid(self._call("install", {"apk_path": "render-app"}))

    def test_other_error_paths_unchanged(self) -> None:
        cases = [("install", {"apk_path": "x.apk"}, "CAPABILITY_UNSUPPORTED"),
                 ("install", {"apk_path": "no-such-fixture"}, "APK_INVALID"),
                 ("launch", {"package_name": "com.example.unknown"}, "LAUNCH_FAILED"),
                 ("install", {"apk_path": "sample"}, None),
                 ("launch", {"package_name": "sample"}, None)]
        for tool, args, code in cases:
            with self.subTest(tool=tool, args=args):
                res = self._call(tool, args)
                self.assertIs(res["isError"], code is not None, res)
                if code:
                    self.assertEqual(res["structuredContent"]["error"]["code"], code)


if __name__ == "__main__":
    unittest.main()
