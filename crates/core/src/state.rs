//! App state snapshot for the GUI: one JSON shape the Fluent frontend
//! renders. Honesty: no driver/runner exists yet, so `session` is null
//! and `results` is empty — the GUI must show that, not sample data,
//! once it is connected to this core. MCP tools are stubs.

use crate::probe::probe_capabilities;
use crate::time::now_rfc3339;
use crate::tools::TOOL_NAMES;
use serde_json::{json, Value};

pub const PROTOCOL_VERSION: &str = "2025-03-26";
pub const RESULT_STATUSES: [&str; 3] = ["failed", "passed", "not-run"];

/// Group counts for a results list; unknown statuses count as not-run
/// rather than being silently dropped or shown as passed.
pub fn result_counts(results: &[Value]) -> Value {
    let mut counts = [0usize; 3];
    for r in results {
        match r.get("status").and_then(Value::as_str) {
            Some("failed") => counts[0] += 1,
            Some("passed") => counts[1] += 1,
            _ => counts[2] += 1,
        }
    }
    json!({"failed": counts[0], "passed": counts[1], "not_run": counts[2],
           "total": results.len()})
}

pub fn app_state() -> Value {
    app_state_with(probe_capabilities(), Vec::new())
}

pub fn app_state_with(capability: Value, results: Vec<Value>) -> Value {
    let counts = result_counts(&results);
    json!({
        "schema": 1,
        "generated_at": now_rfc3339(),
        "source": "core",
        "capability": capability,
        "mcp": {
            "transport": "stdio",
            "protocol_version": PROTOCOL_VERSION,
            "stub": true,
            "tools": TOOL_NAMES,
            "tool_count": TOOL_NAMES.len(),
            "note": "Headless MCP binary is separate from the GUI; tools return structured stub errors until drivers land.",
        },
        "session": null,
        "results": results,
        "result_counts": counts,
        "limits": [
            "Preview (render) is not real Android.",
            "Full Android (emulator) needs hardware virtualization; no silent slow fallback.",
            "A real device has no VM snapshots.",
            "No session driver or test runner is implemented yet.",
        ],
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn state_is_honest_and_empty() {
        let s = app_state_with(json!({"selected_mode": "none", "modes": {}}), vec![]);
        assert_eq!(s["source"], "core");
        assert!(s["session"].is_null());
        assert_eq!(s["results"].as_array().unwrap().len(), 0);
        assert_eq!(s["result_counts"]["total"], 0);
        assert_eq!(s["mcp"]["tool_count"], 11);
        assert_eq!(s["mcp"]["stub"], true);
        assert!(s["limits"][0].as_str().unwrap().contains("not real Android"));
    }

    #[test]
    fn counts_group_and_never_inflate_passed() {
        let r = vec![
            json!({"id": "a", "status": "passed"}),
            json!({"id": "b", "status": "failed"}),
            json!({"id": "c", "status": "not-run"}),
            json!({"id": "d", "status": "bogus"}),
            json!({"id": "e"}),
        ];
        let c = result_counts(&r);
        assert_eq!(c, json!({"failed": 1, "passed": 1, "not_run": 3, "total": 5}));
    }
}
