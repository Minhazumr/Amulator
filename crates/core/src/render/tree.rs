//! Canonical semantic tree: normalize/prune/redact (port of
//! src/render_bridge/tree.py), structural diff, token estimate.
//! Null fields and empty `children` are omitted to save tokens.

use serde_json::{json, Map, Value};
use std::collections::HashMap;

pub const REDACTED: &str = "[REDACTED]";
const STATE_KEYS: [&str; 9] = [
    "visible", "enabled", "clickable", "editable", "scrollable", "checked", "selected",
    "focused", "password",
];

pub fn stable_ref(role: &str, rid: Option<&str>, path: &str, idx: usize) -> String {
    let identity = rid.unwrap_or(path);
    let raw = format!("{identity}|{role}|{idx}");
    let mut h: u32 = 0x811c_9dc5;
    for b in raw.bytes() {
        h ^= b as u32;
        h = h.wrapping_mul(0x0100_0193);
    }
    format!("n_{h:08x}")
}

fn state_of(raw: &Value) -> Value {
    let src = raw.get("state").cloned().unwrap_or_else(|| json!({}));
    let mut out = Map::new();
    for k in STATE_KEYS {
        let default = matches!(k, "visible" | "enabled");
        out.insert(k.into(), json!(src.get(k).and_then(Value::as_bool).unwrap_or(default)));
    }
    Value::Object(out)
}

fn bounds_of(raw: &Value) -> Value {
    let b = raw.get("bounds").cloned().unwrap_or_else(|| json!({}));
    let get = |k: &str| b.get(k).and_then(Value::as_i64).unwrap_or(0).max(0);
    json!({"left": get("left"), "top": get("top"), "right": get("right"), "bottom": get("bottom")})
}

fn zero_area(b: &Value) -> bool {
    b["right"].as_i64().unwrap_or(0) <= b["left"].as_i64().unwrap_or(0)
        || b["bottom"].as_i64().unwrap_or(0) <= b["top"].as_i64().unwrap_or(0)
}

/// Returns normalized nodes (decorative containers splice their children).
fn normalize_node(raw: &Value, path: &str, idx: usize, pruned: &mut u64) -> Vec<Value> {
    let bounds = bounds_of(raw);
    let state = state_of(raw);
    if state["visible"] != true || zero_area(&bounds) {
        *pruned += 1;
        return vec![];
    }
    let role = raw.get("role").and_then(Value::as_str).unwrap_or("unknown");
    let node_path = format!("{path}/{role}[{idx}]");
    let mut children = Vec::new();
    if let Some(kids) = raw.get("children").and_then(Value::as_array) {
        for (i, kid) in kids.iter().enumerate() {
            children.extend(normalize_node(kid, &node_path, i, pruned));
        }
    }
    let rid = raw.get("resource_id").and_then(Value::as_str);
    let interactive = ["clickable", "editable", "scrollable", "checked", "selected", "focused", "password"]
        .iter()
        .any(|k| state[*k] == true);
    let labelled = ["resource_id", "text", "content_desc", "hint"]
        .iter()
        .any(|k| raw.get(k).map(|v| !v.is_null()).unwrap_or(false));
    if role == "container" && !interactive && !labelled {
        *pruned += 1;
        return children;
    }
    let mut node = Map::new();
    let refr = raw
        .get("ref")
        .and_then(Value::as_str)
        .map(str::to_string)
        .unwrap_or_else(|| stable_ref(role, rid, &node_path, idx));
    node.insert("ref".into(), json!(refr));
    node.insert("role".into(), json!(role));
    for k in ["resource_id", "content_desc", "hint", "class_name"] {
        if let Some(v) = raw.get(k).filter(|v| !v.is_null()) {
            node.insert(k.into(), v.clone());
        }
    }
    if state["password"] == true {
        node.insert("text".into(), json!(REDACTED));
    } else if let Some(t) = raw.get("text").and_then(Value::as_str) {
        node.insert("text".into(), json!(t.chars().take(200).collect::<String>()));
    }
    node.insert("bounds".into(), bounds);
    node.insert("state".into(), state);
    if !children.is_empty() {
        node.insert("children".into(), Value::Array(children));
    }
    vec![Value::Object(node)]
}

pub fn normalize_tree(raw: &Value) -> (Option<Value>, u64) {
    let mut pruned = 0;
    let nodes = normalize_node(raw, "root", 0, &mut pruned);
    (nodes.into_iter().next(), pruned)
}

pub fn flatten<'a>(root: &'a Value, out: &mut Vec<&'a Value>) {
    out.push(root);
    if let Some(kids) = root.get("children").and_then(Value::as_array) {
        for k in kids {
            flatten(k, out);
        }
    }
}

pub fn find_mut<'a>(root: &'a mut Value, refr: &str) -> Option<&'a mut Value> {
    if root.get("ref").and_then(Value::as_str) == Some(refr) {
        return Some(root);
    }
    if let Some(kids) = root.get_mut("children").and_then(Value::as_array_mut) {
        for k in kids {
            if let Some(hit) = find_mut(k, refr) {
                return Some(hit);
            }
        }
    }
    None
}

pub fn find_by_rid_mut<'a>(root: &'a mut Value, rid: &str) -> Option<&'a mut Value> {
    if root.get("resource_id").and_then(Value::as_str) == Some(rid) {
        return Some(root);
    }
    if let Some(kids) = root.get_mut("children").and_then(Value::as_array_mut) {
        for k in kids {
            if let Some(hit) = find_by_rid_mut(k, rid) {
                return Some(hit);
            }
        }
    }
    None
}

fn index_by_ref<'a>(root: &'a Value, parent: Option<&str>, out: &mut HashMap<String, (Option<String>, &'a Value)>) {
    let refr = root["ref"].as_str().unwrap_or_default().to_string();
    out.insert(refr.clone(), (parent.map(str::to_string), root));
    if let Some(kids) = root.get("children").and_then(Value::as_array) {
        for k in kids {
            index_by_ref(k, Some(&refr), out);
        }
    }
}

fn shallow(node: &Value) -> Value {
    let mut n = node.clone();
    if let Some(o) = n.as_object_mut() {
        o.remove("children");
    }
    n
}

/// Structural diff by stable ref (spec TreeDiff). This is the token win:
/// an act/tree-diff payload carries only added/changed nodes.
pub fn diff_trees(old: &Value, new: &Value) -> Value {
    let (mut oi, mut ni) = (HashMap::new(), HashMap::new());
    index_by_ref(old, None, &mut oi);
    index_by_ref(new, None, &mut ni);
    let (mut added, mut changed, mut unchanged) = (vec![], vec![], 0u64);
    // Preserve document order for added/changed.
    let mut ordered = Vec::new();
    flatten(new, &mut ordered);
    for node in ordered {
        let refr = node["ref"].as_str().unwrap_or_default();
        match oi.get(refr) {
            None => added.push(json!({
                "parent_ref": ni[refr].0, "node": shallow(node)})),
            Some((_, prev)) => {
                let mut fields: Vec<String> = ["role", "resource_id", "text", "content_desc", "hint", "class_name", "bounds"]
                    .iter()
                    .filter(|f| prev.get(**f) != node.get(**f))
                    .map(|f| f.to_string())
                    .collect();
                for k in STATE_KEYS {
                    if prev["state"][k] != node["state"][k] {
                        fields.push(format!("state.{k}"));
                    }
                }
                if fields.is_empty() {
                    unchanged += 1;
                } else {
                    changed.push(json!({"ref": refr, "changed_fields": fields,
                                        "node": shallow(node)}));
                }
            }
        }
    }
    let removed: Vec<&String> = oi.keys().filter(|r| !ni.contains_key(*r)).collect();
    json!({"screen_changed": false, "added": added, "removed": removed,
           "changed": changed, "unchanged_count": unchanged})
}

/// Rough token estimate (~4 chars/token for JSON); exact bytes are the
/// ground truth in tests/benchmarks. Labelled estimate, never exact.
pub fn estimate_tokens(v: &Value) -> usize {
    v.to_string().len().div_ceil(4)
}

/// Truncate by depth/node budget; returns (tree, truncated).
pub fn truncate(root: &Value, max_depth: usize, max_nodes: usize) -> (Value, bool) {
    fn walk(node: &Value, depth: usize, budget: &mut usize, cut: &mut bool) -> Value {
        *budget = budget.saturating_sub(1);
        let mut n = shallow(node);
        if let Some(kids) = node.get("children").and_then(Value::as_array) {
            if depth >= 1 && *budget > 0 {
                let mut kept = Vec::new();
                for k in kids {
                    if *budget == 0 { break; }
                    kept.push(walk(k, depth - 1, budget, cut));
                }
                if kept.len() < kids.len() {
                    *cut = true;
                }
                if !kept.is_empty() {
                    n["children"] = Value::Array(kept);
                }
            } else if !kids.is_empty() {
                *cut = true;
            }
        }
        n
    }
    let (mut budget, mut cut) = (max_nodes, false);
    (walk(root, max_depth, &mut budget, &mut cut), cut)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn prune_redact_diff() {
        let raw = json!({"role":"window","resource_id":"root",
            "bounds":{"left":0,"top":0,"right":100,"bottom":100},"children":[
            {"role":"container","bounds":{"left":0,"top":0,"right":100,"bottom":100},"children":[
             {"role":"input","resource_id":"pin","text":"secret",
              "bounds":{"left":0,"top":0,"right":50,"bottom":20},
              "state":{"password":true,"editable":true}},
             {"role":"text","resource_id":"gone","text":"x",
              "bounds":{"left":0,"top":0,"right":0,"bottom":0}}]}]});
        let (root, pruned) = normalize_tree(&raw);
        let root = root.unwrap();
        assert_eq!(pruned, 2);
        assert_eq!(root["children"][0]["text"], REDACTED);
        let mut new = root.clone();
        new["children"][0]["state"]["focused"] = json!(true);
        let d = diff_trees(&root, &new);
        assert_eq!(d["changed"].as_array().unwrap().len(), 1);
        assert_eq!(d["changed"][0]["changed_fields"][0], "state.focused");
        assert_eq!(d["unchanged_count"], 1);
        assert!(estimate_tokens(&d) < estimate_tokens(&root) + 40);
    }
}
