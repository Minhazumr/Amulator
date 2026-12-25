"""Agent error-clarity validator: every MCP error needs code+message+next action.

Tool errors carry the next action in ``error.hint`` (StructuredError);
JSON-RPC protocol errors carry it in ``error.data.hint``. A hint must be
non-empty, not a placeholder, distinct from the message, and phrased as
an action the agent can take next -- a bare code/message leaves an agent
guessing how to recover.

Run: ``PYTHONPATH=src python3 -m mcp_server.error_clarity`` drives the
server through error-inducing calls and exits 1 listing unclear errors.
"""

from __future__ import annotations

import io
import json
import re
import sys
from typing import Any

_PLACEHOLDERS = frozenset({"stub", "fix", "retry", "todo", "n/a", "unknown", "error", "none"})
# Imperative verbs a recovery hint may start/contain; broad on purpose --
# the check rejects noun-only/placeholder hints, not wording style.
_ACTION_VERBS = frozenset({
    "accept", "add", "attach", "call", "check", "choose", "close", "correct",
    "create", "delete", "enable", "ensure", "enter", "fix", "free", "grant",
    "include", "inspect", "install", "launch", "list", "omit", "open", "pass",
    "provide", "re-read", "read", "reconnect", "remove", "request", "restart",
    "retry", "run", "select", "send", "set", "specify", "start", "stop",
    "supply", "switch", "take", "try", "update", "use", "verify", "wait",
})
_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]+$")
_MIN_MESSAGE = 8
_MIN_HINT = 12


def _check_text(field: str, value: Any, minimum: int, problems: list[str]) -> str:
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{field} missing or empty")
        return ""
    text = value.strip()
    if len(text) < minimum:
        problems.append(f"{field} too short to act on: {text!r}")
    if text.lower().strip(".") in _PLACEHOLDERS:
        problems.append(f"{field} is a placeholder: {text!r}")
    return text


def _check_hint(message: str, hint: Any, problems: list[str]) -> None:
    text = _check_text("hint (next action)", hint, _MIN_HINT, problems)
    if not text:
        return
    if message and text.lower() == message.lower():
        problems.append("hint repeats message; no distinct next action")
    words = {w.strip(".,;:()/'\"").lower() for w in re.split(r"[\s/]+", text)}
    if not words & _ACTION_VERBS:
        problems.append(f"hint names no action verb: {text!r}")


def validate_structured_error(envelope: Any) -> list[str]:
    """Problems with a tool ErrorEnvelope ({ok:false, error:StructuredError})."""
    if not isinstance(envelope, dict) or envelope.get("ok") is not False:
        return ["not an error envelope (ok is not false)"]
    err = envelope.get("error")
    if not isinstance(err, dict):
        return ["error missing or not an object"]
    problems: list[str] = []
    code = err.get("code")
    if not isinstance(code, str) or not _CODE_RE.match(code):
        problems.append(f"code missing or not a stable SCREAMING_SNAKE code: {code!r}")
    message = _check_text("message", err.get("message"), _MIN_MESSAGE, problems)
    _check_hint(message, err.get("hint"), problems)
    return problems


def validate_jsonrpc_error(response: Any) -> list[str]:
    """Problems with a JSON-RPC error response; next action in error.data.hint."""
    if not isinstance(response, dict) or not isinstance(response.get("error"), dict):
        return ["not a JSON-RPC error response"]
    err = response["error"]
    problems: list[str] = []
    if not isinstance(err.get("code"), int):
        problems.append(f"code missing or not an integer: {err.get('code')!r}")
    message = _check_text("message", err.get("message"), _MIN_MESSAGE, problems)
    data = err.get("data")
    _check_hint(message, data.get("hint") if isinstance(data, dict) else None, problems)
    return problems


_FAKE_REPORT = {
    "selected_mode": "render", "reason": "error-clarity validator (stub)",
    "probed_at": "2026-12-21T00:00:00Z",
    "modes": {m: {"available": m == "render", "features": [],
                  "blocker": None if m == "render" else "CAPABILITY_UNSUPPORTED",
                  "hint": None if m == "render" else "stub"}
              for m in ("render", "emulator", "device", "atl")},
    "unsupported_in_selected_mode": [],
}


def audit_server(server: Any) -> list[tuple[str, list[str]]]:
    """Drive error paths on a McpStdioServer; [(case, problems)] for all cases."""
    cases: list[tuple[str, list[str]]] = []

    def rpc(label: str, msg: dict[str, Any]) -> Any:
        resp = server.handle_message(msg)
        cases.append((label, validate_jsonrpc_error(resp)))
        return resp

    def tool(label: str, name: str, args: Any, req_id: int) -> Any:
        resp = server.handle_message({
            "jsonrpc": "2.0", "id": req_id, "method": "tools/call",
            "params": {"name": name, "arguments": args}})
        env = resp["result"]["structuredContent"]
        cases.append((label, validate_structured_error(env)))
        return env

    rpc("rpc:invalid-request", {"id": 1, "method": "tools/list"})
    rpc("rpc:missing-method", {"jsonrpc": "2.0", "id": 2})
    rpc("rpc:method-not-found", {"jsonrpc": "2.0", "id": 3, "method": "nope/nope"})
    rpc("rpc:invalid-params", {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                               "params": "not-an-object"})
    launch = server.handle_message({
        "jsonrpc": "2.0", "id": 5, "method": "tools/call",
        "params": {"name": "launch", "arguments": {"package_name": "sample"}}})
    sid = launch["result"]["structuredContent"]["output"]["session_id"]
    tool("tool:unknown-tool", "nope", {}, 6)
    tool("tool:args-not-object", "tree", ["x"], 7)
    tool("tool:session-not-found", "tree", {"session_id": "ses_missing01"}, 8)
    tool("tool:network-unsupported", "network",
         {"session_id": sid, "operation": "list_rules"}, 9)
    tool("tool:env-unsupported", "env", {"session_id": sid, "locale": "en-US"}, 10)
    tool("tool:bare-apk", "install", {"apk_path": "/tmp/app.apk"}, 11)
    tool("tool:element-not-found", "act",
         {"session_id": sid, "action": "tap", "selector": {"resource_id": "missing"}}, 12)
    tool("tool:webp-unsupported", "screenshot", {"session_id": sid, "format": "webp"}, 13)
    tool("tool:snapshot-not-found", "reset",
         {"session_id": sid, "target": "snapshot", "snapshot_name": "missing"}, 14)
    return cases


def audit_parse_error() -> list[str]:
    from .server import run_stdio_server
    stdout = io.StringIO()
    run_stdio_server(io.StringIO("this is not json\n"), stdout, io.StringIO(),
                     probe_fn=lambda: _FAKE_REPORT)
    return validate_jsonrpc_error(json.loads(stdout.getvalue().splitlines()[0]))


def main() -> int:
    from .server import McpStdioServer
    server = McpStdioServer(probe_fn=lambda: _FAKE_REPORT, err_stream=io.StringIO())
    cases = audit_server(server) + [("rpc:parse-error", audit_parse_error())]
    failed = 0
    for label, problems in cases:
        if problems:
            failed += 1
            print(f"FAIL {label}: {'; '.join(problems)}")
        else:
            print(f"ok   {label}")
    print(f"error-clarity: {len(cases) - failed}/{len(cases)} clear")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
