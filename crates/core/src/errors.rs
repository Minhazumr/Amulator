//! StructuredError / ErrorEnvelope builders (spec/tools.schema.json).
//! Mirrors src/mcp_server/errors.py.

use serde_json::{json, Value};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

static COUNTER: AtomicU64 = AtomicU64::new(0);

pub fn new_audit_id() -> String {
    let n = COUNTER.fetch_add(1, Ordering::Relaxed);
    let t = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos() as u64)
        .unwrap_or(0);
    format!("aud_{:016x}", t ^ (n.wrapping_mul(0x9e37_79b9_7f4a_7c15)))
}

pub fn make_error_envelope(
    code: &str,
    category: &str,
    retryable: bool,
    mode: &str,
    capability_gap: Option<&str>,
    message: &str,
    hint: &str,
    capability_report: Option<Value>,
    details: Option<Value>,
) -> Value {
    let mut err = json!({
        "code": code,
        "category": category,
        "retryable": retryable,
        "mode": mode,
        "capability_gap": capability_gap,
        "message": message,
        "hint": hint,
        "audit_id": new_audit_id(),
    });
    if let Some(r) = capability_report {
        err["capability_report"] = r;
    }
    if let Some(d) = details {
        err["details"] = d;
    }
    json!({ "ok": false, "error": err })
}

pub fn unimplemented_tool_error(tool: &str, mode: &str, report: Option<Value>) -> Value {
    make_error_envelope(
        "CAPABILITY_UNSUPPORTED",
        "capability",
        false,
        mode,
        Some("stub_unimplemented"),
        &format!("Tool '{tool}' is not implemented yet (render fixture MVP)."),
        "Implemented: install, launch, tree, act, screenshot, logs, assert (render fixture). network/env/snapshot/reset are not.",
        report,
        Some(json!({ "stub": true, "tool": tool })),
    )
}

pub fn invalid_argument_error(message: &str, hint: &str, mode: &str) -> Value {
    make_error_envelope(
        "INVALID_ARGUMENT",
        "validation",
        false,
        mode,
        None,
        message,
        hint,
        None,
        None,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn envelope_shape() {
        let e = unimplemented_tool_error("tree", "none", None);
        assert_eq!(e["ok"], false);
        assert_eq!(e["error"]["code"], "CAPABILITY_UNSUPPORTED");
        let id = e["error"]["audit_id"].as_str().unwrap();
        assert!(id.starts_with("aud_") && id.len() >= 12);
    }
}
