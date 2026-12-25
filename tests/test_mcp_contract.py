"""MCP contract tests: spec/tools.schema.json vs tools/list, error shapes,
idempotency/audit fields, and spec/MCP-API.md cross-checks.

Stdlib only. The server under test is the v0.1 stub (AG-AM-02): initialize +
tools/list, and install/launch/tree/act/screenshot/logs/snapshot/reset/assert
dispatch to the sample/fixture StubRenderSession; network, env, and
network_* assertions return structured CAPABILITY_UNSUPPORTED errors.
Tests that pin stub behaviour say so; they are not proof of spec semantics
(idempotency replay, audit log) that the Python stub does not implement yet.
"""

from __future__ import annotations

import io
import json
import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from _schema_check import validate  # noqa: E402
from mcp_server.errors import invalid_argument_error, unimplemented_tool_error  # noqa: E402
from mcp_server.server import McpStdioServer, run_stdio_server  # noqa: E402
from mcp_server.session_tools import IMPLEMENTED_TOOLS, UNSUPPORTED_STUB_TOOLS  # noqa: E402
from mcp_server.tools import TOOL_NAMES, list_mcp_tools  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "spec" / "tools.schema.json").read_text(encoding="utf-8"))
DEFS = SPEC["$defs"]
API_MD = (ROOT / "spec" / "MCP-API.md").read_text(encoding="utf-8")
SES = "ses_01JF0A9K1XYZ"

FAKE_REPORT = {
    "selected_mode": "none",
    "reason": "Test stub capability report",
    "probed_at": "2026-12-14T16:50:00Z",
    "modes": {
        m: {"available": False, "features": [], "blocker": "CAPABILITY_UNSUPPORTED", "hint": "stub"}
        for m in ("render", "emulator", "device", "atl")
    },
    "unsupported_in_selected_mode": [],
}

# One schema-valid argument object per tool (spec examples, trimmed).
VALID_ARGS = {
    "install": {"apk_path": "./builds/app-debug.apk", "idempotency_key": "inst-1"},
    "launch": {"session_id": SES, "package_name": "com.example.shop"},
    "tree": {"session_id": SES, "format": "diff", "since_rev": 3},
    "act": {"session_id": SES, "action": "type", "text": "qa@example.com",
            "selector": {"resource_id": "email_input", "role": "input"}},
    "screenshot": {"session_id": SES, "format": "webp", "quality": 80},
    "logs": {"session_id": SES, "limit": 50, "level_min": "info"},
    "network": {"session_id": SES, "operation": "list_rules"},
    "env": {"session_id": SES, "timezone": "UTC"},
    "snapshot": {"session_id": SES, "name": "logged_in"},
    "reset": {"session_id": SES, "target": "snapshot", "snapshot_name": "logged_in"},
    "assert": {"session_id": SES, "assertions": [
        {"kind": "text_contains", "selector": {"resource_id": "header_title"},
         "expected_text": "Welcome"}]},
}

MUTATING = {"install", "launch", "act", "network", "env", "snapshot", "reset"}
READ_ONLY = {"tree", "screenshot", "logs", "assert"}


def _taxonomy() -> dict[str, tuple[str, bool]]:
    """Parse the MCP-API.md section 6 table: code -> (category, retryable)."""
    rows = re.findall(r"^\| `([A-Z_]+)` \| `([a-z]+)` \| `(true|false)` \|",
                      API_MD, re.MULTILINE)
    return {code: (cat, retry == "true") for code, cat, retry in rows}


class SchemaSelfConsistencyTests(unittest.TestCase):
    def test_schema_identity_and_tool_surface_freeze(self) -> None:
        self.assertEqual(SPEC["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(SPEC["$id"], "https://amulator.dev/spec/v0.1/tools.schema.json")
        self.assertEqual(DEFS["SpecVersion"]["const"], "0.1")
        names = DEFS["ToolName"]["enum"]
        self.assertEqual(len(names), 11)
        self.assertEqual(len(set(names)), 11)
        self.assertEqual(tuple(names), TOOL_NAMES)
        self.assertEqual(MUTATING | READ_ONLY, set(names))
        self.assertFalse(MUTATING & READ_ONLY)

    def test_every_tool_has_closed_input_and_output_defs(self) -> None:
        for name in TOOL_NAMES:
            for suffix in ("Input", "Output"):
                with self.subTest(tool=name, suffix=suffix):
                    d = DEFS[f"{name.capitalize()}{suffix}"]
                    self.assertEqual(d["type"], "object")
                    self.assertIs(d["additionalProperties"], False)
                    self.assertLessEqual(set(d.get("required", [])), set(d["properties"]))

    def test_every_ref_resolves(self) -> None:
        refs: set[str] = set()

        def walk(node: object) -> None:
            if isinstance(node, dict):
                if "$ref" in node:
                    refs.add(node["$ref"])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(SPEC)
        self.assertTrue(refs)
        for ref in refs:
            self.assertTrue(ref.startswith("#/$defs/"), ref)
            self.assertIn(ref[len("#/$defs/"):], DEFS, ref)

    def test_error_taxonomy_matches_markdown(self) -> None:
        taxonomy = _taxonomy()
        self.assertEqual(set(taxonomy), set(DEFS["ErrorCode"]["enum"]))
        self.assertEqual(len(DEFS["ErrorCode"]["enum"]), len(set(DEFS["ErrorCode"]["enum"])))
        for code, (category, _retry) in taxonomy.items():
            self.assertIn(category, DEFS["ErrorCategory"]["enum"], code)

    def test_idempotency_matrix_in_schema(self) -> None:
        # MCP-API.md section 7: mutating tools accept a key and report replay;
        # read-only tools accept neither.
        for name in TOOL_NAMES:
            inp, out = DEFS[f"{name.capitalize()}Input"], DEFS[f"{name.capitalize()}Output"]
            with self.subTest(tool=name):
                if name in MUTATING:
                    self.assertIn("idempotency_key", inp["properties"])
                    self.assertNotIn("idempotency_key", inp.get("required", []))
                    self.assertIn("idempotency_replayed", out["required"])
                    self.assertEqual(inp["properties"]["idempotency_key"],
                                     {"$ref": "#/$defs/IdempotencyKey"})
                else:
                    self.assertNotIn("idempotency_key", inp["properties"])
                    self.assertNotIn("idempotency_replayed", out["properties"])

    def test_audit_fields_in_schema(self) -> None:
        # Every output carries audit_id/session_id/mode (MCP-API.md section 5).
        for name in TOOL_NAMES:
            out = DEFS[f"{name.capitalize()}Output"]
            with self.subTest(tool=name):
                self.assertLessEqual({"audit_id", "session_id", "mode"}, set(out["required"]))
                self.assertEqual(out["properties"]["audit_id"], {"$ref": "#/$defs/AuditId"})
        audit = DEFS["AuditRecord"]
        self.assertEqual(set(audit["required"]), {
            "seq", "audit_id", "timestamp", "session_id", "actor", "tool", "mode",
            "idempotency_key", "idempotency_replayed", "args_sha256", "args_redacted",
            "redactions_applied", "outcome", "error_code", "duration_ms"})
        self.assertEqual(set(audit["required"]), set(audit["properties"]))
        self.assertRegex("aud_01JF0A9K2M3P", DEFS["AuditId"]["pattern"])
        self.assertRegex(SES, DEFS["SessionId"]["pattern"])
        self.assertRegex("inst-app-debug-v1", DEFS["IdempotencyKey"]["pattern"])
        self.assertNotRegex("bad key!", DEFS["IdempotencyKey"]["pattern"])

    def test_valid_example_inputs_validate(self) -> None:
        self.assertEqual(set(VALID_ARGS), set(TOOL_NAMES))
        for name, args in VALID_ARGS.items():
            with self.subTest(tool=name):
                self.assertEqual(validate(args, DEFS[f"{name.capitalize()}Input"], SPEC), [])
                envelope = {"tool": name, "input": args}
                self.assertEqual(validate(envelope, DEFS["ToolInputEnvelope"], SPEC), [])

    def test_invalid_inputs_are_rejected(self) -> None:
        cases = [
            ("install", {}, "missing required apk_path"),
            ("tree", {"session_id": "not-a-session"}, "session pattern"),
            ("tree", {"session_id": SES, "max_nodes": 99999}, "max_nodes maximum"),
            ("tree", {"session_id": SES, "idempotency_key": "x"}, "read-only takes no key"),
            ("act", {"session_id": SES, "action": "type"}, "type requires text (allOf if/then)"),
            ("act", {"session_id": SES, "action": "explode"}, "action enum"),
            ("reset", {"session_id": SES, "target": "snapshot"}, "snapshot_name required"),
            ("network", {"session_id": SES, "operation": "set_rules"}, "rules required"),
            ("assert", {"session_id": SES, "assertions": []}, "minItems"),
            ("launch", {"package_name": "com.example.shop", "bogus": 1}, "additionalProperties"),
            ("env", {"session_id": SES, "idempotency_key": "bad key!"}, "key pattern"),
        ]
        for tool, args, why in cases:
            with self.subTest(tool=tool, why=why):
                self.assertTrue(validate(args, DEFS[f"{tool.capitalize()}Input"], SPEC), why)

    def test_envelope_tool_input_mismatch_rejected(self) -> None:
        bad = {"tool": "tree", "input": {"apk_path": "./x.apk"}}
        self.assertTrue(validate(bad, DEFS["ToolInputEnvelope"], SPEC))
        self.assertTrue(validate({"tool": "nope", "input": {}}, DEFS["ToolInputEnvelope"], SPEC))


class ToolsListContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = McpStdioServer(probe_fn=lambda: FAKE_REPORT, err_stream=io.StringIO())
        resp = self.server.handle_message({"jsonrpc": "2.0", "id": "list-1", "method": "tools/list"})
        self.assertEqual(resp["id"], "list-1")  # type: ignore[index]
        self.tools = resp["result"]["tools"]  # type: ignore[index]

    def test_tools_list_matches_schema_exactly(self) -> None:
        self.assertEqual([t["name"] for t in self.tools], list(TOOL_NAMES))
        for tool in self.tools:
            name = tool["name"]
            inp = DEFS[f"{name.capitalize()}Input"]
            with self.subTest(tool=name):
                self.assertEqual(set(tool), {"name", "description", "inputSchema"})
                self.assertTrue(tool["description"].strip())
                schema = tool["inputSchema"]
                self.assertEqual(schema["type"], "object")
                self.assertEqual(schema["properties"], inp["properties"])
                self.assertEqual(schema["required"], inp.get("required", []))
                self.assertEqual(schema["additionalProperties"], inp["additionalProperties"])
                self.assertEqual(schema["$defs"], DEFS)
                self.assertEqual(schema["$schema"], SPEC["$schema"])
                json.dumps(tool)  # wire-serializable

    def test_advertised_input_schemas_accept_valid_and_reject_invalid(self) -> None:
        for tool in self.tools:
            with self.subTest(tool=tool["name"]):
                root = {"$defs": tool["inputSchema"]["$defs"]}
                self.assertEqual(
                    validate(VALID_ARGS[tool["name"]], tool["inputSchema"], root), [])
                self.assertTrue(validate({"__bogus__": 1}, tool["inputSchema"], root))

    def test_list_mcp_tools_is_deterministic(self) -> None:
        self.assertEqual(list_mcp_tools(), self.tools)

    def test_doc_schema_registry_parity_and_conditional_required_args(self) -> None:
        doc_tools = re.findall(r"^### 5\.\d+ `([a-z]+)`", API_MD, re.MULTILINE)
        self.assertEqual(doc_tools, list(TOOL_NAMES))
        self.assertEqual(set(IMPLEMENTED_TOOLS) | set(UNSUPPORTED_STUB_TOOLS), set(TOOL_NAMES))
        self.assertFalse(set(IMPLEMENTED_TOOLS) & set(UNSUPPORTED_STUB_TOOLS))

        sections = dict(re.findall(r"^### 5\.\d+ `([a-z]+)`[^\n]*\n(.*?)(?=^### 5\.|\Z)", API_MD, re.MULTILINE | re.DOTALL))
        by_name = {t["name"]: t["inputSchema"] for t in self.tools}
        for name in TOOL_NAMES:
            inp = DEFS[f"{name.capitalize()}Input"]
            self.assertEqual(by_name[name].get("allOf"), inp.get("allOf"), name)
            sec_text = sections[name]
            for req in inp.get("required", []):
                self.assertIn(f"`{req}` *(required", sec_text, (name, req))

        cond_missing = [
            ("act", {"session_id": SES, "action": "type"}),
            ("act", {"session_id": SES, "action": "swipe"}),
            ("act", {"session_id": SES, "action": "keyevent"}),
            ("network", {"session_id": SES, "operation": "set_rules"}),
            ("network", {"session_id": SES, "operation": "remove_rules"}),
            ("reset", {"session_id": SES, "target": "snapshot"}),
        ]
        for tool_name, bad_args in cond_missing:
            with self.subTest(tool=tool_name, args=bad_args):
                root = {"$defs": by_name[tool_name]["$defs"]}
                self.assertTrue(validate(bad_args, by_name[tool_name], root))


class ErrorShapeContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = McpStdioServer(probe_fn=lambda: FAKE_REPORT, err_stream=io.StringIO())

    def _call(self, name: object, arguments: object, req_id: int = 1) -> dict:
        resp = self.server.handle_message({
            "jsonrpc": "2.0", "id": req_id, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}})
        self.assertEqual(resp["jsonrpc"], "2.0")  # type: ignore[index]
        self.assertEqual(resp["id"], req_id)  # type: ignore[index]
        return resp["result"]  # type: ignore[index,return-value]

    def test_every_tool_call_error_envelope_validates(self) -> None:
        # AG-AM-02 stub behaviour, pinned honestly: VALID_ARGS use an unknown
        # session / bare APK, so every tool dispatches to StubSessionRegistry
        # and returns SESSION_NOT_FOUND (or CAPABILITY_UNSUPPORTED for bare APK).
        expected_code = {
            "install": "CAPABILITY_UNSUPPORTED",  # bare .apk, opaque
            "launch": "SESSION_NOT_FOUND", "tree": "SESSION_NOT_FOUND",
            "act": "SESSION_NOT_FOUND", "screenshot": "SESSION_NOT_FOUND",
            "logs": "SESSION_NOT_FOUND", "network": "SESSION_NOT_FOUND",
            "env": "SESSION_NOT_FOUND", "snapshot": "SESSION_NOT_FOUND",
            "reset": "SESSION_NOT_FOUND", "assert": "SESSION_NOT_FOUND",
        }
        taxonomy = _taxonomy()
        audit_ids = set()
        for i, name in enumerate(TOOL_NAMES):
            with self.subTest(tool=name):
                result = self._call(name, VALID_ARGS[name], req_id=100 + i)
                self.assertIs(result["isError"], True)
                envelope = result["structuredContent"]
                self.assertEqual(validate(envelope, DEFS["ErrorEnvelope"], SPEC), [])
                self.assertEqual(json.loads(result["content"][0]["text"]), envelope)
                err = envelope["error"]
                self.assertEqual(err["code"], expected_code[name])
                self.assertEqual((err["category"], err["retryable"]),
                                 taxonomy[err["code"]])
                self.assertEqual(err["mode"], "render")
                if name == "install":
                    self.assertEqual(err["capability_gap"], "robolectric_classpath")
                    self.assertEqual(
                        validate(err["capability_report"],
                                 DEFS["CapabilityReport"], SPEC), [])
                audit_ids.add(err["audit_id"])
        self.assertEqual(len(audit_ids), len(TOOL_NAMES))  # fresh audit_id per call

    def test_unknown_tool_and_bad_arguments_are_invalid_argument(self) -> None:
        taxonomy = _taxonomy()
        for name, args in [("nonexistent_tool", {}), (None, {}), ("tree", ["not", "object"]),
                           ("tree", "text")]:
            with self.subTest(name=name, args=args):
                result = self._call(name, args)
                self.assertIs(result["isError"], True)
                envelope = result["structuredContent"]
                self.assertEqual(validate(envelope, DEFS["ErrorEnvelope"], SPEC), [])
                err = envelope["error"]
                self.assertEqual(err["code"], "INVALID_ARGUMENT")
                self.assertEqual((err["category"], err["retryable"]), taxonomy["INVALID_ARGUMENT"])
                self.assertIsNone(err["capability_gap"])

    def test_error_builders_produce_schema_valid_envelopes(self) -> None:
        for envelope in (unimplemented_tool_error("tree", mode="render"),
                         invalid_argument_error("bad", "fix it", mode="device")):
            self.assertEqual(validate(envelope, DEFS["ErrorEnvelope"], SPEC), [])
            # StructuredError is closed: no idempotency_replayed leaks into errors.
            self.assertNotIn("idempotency_replayed", envelope["error"])

    def test_idempotency_key_does_not_fake_replay_in_stub(self) -> None:
        # Spec section 7 replay is NOT implemented; a repeated key must not
        # return a cached success or idempotency_replayed. Pin that honesty.
        args = dict(VALID_ARGS["install"])
        first = self._call("install", args, req_id=201)["structuredContent"]
        second = self._call("install", args, req_id=202)["structuredContent"]
        for envelope in (first, second):
            self.assertIs(envelope["ok"], False)
            self.assertNotIn("idempotency_replayed", envelope)
            self.assertNotIn("idempotency_replayed", envelope["error"])
        self.assertNotEqual(first["error"]["audit_id"], second["error"]["audit_id"])

    def test_jsonrpc_level_errors_and_ping(self) -> None:
        resp = self.server.handle_message({"jsonrpc": "2.0", "id": 7, "method": "nope/nope"})
        self.assertEqual(resp["error"]["code"], -32601)  # type: ignore[index]
        resp = self.server.handle_message({"id": 8, "method": "tools/list"})
        self.assertEqual(resp["error"]["code"], -32600)  # type: ignore[index]
        resp = self.server.handle_message({"jsonrpc": "2.0", "id": 9})
        self.assertEqual(resp["error"]["code"], -32600)  # type: ignore[index]
        resp = self.server.handle_message({"jsonrpc": "2.0", "id": 10, "method": "ping"})
        self.assertEqual(resp["result"], {})  # type: ignore[index]
        self.assertIsNone(self.server.handle_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_initialize_capability_report_validates(self) -> None:
        resp = self.server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                           "params": {"protocolVersion": "2025-03-26"}})
        result = resp["result"]  # type: ignore[index]
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertTrue(result["serverInfo"]["name"])
        self.assertIs(result["_meta"]["stub"], True)
        report = result["capabilities"]["experimental"]["amulator/capabilities"]
        self.assertEqual(validate(report, DEFS["CapabilityReport"], SPEC), [])
        self.assertEqual(report, result["_meta"]["capability_report"])

    def test_stdio_parse_error_is_jsonrpc_error_not_crash(self) -> None:
        stdin = io.StringIO("this is not json\n" + json.dumps(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n")
        stdout = io.StringIO()
        rc = run_stdio_server(stdin, stdout, io.StringIO(), probe_fn=lambda: FAKE_REPORT)
        self.assertEqual(rc, 0)
        lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual(lines[0]["error"]["code"], -32700)
        self.assertIsNone(lines[0]["id"])
        self.assertEqual(len(lines[1]["result"]["tools"]), 11)


if __name__ == "__main__":
    unittest.main()
