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
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from _schema_check import validate  # noqa: E402
from mcp_server.server import McpStdioServer  # noqa: E402
from render_bridge import StubRenderSession  # noqa: E402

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
            "session_id": sid,
            "assertions": [{"kind": "text_equals", "selector": {"resource_id": "header_title"},
                            "expected_text": "Wrong"}],
        }, 8)
        self.assertFalse(failed["passed"])
        self.assertIsNotNone(failed["failure_screenshot"])
        self.assertEqual(failed["failure_screenshot"]["format"], "png")

        failed_no_shot = self._ok("assert", {
            "session_id": sid,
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


if __name__ == "__main__":
    unittest.main()
