"""Contract tests for MCP stdio stub against spec/tools.schema.json."""

from __future__ import annotations

import io
import json
import pathlib
import subprocess
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from mcp_server.server import McpStdioServer, run_stdio_server  # noqa: E402


_FAKE_REPORT = {
    "selected_mode": "none",
    "reason": "Test stub capability report",
    "probed_at": "2026-12-14T16:50:00Z",
    "modes": {
        "render": {"available": False, "features": [], "blocker": "CAPABILITY_UNSUPPORTED", "hint": "stub"},
        "emulator": {"available": False, "features": [], "blocker": "NO_HARDWARE_VIRT", "hint": "stub"},
        "device": {"available": False, "features": [], "blocker": "NO_ADB_DEVICE", "hint": "stub"},
        "atl": {"available": False, "features": [], "blocker": "CAPABILITY_UNSUPPORTED", "hint": "stub"},
    },
    "unsupported_in_selected_mode": [],
}


class McpServerContractTests(unittest.TestCase):
    def setUp(self) -> None:
        repo_root = pathlib.Path(__file__).resolve().parents[1]
        with open(repo_root / "spec" / "tools.schema.json", "r", encoding="utf-8") as fh:
            self.spec = json.load(fh)
        self.server = McpStdioServer(probe_fn=lambda: _FAKE_REPORT, err_stream=io.StringIO())

    def test_initialize_returns_capability_report(self) -> None:
        resp = self.server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "clientInfo": {"name": "test-client", "version": "0.1.0"},
                },
            }
        )
        self.assertIsNotNone(resp)
        result = resp["result"]  # type: ignore[index]
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        exp = result["capabilities"]["experimental"]["amulator/capabilities"]
        self.assertEqual(exp["selected_mode"], "none")
        self.assertEqual(result["_meta"]["capability_report"]["selected_mode"], "none")

    def test_notification_returns_none(self) -> None:
        resp = self.server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertIsNone(resp)

    def test_tools_list_has_exact_11_tools_matching_spec(self) -> None:
        resp = self.server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = resp["result"]["tools"]  # type: ignore[index]
        expected_names = self.spec["$defs"]["ToolName"]["enum"]
        self.assertEqual(len(tools), 11)
        self.assertEqual([t["name"] for t in tools], expected_names)
        for tool in tools:
            self.assertIn("description", tool)
            self.assertEqual(tool["inputSchema"]["type"], "object")

    def _call(self, name, arguments, req_id=1):
        resp = self.server.handle_message(
            {"jsonrpc": "2.0", "id": req_id, "method": "tools/call",
             "params": {"name": name, "arguments": arguments}})
        return resp["result"]  # type: ignore[index]

    def test_unimplemented_tools_return_structured_errors(self) -> None:
        # AG-AM-02: all 11 tools dispatch through StubSessionRegistry, so
        # empty args fail validation with INVALID_ARGUMENT (and valid session
        # network/env calls fail with CAPABILITY_UNSUPPORTED).
        valid_codes = set(self.spec["$defs"]["ErrorCode"]["enum"])
        valid_categories = set(self.spec["$defs"]["ErrorCategory"]["enum"])
        for idx, name in enumerate(
                self.spec["$defs"]["ToolName"]["enum"], start=10):
            res = self._call(name, {}, idx)
            self.assertTrue(res["isError"], name)
            env = res["structuredContent"]
            self.assertFalse(env["ok"])
            err = env["error"]
            self.assertIn(err["code"], valid_codes)
            self.assertIn(err["category"], valid_categories)
            self.assertRegex(err["audit_id"], r"^aud_[a-zA-Z0-9_-]{8,64}$")
            self.assertEqual(json.loads(res["content"][0]["text"]), env)
            self.assertEqual(err["code"], "INVALID_ARGUMENT", name)

    def test_stub_session_flow_launch_tree_act_snapshot_reset(self) -> None:
        launch = self._call("launch", {"package_name": "sample"}, 20)
        self.assertFalse(launch["isError"], launch)
        out = launch["structuredContent"]["output"]
        self.assertTrue(launch["_meta"]["stub"] and launch["_meta"]["is_sample_data"])
        sid = out["session_id"]
        self.assertIn("root", out["initial_tree"])

        tree = self._call("tree", {"session_id": sid}, 21)
        self.assertFalse(tree["isError"])
        self.assertEqual(tree["structuredContent"]["output"]["root"]
                         ["resource_id"], "sample_root_window")

        act = self._call("act", {"session_id": sid, "action": "tap",
                                 "selector": {"resource_id": "new_note_btn"}}, 22)
        self.assertFalse(act["isError"], act)
        self.assertTrue(act["structuredContent"]["ok"])

        # AM-03 via MCP: non-clickable tap + invalid regex are structured
        # errors, not crashes / silent success.
        bad_tap = self._call("act", {"session_id": sid, "action": "tap",
                                     "selector": {"resource_id": "header_title"}}, 23)
        self.assertTrue(bad_tap["isError"])
        self.assertEqual(bad_tap["structuredContent"]["error"]["code"],
                         "ELEMENT_NOT_ACTIONABLE")
        bad_re = self._call("act", {"session_id": sid, "action": "tap",
                                    "selector": {"text": "[",
                                                 "text_match": "regex"}}, 24)
        self.assertTrue(bad_re["isError"])
        self.assertEqual(bad_re["structuredContent"]["error"]["code"],
                         "INVALID_ARGUMENT")

        snap = self._call("snapshot", {"session_id": sid, "name": "s1"}, 25)
        self.assertFalse(snap["isError"], snap)
        reset = self._call("reset", {"session_id": sid, "target": "snapshot",
                                     "snapshot_name": "s1"}, 26)
        self.assertFalse(reset["isError"], reset)
        shot = self._call("screenshot", {"session_id": sid, "format": "png"}, 27)
        self.assertFalse(shot["isError"], shot)
        self.assertEqual(shot["structuredContent"]["output"]
                         ["screenshot"]["format"], "png")

        # Existing fixes: snapshot error categories + reset(target=session).
        dup = self._call("snapshot", {"session_id": sid, "name": "s1"}, 28)
        self.assertEqual(dup["structuredContent"]["error"]["code"], "SNAPSHOT_EXISTS")
        self.assertEqual(dup["structuredContent"]["error"]["category"], "validation")
        miss = self._call("reset", {"session_id": sid, "target": "snapshot",
                                    "snapshot_name": "nope"}, 29)
        self.assertEqual(miss["structuredContent"]["error"]["code"], "SNAPSHOT_NOT_FOUND")
        self.assertEqual(miss["structuredContent"]["error"]["category"], "target")
        closed = self._call("reset", {"session_id": sid, "target": "session"}, 30)
        self.assertFalse(closed["isError"], closed)
        self.assertTrue(closed["structuredContent"]["output"]["session_closed"])
        after_close = self._call("tree", {"session_id": sid}, 31)
        self.assertEqual(after_close["structuredContent"]["error"]["code"],
                         "SESSION_NOT_FOUND")

    def test_install_rejects_bare_apk_and_unknown_session(self) -> None:
        apk = self._call("install", {"apk_path": "/tmp/app.apk"}, 30)
        self.assertTrue(apk["isError"])
        self.assertEqual(apk["structuredContent"]["error"]["code"],
                         "CAPABILITY_UNSUPPORTED")
        missing = self._call("tree", {"session_id": "ses_nope"}, 31)
        self.assertEqual(missing["structuredContent"]["error"]["code"],
                         "SESSION_NOT_FOUND")
        fixture = self._call("install", {"apk_path": "base-dashboard"}, 32)
        self.assertFalse(fixture["isError"], fixture)
        self.assertTrue(fixture["_meta"]["stub"] and fixture["_meta"]["is_sample_data"])

    def test_unknown_tool_returns_invalid_argument_error(self) -> None:
        resp = self.server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {"name": "nonexistent_tool", "arguments": {}},
            }
        )
        res = resp["result"]  # type: ignore[index]
        self.assertTrue(res["isError"])
        self.assertEqual(res["structuredContent"]["error"]["code"], "INVALID_ARGUMENT")

    def test_stdio_stream_and_subprocess_roundtrip(self) -> None:
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        stdin = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
        stdout = io.StringIO()
        rc = run_stdio_server(stdin, stdout, io.StringIO(), probe_fn=lambda: _FAKE_REPORT)
        self.assertEqual(rc, 0)
        lines = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(lines[1]["result"]["tools"]), 11)

        repo_root = pathlib.Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, "-m", "mcp_server"],
            input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n",
            cwd=str(repo_root),
            env={"PYTHONPATH": str(repo_root / "src"), "PATH": "/usr/bin:/bin"},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        out_msg = json.loads(proc.stdout.strip())
        self.assertEqual(len(out_msg["result"]["tools"]), 11)


if __name__ == "__main__":
    unittest.main()
