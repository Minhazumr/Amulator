//! Selector resolution (port of src/render_bridge/selector.py).
//! `regex` text_match is honestly unsupported in the fixture engine.

use super::tree::flatten;
use serde_json::{json, Value};

#[derive(Debug)]
pub struct ToolError {
    pub code: &'static str,
    pub category: &'static str,
    pub retryable: bool,
    pub message: String,
    pub hint: String,
    pub details: Option<Value>,
}

impl ToolError {
    pub fn new(code: &'static str, category: &'static str, message: String, hint: &str) -> Self {
        Self {
            retryable: matches!(code, "ELEMENT_NOT_FOUND" | "ELEMENT_NOT_ACTIONABLE" | "LAUNCH_FAILED"),
            code,
            category,
            message,
            hint: hint.into(),
            details: None,
        }
    }
    pub fn invalid(message: String, hint: &str) -> Self {
        Self::new("INVALID_ARGUMENT", "validation", message, hint)
    }
}

fn text_match(value: Option<&str>, wanted: &str, mode: &str) -> Result<bool, ToolError> {
    // Validate mode before the value check (AM-03 parity with Python):
    // regex/unknown mode is a structured error even on text-less nodes,
    // never masked as ELEMENT_NOT_FOUND and never a crash.
    match mode {
        "exact" => Ok(value == Some(wanted)),
        "contains" => Ok(value.map(|v| v.contains(wanted)).unwrap_or(false)),
        "regex" => Err(ToolError::new(
            "CAPABILITY_UNSUPPORTED",
            "capability",
            "text_match=regex is not supported by the render fixture engine.".into(),
            "Use exact or contains matching.",
        )),
        other => Err(ToolError::invalid(
            format!("Unknown text_match '{other}'."),
            "Use exact|contains|regex.",
        )),
    }
}

fn matches(node: &Value, sel: &Value) -> Result<bool, ToolError> {
    if let Some(r) = sel.get("node_ref").and_then(Value::as_str) {
        if node["ref"].as_str() != Some(r) {
            return Ok(false);
        }
    }
    if let Some(want) = sel.get("resource_id").and_then(Value::as_str) {
        let rid = node.get("resource_id").and_then(Value::as_str).unwrap_or("");
        if rid != want && rid.rsplit('/').next() != Some(want) {
            return Ok(false);
        }
    }
    for (field, mode_field) in [("text", "text_match"), ("content_desc", "content_desc_match")] {
        if let Some(want) = sel.get(field).and_then(Value::as_str) {
            let mode = sel.get(mode_field).and_then(Value::as_str).unwrap_or("exact");
            if !text_match(node.get(field).and_then(Value::as_str), want, mode)? {
                return Ok(false);
            }
        }
    }
    for field in ["role", "class_name"] {
        if let Some(want) = sel.get(field).and_then(Value::as_str) {
            if node.get(field).and_then(Value::as_str) != Some(want) {
                return Ok(false);
            }
        }
    }
    let state = &node["state"];
    if sel.get("must_be_visible").and_then(Value::as_bool).unwrap_or(true)
        && state["visible"] != true
    {
        return Ok(false);
    }
    if sel.get("must_be_enabled").and_then(Value::as_bool).unwrap_or(false)
        && state["enabled"] != true
    {
        return Ok(false);
    }
    Ok(true)
}

pub fn find_all<'a>(root: &'a Value, sel: &Value) -> Result<Vec<&'a Value>, ToolError> {
    if !sel.is_object() || sel.as_object().map(|o| o.is_empty()).unwrap_or(true) {
        return Err(ToolError::invalid(
            "Empty selector.".into(),
            "Provide at least one selector field.",
        ));
    }
    let mut candidates = Vec::new();
    if let Some(within) = sel.get("within") {
        let scope = resolve(root, within)?;
        flatten(scope, &mut candidates);
        candidates.remove(0); // descendants only
    } else {
        flatten(root, &mut candidates);
    }
    let mut out = Vec::new();
    for n in candidates {
        if matches(n, sel)? {
            out.push(n);
        }
    }
    Ok(out)
}

pub fn resolve<'a>(root: &'a Value, sel: &Value) -> Result<&'a Value, ToolError> {
    let found = find_all(root, sel)?;
    if found.is_empty() {
        let mut e = ToolError::new(
            "ELEMENT_NOT_FOUND",
            "selector",
            "Selector matched 0 nodes.".into(),
            "Re-read the tree (refs may be stale after an action) and retry.",
        );
        e.details = Some(json!({"match_count": 0}));
        return Err(e);
    }
    if let Some(i) = sel.get("index").and_then(Value::as_u64) {
        return found.get(i as usize).copied().ok_or_else(|| {
            let mut e = ToolError::new(
                "ELEMENT_NOT_FOUND",
                "selector",
                format!("Selector index {i} out of range ({} matches).", found.len()),
                "Use an index within the match count, or narrow the selector.",
            );
            e.details = Some(json!({"match_count": found.len()}));
            e
        });
    }
    if found.len() > 1 {
        let mut e = ToolError::new(
            "AMBIGUOUS_SELECTOR",
            "selector",
            format!("Selector matched {} nodes without an index.", found.len()),
            "Add `index`, a `within` ancestor, or a more specific field.",
        );
        e.details = Some(json!({"match_count": found.len(),
            "sample_refs": found.iter().take(5).map(|n| n["ref"].clone()).collect::<Vec<_>>()}));
        return Err(e);
    }
    Ok(found[0])
}

pub fn require_actionable(node: &Value, action: &str) -> Result<(), ToolError> {
    let state = &node["state"];
    let b = &node["bounds"];
    let zero = b["right"].as_i64().unwrap_or(0) <= b["left"].as_i64().unwrap_or(0)
        || b["bottom"].as_i64().unwrap_or(0) <= b["top"].as_i64().unwrap_or(0);
    let problem = if state["visible"] != true || zero {
        Some("node is not visible / has zero area")
    } else if matches!(action, "tap" | "long_press" | "double_tap") && state["enabled"] != true {
        Some("node is disabled")
    } else if matches!(action, "tap" | "long_press" | "double_tap") && state["clickable"] != true {
        // AM-03: spec ELEMENT_NOT_ACTIONABLE covers not-clickable.
        Some("node is not clickable")
    } else if matches!(action, "type" | "clear") && state["editable"] != true {
        Some("node is not editable")
    } else if matches!(action, "scroll" | "swipe") && state["scrollable"] != true {
        Some("node is not scrollable")
    } else {
        None
    };
    match problem {
        None => Ok(()),
        Some(p) => {
            let mut e = ToolError::new(
                "ELEMENT_NOT_ACTIONABLE",
                "selector",
                format!("Cannot {action}: {p}."),
                "Pick an actionable node, or escalate the flow to emulator/device.",
            );
            e.details = Some(json!({"ref": node["ref"]}));
            Err(e)
        }
    }
}
