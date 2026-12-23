//! Exact 11-tool registry loaded from spec/tools.schema.json (embedded).
//! Mirrors src/mcp_server/tools.py; schema stays the single source.

use serde_json::{json, Value};

pub const TOOL_NAMES: [&str; 11] = [
    "install", "launch", "tree", "act", "screenshot", "logs", "network", "env", "snapshot",
    "reset", "assert",
];

const SCHEMA: &str = include_str!("../../../spec/tools.schema.json");

pub fn list_mcp_tools() -> Result<Vec<Value>, String> {
    let spec: Value = serde_json::from_str(SCHEMA).map_err(|e| e.to_string())?;
    let defs = spec.get("$defs").cloned().unwrap_or_else(|| json!({}));
    let spec_names: Vec<&str> = defs["ToolName"]["enum"]
        .as_array()
        .map(|a| a.iter().filter_map(Value::as_str).collect())
        .unwrap_or_default();
    if spec_names != TOOL_NAMES {
        return Err(format!(
            "Spec ToolName mismatch: expected {TOOL_NAMES:?}, got {spec_names:?}"
        ));
    }
    let mut tools = Vec::with_capacity(11);
    for name in TOOL_NAMES {
        let key = format!("{}Input", capitalize(name));
        let input = &defs[&key];
        if input.is_null() {
            return Err(format!("Missing $defs/{key} in spec"));
        }
        let mut input_schema = json!({
            "$schema": spec.get("$schema").cloned()
                .unwrap_or_else(|| json!("https://json-schema.org/draft/2020-12/schema")),
            "type": "object",
            "properties": input.get("properties").cloned().unwrap_or_else(|| json!({})),
            "required": input.get("required").cloned().unwrap_or_else(|| json!([])),
            "additionalProperties": input.get("additionalProperties")
                .cloned().unwrap_or_else(|| json!(false)),
            "$defs": defs,
        });
        if let Some(all_of) = input.get("allOf") {
            input_schema["allOf"] = all_of.clone();
        }
        tools.push(json!({
            "name": name,
            "description": input.get("description").cloned()
                .unwrap_or_else(|| json!(format!("Amulator '{name}' tool (stub)."))),
            "inputSchema": input_schema,
        }));
    }
    Ok(tools)
}

fn capitalize(s: &str) -> String {
    let mut c = s.chars();
    match c.next() {
        Some(f) => f.to_ascii_uppercase().to_string() + c.as_str(),
        None => String::new(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn eleven_tools_in_spec_order() {
        let tools = list_mcp_tools().unwrap();
        let names: Vec<&str> = tools.iter().filter_map(|t| t["name"].as_str()).collect();
        assert_eq!(names, TOOL_NAMES);
        assert!(tools.iter().all(|t| t["inputSchema"]["type"] == "object"));
    }

    #[test]
    fn preserves_all_of_conditional_schemas() {
        let spec: Value = serde_json::from_str(SCHEMA).unwrap();
        let defs = &spec["$defs"];
        let tools = list_mcp_tools().unwrap();
        let mut with_all_of = Vec::new();
        for tool in &tools {
            let name = tool["name"].as_str().unwrap();
            let key = format!("{}Input", capitalize(name));
            assert_eq!(tool["inputSchema"].get("allOf"), defs[&key].get("allOf"), "{name}");
            if tool["inputSchema"].get("allOf").is_some() {
                with_all_of.push(name);
            }
        }
        assert_eq!(with_all_of, vec!["act", "network", "reset"]);
    }
}
