//! logs + assert operations for a render-fixture session.

use super::selector::{find_all, ToolError};
use super::session::Session;
use super::tree::REDACTED;
use serde_json::{json, Value};
use std::time::Instant;

const LEVELS: [&str; 6] = ["verbose", "debug", "info", "warn", "error", "fatal"];

impl Session {
    pub fn logs(&mut self, args: &Value) -> Result<Value, ToolError> {
        self.require_launched()?;
        let min = LEVELS.iter().position(|l| *l == args.get("level_min").and_then(Value::as_str).unwrap_or("info"))
            .ok_or_else(|| ToolError::invalid("Unknown level_min.".into(), "Use verbose|debug|info|warn|error|fatal."))?;
        let cursor: u64 = args.get("cursor").and_then(Value::as_str)
            .map(|c| c.parse().map_err(|_| ToolError::invalid(format!("Bad cursor '{c}'."), "Pass next_cursor from a previous logs call.")))
            .transpose()?.unwrap_or(0);
        let tags: Vec<&str> = args.get("tags").and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).collect()).unwrap_or_default();
        let query = args.get("query").and_then(Value::as_str);
        let pkg = args.get("package_name").and_then(Value::as_str);
        let mut redactions = 0u64;
        let mut entries: Vec<Value> = self.logs.iter()
            .filter(|e| e["seq"].as_u64().unwrap_or(0) > cursor)
            .filter(|e| LEVELS.iter().position(|l| *l == e["level"].as_str().unwrap_or("info")).unwrap_or(2) >= min)
            .filter(|e| tags.is_empty() || tags.contains(&e["tag"].as_str().unwrap_or("")))
            .filter(|e| pkg.is_none() || e["package_name"].as_str() == pkg)
            .filter(|e| query.is_none() || e["message"].as_str().unwrap_or("").contains(query.unwrap()))
            .cloned().collect();
        for e in &mut entries {
            let msg = e["message"].as_str().unwrap_or("").to_string();
            let clean = redact(&msg, &mut redactions);
            e["message"] = json!(clean);
        }
        if let Some(tail) = args.get("tail").and_then(Value::as_u64) {
            let keep = (tail as usize).min(entries.len());
            entries.drain(..entries.len() - keep);
        }
        let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(100) as usize;
        let has_more = entries.len() > limit;
        entries.truncate(limit.max(1));
        let next = entries.last().map(|e| e["seq"].as_u64().unwrap_or(cursor)).unwrap_or(cursor);
        let mut out = self.base();
        out["log_source"] = json!("jvm_shadow_log");
        out["entries"] = Value::Array(entries);
        out["next_cursor"] = json!(next.to_string());
        out["has_more"] = json!(has_more);
        out["dropped_count"] = json!(0);
        out["redactions_applied"] = json!(redactions);
        Ok(out)
    }

    pub fn assert(&mut self, args: &Value) -> Result<Value, ToolError> {
        self.require_launched()?;
        let started = Instant::now();
        let specs = args.get("assertions").and_then(Value::as_array)
            .filter(|a| !a.is_empty() && a.len() <= 32)
            .ok_or_else(|| ToolError::invalid("assert requires 1..32 assertions.".into(), "Pass assertions[]."))?;
        let mode = args.get("match").and_then(Value::as_str).unwrap_or("all");
        if !matches!(mode, "all" | "any") {
            return Err(ToolError::invalid(format!("Unknown match '{mode}'."), "Use all|any."));
        }
        let mut results = Vec::new();
        for (i, spec) in specs.iter().enumerate() {
            results.push(self.eval_assertion(i, spec));
        }
        let passed = if mode == "all" {
            results.iter().all(|r| r["passed"] == true)
        } else {
            results.iter().any(|r| r["passed"] == true)
        };
        let failure = if !passed
            && args.get("capture_screenshot_on_failure").and_then(Value::as_bool).unwrap_or(true) {
            self.capture(&json!({"scale": 0.5})).ok().unwrap_or(Value::Null)
        } else {
            Value::Null
        };
        let mut out = self.base();
        out["passed"] = json!(passed);
        out["match"] = json!(mode);
        out["results"] = Value::Array(results);
        out["duration_ms"] = json!(started.elapsed().as_millis() as u64);
        out["rev_id"] = json!(self.rev);
        out["failure_screenshot"] = failure;
        Ok(out)
    }

    fn eval_assertion(&self, index: usize, spec: &Value) -> Value {
        let kind = spec.get("kind").and_then(Value::as_str).unwrap_or("");
        let sel = spec.get("selector");
        let found = sel.map(|s| find_all(&self.root, s).unwrap_or_default()).unwrap_or_default();
        let (passed, message, actual): (bool, String, Value) = match kind {
            "tree_exists" => (!found.is_empty(), format!("{} node(s) matched", found.len()), json!(found.len())),
            "tree_not_exists" => (found.is_empty(), format!("{} node(s) matched", found.len()), json!(found.len())),
            "node_count" => {
                let want = spec.get("expected_count").and_then(Value::as_u64).unwrap_or(0);
                let op = spec.get("count_op").and_then(Value::as_str).unwrap_or("eq");
                let n = found.len() as u64;
                let ok = match op { "gte" => n >= want, "lte" => n <= want, _ => n == want };
                (ok, format!("count {n} {op} {want}"), json!(n))
            }
            "text_equals" | "text_contains" => {
                let want = spec.get("expected_text").and_then(Value::as_str).unwrap_or("");
                let text = found.first().and_then(|n| n.get("text")).and_then(Value::as_str).unwrap_or("");
                let ok = if kind == "text_equals" { text == want } else { text.contains(want) };
                (ok && !found.is_empty(), format!("text {text:?} vs {want:?}"), json!(text))
            }
            "node_state" => {
                let want = spec.get("expected_state").cloned().unwrap_or_else(|| json!({}));
                let ok = found.first().map(|n| want.as_object().map(|o| o.iter()
                    .all(|(k, v)| &n["state"][k] == v)).unwrap_or(false)).unwrap_or(false);
                (ok, "node state check".into(),
                 found.first().map(|n| n["state"].clone()).unwrap_or(Value::Null))
            }
            "activity_is" => {
                let want = spec.get("expected_value").and_then(Value::as_str).unwrap_or("");
                (self.activity == want, format!("activity {} vs {want}", self.activity), json!(self.activity))
            }
            "package_is" => {
                let want = spec.get("expected_value").and_then(Value::as_str).unwrap_or("");
                (self.package == want, format!("package {} vs {want}", self.package), json!(self.package))
            }
            "log_contains" | "log_not_contains" => {
                let want = spec.get("expected_text").and_then(Value::as_str).unwrap_or("");
                let tag = spec.get("log_tag").and_then(Value::as_str);
                let hit = self.logs.iter().any(|e| e["message"].as_str().unwrap_or("").contains(want)
                    && tag.map(|t| e["tag"].as_str() == Some(t)).unwrap_or(true));
                (hit == (kind == "log_contains"), format!("log contains {want:?}: {hit}"), json!(hit))
            }
            "network_called" | "network_not_called" => (false,
                "network assertions unsupported in render fixture engine (no network layer)".into(),
                Value::Null),
            other => (false, format!("unknown assertion kind '{other}'"), Value::Null),
        };
        let mut r = json!({"index": index, "kind": kind, "passed": passed,
                           "message": message, "actual": actual});
        if let Some(id) = spec.get("id") {
            r["id"] = id.clone();
        }
        r
    }
}

fn redact(msg: &str, count: &mut u64) -> String {
    let mut out = msg.to_string();
    for marker in ["Bearer ", "token=", "password=", "Authorization:"] {
        while let Some(i) = out.find(marker) {
            let start = i + marker.len();
            let end = out[start..].find(|c: char| c.is_whitespace() || c == '&' || c == '"')
                .map(|j| start + j).unwrap_or(out.len());
            if end > start && &out[start..end] != REDACTED {
                out.replace_range(start..end, REDACTED);
                *count += 1;
            } else {
                break;
            }
        }
    }
    out
}
