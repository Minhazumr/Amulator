"""Newline-delimited JSON-RPC 2.0 MCP stdio server stub."""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, TextIO

from capability_probe import probe_capabilities

from .errors import invalid_argument_error, unimplemented_tool_error
from .session_tools import IMPLEMENTED_TOOLS, StubSessionRegistry
from .tools import TOOL_NAMES, list_mcp_tools


PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "amulator-stub", "version": "0.1.0-stub"}


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class McpStdioServer:
    """MCP stdio stub: initialize, tools/list (11 tools), structured errors.

    AM-02: install/launch/tree/act/screenshot/snapshot/reset dispatch to
    StubRenderSession (sample/fixture data, labelled stub); logs/network/
    env/assert stay structured-unimplemented. No Android executes.
    """

    def __init__(
        self,
        probe_fn: Callable[[], dict[str, Any]] | None = None,
        err_stream: TextIO | None = None,
    ) -> None:
        self._probe_fn = probe_fn or probe_capabilities
        self._err = err_stream or sys.stderr
        self._tools = list_mcp_tools()
        self._last_report: dict[str, Any] | None = None
        self._sessions = StubSessionRegistry()

    def _get_capability_report(self) -> dict[str, Any]:
        if self._last_report is None:
            self._last_report = self._probe_fn()
        return self._last_report

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Process a single JSON-RPC 2.0 message; return response dict or None for notifications."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return _jsonrpc_error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")

        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") or {}

        # Notifications have no 'id' and expect no response.
        if req_id is None:
            return None

        if not isinstance(method, str):
            return _jsonrpc_error(req_id, -32600, "Invalid Request: missing method")

        if method == "initialize":
            report = self._probe_fn()
            self._last_report = report
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "experimental": {
                            "amulator/capabilities": report,
                        },
                    },
                    "serverInfo": SERVER_INFO,
                    "_meta": {
                        "capability_report": report,
                        "stub": True,
                        "is_sample_data": True,
                        "implemented_tools": list(IMPLEMENTED_TOOLS),
                    },
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": self._tools})

        if method == "tools/call":
            return self._handle_tools_call(req_id, params)

        return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")

    def _handle_tools_call(self, req_id: Any, params: Any) -> dict[str, Any]:
        if not isinstance(params, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params: expected object")

        tool_name = params.get("name")
        arguments = params.get("arguments", {})
        report = self._get_capability_report()
        mode = report.get("selected_mode", "none")

        is_error = True
        if not isinstance(tool_name, str) or tool_name not in TOOL_NAMES:
            envelope = invalid_argument_error(
                message=f"Unknown tool '{tool_name}'.",
                hint=f"Call tools/list; valid tools are: {', '.join(TOOL_NAMES)}.",
                mode=mode,
            )
        elif not isinstance(arguments, dict):
            envelope = invalid_argument_error(
                message=f"Tool '{tool_name}' arguments must be a JSON object.",
                hint="Pass an object in params.arguments.",
                mode=mode,
            )
        elif tool_name in IMPLEMENTED_TOOLS:
            is_error, envelope = self._sessions.call(
                tool_name, arguments, report)
        else:
            envelope = unimplemented_tool_error(
                tool_name=tool_name,
                mode=mode,
                capability_report=report,
            )

        return _jsonrpc_result(
            req_id,
            {
                "isError": is_error,
                "content": [{"type": "text", "text": json.dumps(envelope)}],
                "structuredContent": envelope,
            },
        )


def run_stdio_server(
    in_stream: TextIO | None = None,
    out_stream: TextIO | None = None,
    err_stream: TextIO | None = None,
    probe_fn: Callable[[], dict[str, Any]] | None = None,
) -> int:
    """Run newline-delimited JSON-RPC 2.0 loop until EOF."""
    stdin = in_stream or sys.stdin
    stdout = out_stream or sys.stdout
    stderr = err_stream or sys.stderr
    server = McpStdioServer(probe_fn=probe_fn, err_stream=stderr)

    for raw_line in stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = _jsonrpc_error(None, -32700, f"Parse error: {exc.msg}")
            stdout.write(json.dumps(resp) + "\n")
            stdout.flush()
            continue

        resp = server.handle_message(msg)
        if resp is not None:
            stdout.write(json.dumps(resp) + "\n")
            stdout.flush()

    return 0
