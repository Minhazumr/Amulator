//! MCP stdio server: initialize, ping, tools/list (11 tools).
//! install/launch/tree/act/screenshot/logs/assert run against the render
//! fixture engine (sample fixture, not real Android/Robolectric);
//! network/env/snapshot/reset return structured unimplemented errors.
//! Headless: no webview linked (ADR-001 G3). Stdout = protocol only.

use amulator_core::errors::{invalid_argument_error, unimplemented_tool_error};
use amulator_core::render::{fixture_report, RenderEngine, IMPLEMENTED};
use amulator_core::{list_mcp_tools, TOOL_NAMES};
use serde_json::{json, Value};

pub use amulator_core::state::PROTOCOL_VERSION;

pub struct McpServer {
    tools: Vec<Value>,
    last_report: Option<Value>,
    engine: RenderEngine,
}

impl Default for McpServer {
    fn default() -> Self {
        Self::new()
    }
}

impl McpServer {
    pub fn new() -> Self {
        Self {
            tools: list_mcp_tools().expect("embedded spec must yield 11 tools"),
            last_report: None,
            engine: RenderEngine::new(),
        }
    }

    fn report(&mut self) -> Value {
        if self.last_report.is_none() {
            self.last_report = Some(fixture_report());
        }
        self.last_report.clone().unwrap()
    }

    /// Handle one JSON-RPC message; None = notification, no response.
    pub fn handle_message(&mut self, msg: &Value) -> Option<Value> {
        if msg.get("jsonrpc").and_then(Value::as_str) != Some("2.0") {
            return Some(rpc_error(msg.get("id").cloned(), -32600, "Invalid Request",
                "Send a JSON object with \"jsonrpc\": \"2.0\", an \"id\", and a \"method\"."));
        }
        let id = msg.get("id").cloned()?;
        let Some(method) = msg.get("method").and_then(Value::as_str) else {
            return Some(rpc_error(Some(id), -32600, "Invalid Request: missing method",
                "Set method to initialize, ping, tools/list, or tools/call."));
        };
        match method {
            "initialize" => {
                let report = fixture_report();
                self.last_report = Some(report.clone());
                Some(rpc_result(
                    id,
                    json!({
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {
                            "tools": {"listChanged": false},
                            "experimental": {"amulator/capabilities": report},
                        },
                        "serverInfo": {"name": "amulator", "version": "0.1.0-spike"},
                        "_meta": {"capability_report": report, "stub": false,
                                  "render_engine": "rust-fixture",
                                  "is_sample_data": true,
                                  "implemented_tools": IMPLEMENTED},
                    }),
                ))
            }
            "ping" => Some(rpc_result(id, json!({}))),
            "tools/list" => Some(rpc_result(id, json!({"tools": self.tools}))),
            "tools/call" => Some(self.tools_call(id, msg.get("params"))),
            other => Some(rpc_error(
                Some(id),
                -32601,
                &format!("Method not found: {other}"),
                "Use initialize, ping, tools/list, or tools/call; \
                 call tools/list to see the 11 tool names.",
            )),
        }
    }

    fn tools_call(&mut self, id: Value, params: Option<&Value>) -> Value {
        let Some(params) = params.filter(|p| p.is_object()) else {
            return rpc_error(Some(id), -32602, "Invalid params: expected object",
                "Pass params as an object: {\"name\": <tool>, \"arguments\": {...}}.");
        };
        let tool = params.get("name").and_then(Value::as_str);
        let args = params.get("arguments").cloned().unwrap_or_else(|| json!({}));
        let report = self.report();
        let mode = report["selected_mode"].as_str().unwrap_or("none").to_string();
        let (is_error, envelope) = match tool {
            Some(t) if IMPLEMENTED.contains(&t) && args.is_object() => {
                match self.engine.call(t, &args) {
                    Ok(output) => (false, json!({"ok": true, "tool": t, "output": output})),
                    Err(envelope) => (true, envelope),
                }
            }
            Some(t) if TOOL_NAMES.contains(&t) && args.is_object() => {
                (true, unimplemented_tool_error(t, &mode, Some(report)))
            }
            Some(t) if TOOL_NAMES.contains(&t) => (true, invalid_argument_error(
                &format!("Tool '{t}' arguments must be a JSON object."),
                "Pass an object in params.arguments.",
                &mode,
            )),
            other => (true, invalid_argument_error(
                &format!("Unknown tool '{}'.", other.unwrap_or("")),
                &format!("Call tools/list; valid tools are: {}.", TOOL_NAMES.join(", ")),
                &mode,
            )),
        };
        rpc_result(
            id,
            json!({
                "isError": is_error,
                "content": [{"type": "text", "text": envelope.to_string()}],
                "structuredContent": envelope,
            }),
        )
    }
}

fn rpc_result(id: Value, result: Value) -> Value {
    json!({"jsonrpc": "2.0", "id": id, "result": result})
}

// data.hint = next action, mirroring StructuredError.hint for tool errors,
// so an agent never gets a bare code/message with no recovery step.
fn rpc_error(id: Option<Value>, code: i64, message: &str, hint: &str) -> Value {
    json!({"jsonrpc": "2.0", "id": id.unwrap_or(Value::Null),
           "error": {"code": code, "message": message, "data": {"hint": hint}}})
}

pub fn parse_error(message: &str) -> Value {
    rpc_error(None, -32700, &format!("Parse error: {message}"),
              "Send one valid JSON object per line (newline-delimited JSON-RPC).")
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn initialize_tools_list_and_stub_error() {
        let mut s = McpServer::new();
        let init = s
            .handle_message(&json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}))
            .unwrap();
        assert_eq!(init["result"]["protocolVersion"], PROTOCOL_VERSION);
        assert!(init["result"]["_meta"]["capability_report"]["modes"].is_object());
        let list = s
            .handle_message(&json!({"jsonrpc":"2.0","id":2,"method":"tools/list"}))
            .unwrap();
        assert_eq!(list["result"]["tools"].as_array().unwrap().len(), 11);
        let call = s
            .handle_message(&json!({"jsonrpc":"2.0","id":3,"method":"tools/call",
                "params":{"name":"tree","arguments":{"session_id":"ses_12345678"}}}))
            .unwrap();
        assert_eq!(call["result"]["isError"], true);
        assert_eq!(
            call["result"]["structuredContent"]["error"]["code"],
            "SESSION_NOT_FOUND"
        );
        let stub = s
            .handle_message(&json!({"jsonrpc":"2.0","id":4,"method":"tools/call",
                "params":{"name":"network","arguments":{"session_id":"ses_12345678","operation":"list_rules"}}}))
            .unwrap();
        assert_eq!(
            stub["result"]["structuredContent"]["error"]["code"],
            "CAPABILITY_UNSUPPORTED"
        );
        // JSON-RPC errors carry a next action in error.data.hint.
        let bad = s
            .handle_message(&json!({"jsonrpc":"2.0","id":5,"method":"nope/nope"}))
            .unwrap();
        assert_eq!(bad["error"]["code"], -32601);
        assert!(bad["error"]["data"]["hint"].as_str().unwrap().contains("tools/list"));
        assert!(parse_error("x")["error"]["data"]["hint"].as_str().unwrap().contains("Send"));
        // Notification: no response.
        assert!(s
            .handle_message(&json!({"jsonrpc":"2.0","method":"notifications/initialized"}))
            .is_none());
    }
}
