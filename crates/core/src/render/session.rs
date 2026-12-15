//! One render-fixture session: tree state, rev history (for diffs),
//! log buffer, and the tree/act/screenshot/logs/assert operations.
//! Honesty: this interprets a declarative fixture; it is not Android,
//! not Robolectric, and screenshots are layout approximations.

use super::png::{base64, encode_png, sha256_hex};
use super::selector::{require_actionable, resolve, ToolError};
use super::tree::{diff_trees, find_by_rid_mut, find_mut, flatten, normalize_tree, truncate, REDACTED};
use crate::errors::new_audit_id;
use crate::time::now_rfc3339;
use serde_json::{json, Value};
use std::collections::VecDeque;

pub struct Session {
    pub id: String,
    pub fixture: Value,
    pub package: String,
    pub activity: String,
    pub launched: bool,
    pub rev: u64,
    pub root: Value,
    pub pruned: u64,
    history: VecDeque<(u64, Value)>,
    pub(super) logs: Vec<Value>,
    seq: u64,
    added: u64,
}


impl Session {
    pub fn new(id: String, fixture: Value) -> Result<Self, ToolError> {
        let package = fixture["package_name"].as_str().unwrap_or_default().to_string();
        let activity = fixture["activity"].as_str().unwrap_or(".MainActivity").to_string();
        let (root, pruned) = normalize_tree(&fixture["tree"]);
        let root = root.ok_or_else(|| {
            ToolError::new("APK_INVALID", "validation",
                "Fixture tree normalized to nothing.".into(), "Fix the fixture tree bounds/visibility.")
        })?;
        let mut s = Self {
            id, fixture, package, activity, launched: false, rev: 1, root, pruned,
            history: VecDeque::new(), logs: vec![], seq: 0, added: 0,
        };
        s.push_history();
        let seeds = s.fixture["seed_logs"].as_array().cloned().unwrap_or_default();
        for l in seeds {
            s.log(l["level"].as_str().unwrap_or("info"), l["tag"].as_str().unwrap_or("Fixture"),
                  l["message"].as_str().unwrap_or(""));
        }
        Ok(s)
    }

    pub fn log(&mut self, level: &str, tag: &str, message: &str) {
        self.seq += 1;
        self.logs.push(json!({"seq": self.seq, "timestamp": now_rfc3339(),
            "level": level, "tag": tag, "pid": null, "tid": null,
            "package_name": self.package, "message": message}));
        if self.logs.len() > 1000 {
            self.logs.drain(..self.logs.len() - 1000);
        }
    }

    fn push_history(&mut self) {
        self.history.push_back((self.rev, self.root.clone()));
        while self.history.len() > 32 {
            self.history.pop_front();
        }
    }

    fn bump(&mut self) {
        self.rev += 1;
        self.push_history();
    }

    pub fn relaunch(&mut self) {
        if let (Some(root), pruned) = normalize_tree(&self.fixture["tree"]) {
            self.root = root;
            self.pruned = pruned;
        }
        self.launched = true;
        self.bump();
        self.log("info", "Fixture", &format!("launched {}/{} (fixture)", self.package, self.activity));
    }

    pub(super) fn require_launched(&self) -> Result<(), ToolError> {
        if self.launched {
            Ok(())
        } else {
            Err(ToolError::new("LAUNCH_FAILED", "session",
                "Session has no launched app yet.".into(), "Call launch before tree/act/screenshot/logs/assert."))
        }
    }

    pub(super) fn base(&self) -> Value {
        json!({"audit_id": new_audit_id(), "session_id": self.id, "mode": "render"})
    }

    pub fn tree(&mut self, args: &Value) -> Result<Value, ToolError> {
        self.require_launched()?;
        let since = args.get("since_rev").and_then(Value::as_u64);
        let format = args.get("format").and_then(Value::as_str)
            .unwrap_or(if since.is_some() { "diff" } else { "full" });
        let mut out = self.base();
        out["tree_source"] = json!("robolectric_shadow");
        out["rev_id"] = json!(self.rev);
        out["root_package"] = json!(self.package);
        out["root_activity"] = json!(self.activity);
        out["captured_at"] = json!(now_rfc3339());
        out["pruned_node_count"] = json!(self.pruned);
        if format == "diff" {
            if let Some(base_rev) = since {
                if let Some((_, old)) = self.history.iter().find(|(r, _)| *r == base_rev) {
                    out["base_rev_id"] = json!(base_rev);
                    out["format_returned"] = json!("diff");
                    out["fallback_reason"] = Value::Null;
                    out["truncated"] = json!(false);
                    out["root"] = Value::Null;
                    out["diff"] = diff_trees(old, &self.root);
                    return Ok(out);
                }
            }
            out["fallback_reason"] = json!(if since.is_some() { "REVISION_EVICTED" } else { "NO_BASE_REV" });
        } else if format != "full" {
            return Err(ToolError::invalid(format!("Unknown tree format '{format}'."), "Use full|diff."));
        } else {
            out["fallback_reason"] = Value::Null;
        }
        let scope = match args.get("root_selector") {
            Some(sel) => resolve(&self.root, sel)?.clone(),
            None => self.root.clone(),
        };
        let max_depth = args.get("max_depth").and_then(Value::as_u64).unwrap_or(20) as usize;
        let max_nodes = args.get("max_nodes").and_then(Value::as_u64).unwrap_or(250) as usize;
        let (root, truncated) = truncate(&scope, max_depth.max(1), max_nodes.max(1));
        out["base_rev_id"] = Value::Null;
        out["format_returned"] = json!("full");
        out["truncated"] = json!(truncated);
        out["root"] = root;
        out["diff"] = Value::Null;
        Ok(out)
    }

    pub fn act(&mut self, args: &Value) -> Result<Value, ToolError> {
        self.require_launched()?;
        let action = args.get("action").and_then(Value::as_str).ok_or_else(|| {
            ToolError::invalid("act requires `action`.".into(), "Pass tap|type|clear|scroll|swipe|back|home|keyevent|wait_idle|long_press|double_tap.")
        })?;
        if !matches!(action, "tap"|"long_press"|"double_tap"|"type"|"clear"|"swipe"|"scroll"|"back"|"home"|"keyevent"|"wait_idle") {
            return Err(ToolError::invalid(format!("Unknown action '{action}'."), "See ActInput action enum."));
        }
        if action == "type" && args.get("text").and_then(Value::as_str).is_none() {
            return Err(ToolError::invalid("act type requires `text`.".into(), "Pass the text to type."));
        }
        if matches!(action, "swipe" | "scroll") && args.get("direction").is_none() {
            return Err(ToolError::invalid(format!("act {action} requires `direction`."), "Pass up|down|left|right."));
        }
        let before = self.root.clone();
        let before_rev = self.rev;
        let target_ref = self.resolve_target(args, action)?;
        let mut redacted = false;
        if let Some(refr) = target_ref.clone() {
            let node = find_mut(&mut self.root, &refr).expect("resolved ref exists");
            match action {
                "type" | "clear" => {
                    redacted = node["state"]["password"] == true;
                    let text = args.get("text").and_then(Value::as_str).unwrap_or("");
                    let clear = action == "clear"
                        || args.get("clear_before_type").and_then(Value::as_bool).unwrap_or(false);
                    let current = node.get("text").and_then(Value::as_str).unwrap_or("");
                    let next = if action == "clear" { String::new() }
                        else if clear || redacted { text.to_string() }
                        else { format!("{current}{text}") };
                    node["text"] = json!(if redacted { REDACTED.into() } else { next });
                    node["state"]["focused"] = json!(true);
                }
                "tap" | "long_press" | "double_tap" => {
                    node["state"]["focused"] = json!(true);
                    if matches!(node["role"].as_str(), Some("checkbox" | "switch")) {
                        let cur = node["state"]["checked"].as_bool().unwrap_or(false);
                        node["state"]["checked"] = json!(!cur);
                    }
                }
                _ => {}
            }
            self.apply_transitions(action, &refr);
        }
        self.bump();
        self.log("info", "FixtureAct", &format!("act {action} rev {before_rev}->{}", self.rev));
        let bounds = target_ref.as_ref()
            .and_then(|r| { let mut v = vec![]; flatten(&self.root, &mut v);
                v.into_iter().find(|n| n["ref"].as_str() == Some(r)).map(|n| n["bounds"].clone()) });
        let mut out = self.base();
        out["idempotency_replayed"] = json!(false);
        out["input_source"] = json!("robolectric_dispatch");
        out["action"] = json!(action);
        out["target_ref"] = json!(target_ref);
        out["target_bounds"] = bounds.unwrap_or(Value::Null);
        out["redacted_echo"] = json!(redacted);
        out["before_rev_id"] = json!(before_rev);
        out["after_rev_id"] = json!(self.rev);
        out["diff"] = if args.get("return_diff").and_then(Value::as_bool).unwrap_or(true) {
            diff_trees(&before, &self.root)
        } else {
            Value::Null
        };
        Ok(out)
    }

    fn resolve_target(&self, args: &Value, action: &str) -> Result<Option<String>, ToolError> {
        if matches!(action, "back" | "home" | "wait_idle" | "keyevent") && args.get("selector").is_none() {
            return Ok(None);
        }
        if let Some(sel) = args.get("selector") {
            let node = resolve(&self.root, sel)?;
            require_actionable(node, action)?;
            return Ok(Some(node["ref"].as_str().unwrap_or_default().to_string()));
        }
        if let Some(coords) = args.get("coords") {
            let (x, y) = (coords["x"].as_i64().unwrap_or(-1), coords["y"].as_i64().unwrap_or(-1));
            let mut nodes = vec![];
            flatten(&self.root, &mut nodes);
            // Deepest (last in document order) node containing the point.
            let hit = nodes.iter().rev().find(|n| {
                let b = &n["bounds"];
                x >= b["left"].as_i64().unwrap_or(0) && x < b["right"].as_i64().unwrap_or(0)
                    && y >= b["top"].as_i64().unwrap_or(0) && y < b["bottom"].as_i64().unwrap_or(0)
            });
            return match hit {
                Some(n) => { require_actionable(n, action)?;
                    Ok(Some(n["ref"].as_str().unwrap_or_default().to_string())) }
                None => Err(ToolError::new("ELEMENT_NOT_FOUND", "selector",
                    format!("No node at coords ({x},{y})."), "Re-read the tree and pick in-bounds coords.")),
            };
        }
        Err(ToolError::invalid(format!("act {action} requires `selector` or `coords`."),
            "Pass a semantic selector (preferred) or coords."))
    }

    fn apply_transitions(&mut self, action: &str, target_ref: &str) {
        let rid = { let mut v = vec![]; flatten(&self.root, &mut v);
            v.into_iter().find(|n| n["ref"].as_str() == Some(target_ref))
                .and_then(|n| n.get("resource_id").and_then(Value::as_str).map(str::to_string)) };
        let Some(rid) = rid else { return };
        let transitions = self.fixture["transitions"].as_array().cloned().unwrap_or_default();
        for t in transitions {
            if t["action"].as_str() != Some(action) || t["resource_id"].as_str() != Some(&rid) {
                continue;
            }
            if let Some(map) = t.get("set_text").and_then(Value::as_object) {
                for (id, text) in map {
                    if let Some(n) = find_by_rid_mut(&mut self.root, id) {
                        n["text"] = text.clone();
                    }
                }
            }
            if let Some(add) = t.get("add_child") {
                self.added += 1;
                let mut raw = add["node"].clone();
                if let Some(base) = raw.get("resource_id").and_then(Value::as_str) {
                    raw["resource_id"] = json!(format!("{base}_{}", self.added));
                }
                if let ((Some(node), _), Some(parent)) = (
                    normalize_tree(&raw),
                    add["parent_resource_id"].as_str()
                        .and_then(|p| find_by_rid_mut(&mut self.root, p)),
                ) {
                    parent["children"].as_array_mut()
                        .map(|kids| kids.push(node.clone()))
                        .unwrap_or_else(|| parent["children"] = json!([node]));
                }
            }
            if let Some(l) = t.get("log") {
                self.log(l["level"].as_str().unwrap_or("info"),
                         l["tag"].as_str().unwrap_or("Fixture"),
                         l["message"].as_str().unwrap_or(""));
            }
        }
    }

    pub fn screenshot(&mut self, args: &Value) -> Result<Value, ToolError> {
        self.require_launched()?;
        let format = args.get("format").and_then(Value::as_str).unwrap_or("png");
        if format != "png" {
            return Err(ToolError::new("CAPABILITY_UNSUPPORTED", "capability",
                format!("Screenshot format '{format}' unsupported in render fixture engine."),
                "Request format=png."));
        }
        let artifact = self.capture(args)?;
        let mut out = self.base();
        out["mode_fidelity"] = json!("software_layout_approx");
        out["rev_id"] = json!(self.rev);
        out["screenshot"] = artifact;
        Ok(out)
    }

    pub(super) fn capture(&self, args: &Value) -> Result<Value, ToolError> {
        let vp = &self.fixture["viewport"];
        let (mut w, mut h) = (vp["width"].as_u64().unwrap_or(412) as u32,
                              vp["height"].as_u64().unwrap_or(915) as u32);
        let (mut ox, mut oy) = (0i64, 0i64);
        if let Some(sel) = args.get("crop_selector") {
            let b = resolve(&self.root, sel)?["bounds"].clone();
            (ox, oy) = (b["left"].as_i64().unwrap_or(0), b["top"].as_i64().unwrap_or(0));
            w = (b["right"].as_i64().unwrap_or(0) - ox).max(1) as u32;
            h = (b["bottom"].as_i64().unwrap_or(0) - oy).max(1) as u32;
        } else if let Some(b) = args.get("crop_bounds") {
            (ox, oy) = (b["left"].as_i64().unwrap_or(0), b["top"].as_i64().unwrap_or(0));
            w = (b["right"].as_i64().unwrap_or(0) - ox).max(1) as u32;
            h = (b["bottom"].as_i64().unwrap_or(0) - oy).max(1) as u32;
        }
        let scale = args.get("scale").and_then(Value::as_f64).unwrap_or(1.0).clamp(0.1, 1.0);
        let (sw, sh) = (((w as f64) * scale) as u32, ((h as f64) * scale) as u32);
        let (sw, sh) = (sw.max(1), sh.max(1));
        let mut rgb = vec![244u8, 246, 250].repeat((sw * sh) as usize);
        let mut nodes = vec![];
        flatten(&self.root, &mut nodes);
        for n in nodes {
            let color: [u8; 3] = match n["role"].as_str() {
                Some("button") => [37, 99, 235], Some("input") => [255, 255, 255],
                Some("text") => [226, 232, 240], Some("list_item") => [220, 252, 231],
                Some("checkbox" | "switch") => [254, 249, 195], _ => continue,
            };
            let b = &n["bounds"];
            let x0 = (((b["left"].as_i64().unwrap_or(0) - ox) as f64) * scale) as i64;
            let y0 = (((b["top"].as_i64().unwrap_or(0) - oy) as f64) * scale) as i64;
            let x1 = (((b["right"].as_i64().unwrap_or(0) - ox) as f64) * scale) as i64;
            let y1 = (((b["bottom"].as_i64().unwrap_or(0) - oy) as f64) * scale) as i64;
            for y in y0.max(0)..y1.min(sh as i64) {
                for x in x0.max(0)..x1.min(sw as i64) {
                    let i = ((y as u32 * sw + x as u32) * 3) as usize;
                    rgb[i..i + 3].copy_from_slice(&color);
                }
            }
        }
        let png = encode_png(sw, sh, &rgb);
        let max = args.get("max_bytes").and_then(Value::as_u64).unwrap_or(2_097_152) as usize;
        if png.len() > max {
            return Err(ToolError::new("CAPABILITY_UNSUPPORTED", "capability",
                format!("Screenshot {} bytes exceeds max_bytes {max} (PNG).", png.len()),
                "Lower scale or crop to a selector."));
        }
        Ok(json!({"format": "png", "mime_type": "image/png", "width": sw, "height": sh,
            "bytes": png.len(), "sha256": sha256_hex(&png),
            "data_base64": base64(&png), "captured_at": now_rfc3339()}))
    }
}
