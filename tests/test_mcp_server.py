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

    def test_all_11_tools_return_structured_unimplemented_errors(self) -> None:
        expected_names = self.spec["$defs"]["ToolName"]["enum"]
        valid_codes = set(self.spec["$defs"]["ErrorCode"]["enum"])
        valid_categories = set(self.spec["$defs"]["ErrorCategory"]["enum"])

        for idx, name in enumerate(expected_names, start=10):
            resp = self.server.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": {}},
                }
            )
            res = resp["result"]  # type: ignore[index]
            self.assertTrue(res["isError"])
            env = res["structuredContent"]
            self.assertFalse(env["ok"])
            err = env["error"]
            self.assertIn(err["code"], valid_codes)
            self.assertIn(err["category"], valid_categories)
            self.assertEqual(err["code"], "CAPABILITY_UNSUPPORTED")
            self.assertEqual(err["capability_gap"], "stub_unimplemented")
            self.assertRegex(err["audit_id"], r"^aud_[a-zA-Z0-9_-]{8,64}$")
            self.assertEqual(json.loads(res["content"][0]["text"]), env)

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
