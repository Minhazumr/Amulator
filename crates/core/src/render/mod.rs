//! Render-mode MVP engine: install/launch/tree/act/screenshot/logs/assert
//! against a declarative fixture (fixtures/render-app/render-fixture.json).
//!
//! Honesty: this is NOT real Android and NOT Robolectric (JVM worker is
//! blocked, see worker/jvm-proof/README.md). A bare APK/AAB is rejected
//! with a structured capability error, never silently "rendered".
//! network/env/snapshot/reset stay unimplemented in the MCP layer.

pub mod deflate;
pub mod observe;
pub mod png;
pub mod selector;
pub mod session;
pub mod tree;

use crate::errors::{make_error_envelope, new_audit_id};
use crate::probe::probe_capabilities;
use png::sha256_hex;
use selector::ToolError;
use serde_json::{json, Value};
use session::Session;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::time::Instant;

pub const IMPLEMENTED: [&str; 7] = [
    "install", "launch", "tree", "act", "screenshot", "logs", "assert",
];
const EMBEDDED_FIXTURE: &str =
    include_str!("../../../../fixtures/render-app/render-fixture.json");

#[derive(Default)]
pub struct RenderEngine {
    sessions: HashMap<String, Session>,
    counter: u64,
    // idempotency_key -> (tool+args fingerprint, cached output)
    idempotent: HashMap<String, (String, Value)>,
}

impl RenderEngine {
    pub fn new() -> Self {
        Self::default()
    }

    /// Dispatch one implemented tool. Ok(output) | Err(error envelope).
    pub fn call(&mut self, tool: &str, args: &Value) -> Result<Value, Value> {
        if let Some(key) = args.get("idempotency_key").and_then(Value::as_str) {
            let fingerprint = format!("{tool}:{}", canonical(args));
            if let Some((seen, cached)) = self.idempotent.get(key) {
                if seen == &fingerprint {
                    let mut replay = cached.clone();
                    replay["idempotency_replayed"] = json!(true);
                    return Ok(replay);
                }
                return Err(envelope(&ToolError::new(
                    "IDEMPOTENCY_CONFLICT", "validation",
                    format!("idempotency_key '{key}' reused with different tool/arguments."),
                    "Use a fresh key for a different request.",
                )));
            }
            let out = self.dispatch(tool, args)?;
            if self.idempotent.len() >= 256 {
                self.idempotent.clear();
            }
            self.idempotent.insert(key.to_string(), (fingerprint, out.clone()));
            return Ok(out);
        }
        self.dispatch(tool, args)
    }

    fn dispatch(&mut self, tool: &str, args: &Value) -> Result<Value, Value> {
        let result = match tool {
            "install" => self.install(args),
            "launch" => self.launch(args),
            "tree" | "act" | "screenshot" | "logs" | "assert" => {
                let session = self.session_mut(args)?;
                match tool {
                    "tree" => session.tree(args),
                    "act" => session.act(args),
                    "screenshot" => session.screenshot(args),
                    "logs" => session.logs(args),
                    _ => session.assert(args),
                }
            }
            _ => Err(ToolError::new("CAPABILITY_UNSUPPORTED", "capability",
                format!("Tool '{tool}' not implemented in render fixture engine."),
                "Implemented: install, launch, tree, act, screenshot, logs, assert.")),
        };
        result.map_err(|e| envelope(&e))
    }

    fn session_mut(&mut self, args: &Value) -> Result<&mut Session, Value> {
        let id = args.get("session_id").and_then(Value::as_str).ok_or_else(|| {
            envelope(&ToolError::invalid("session_id is required.".into(),
                "Call install or launch first and pass its session_id."))
        })?;
        self.sessions.get_mut(id).ok_or_else(|| {
            envelope(&ToolError::new("SESSION_NOT_FOUND", "session",
                format!("Unknown session_id '{id}'."),
                "Call install or launch to create a session."))
        })
    }

    fn check_mode(args: &Value) -> Result<(), ToolError> {
        match args.get("mode").and_then(Value::as_str).unwrap_or("auto") {
            "auto" | "render" => Ok(()),
            other => Err(ToolError::new("CAPABILITY_UNSUPPORTED", "capability",
                format!("Mode '{other}' is not implemented yet; render fixture engine only."),
                "Use mode=render (or auto) against a fixture, or wait for emulator/device drivers.")),
        }
    }

    fn new_session(&mut self, fixture: Value) -> Result<String, ToolError> {
        self.counter += 1;
        let id = format!("ses_{:08x}{:08x}", self.counter, self.counter.wrapping_mul(0x9e37_79b9));
        let session = Session::new(id.clone(), fixture)?;
        self.sessions.insert(id.clone(), session);
        Ok(id)
    }

    fn install(&mut self, args: &Value) -> Result<Value, ToolError> {
        Self::check_mode(args)?;
        let path = args.get("apk_path").and_then(Value::as_str).ok_or_else(|| {
            ToolError::invalid("install requires `apk_path`.".into(),
                "Pass a render-fixture.json path (render mode) — bare APK/AAB cannot render.")
        })?;
        let (fixture, bytes) = load_fixture(path)?;
        let session_id = match args.get("session_id").and_then(Value::as_str) {
            Some(id) => {
                if !self.sessions.contains_key(id) {
                    return Err(ToolError::new("SESSION_NOT_FOUND", "session",
                        format!("Unknown session_id '{id}'."), "Omit session_id to create one."));
                }
                let session = Session::new(id.to_string(), fixture)?;
                self.sessions.insert(id.to_string(), session);
                id.to_string()
            }
            None => self.new_session(fixture)?,
        };
        let s = &self.sessions[&session_id];
        Ok(json!({
            "audit_id": new_audit_id(), "session_id": session_id, "mode": "render",
            "idempotency_replayed": false,
            "package_name": s.package,
            "version_code": s.fixture["version_code"].as_u64().unwrap_or(0),
            "version_name": s.fixture["version_name"].as_str().unwrap_or(""),
            "apk_sha256": sha256_hex(&bytes),
            "abi_selected": "fixture",
            "granted_permissions": [],
            "capability_report": fixture_report(),
        }))
    }

    fn launch(&mut self, args: &Value) -> Result<Value, ToolError> {
        Self::check_mode(args)?;
        let started = Instant::now();
        let package = args.get("package_name").and_then(Value::as_str).ok_or_else(|| {
            ToolError::invalid("launch requires `package_name`.".into(), "Pass the installed package.")
        })?;
        let session_id = match args.get("session_id").and_then(Value::as_str) {
            Some(id) => {
                if !self.sessions.contains_key(id) {
                    return Err(ToolError::new("SESSION_NOT_FOUND", "session",
                        format!("Unknown session_id '{id}'."), "Call install first."));
                }
                id.to_string()
            }
            None => {
                // Embedded sample fixture is the only pre-installed package.
                let fixture: Value = serde_json::from_str(EMBEDDED_FIXTURE)
                    .expect("embedded fixture parses");
                if fixture["package_name"].as_str() != Some(package) {
                    return Err(ToolError::new("LAUNCH_FAILED", "target",
                        format!("Package '{package}' is not installed in any session."),
                        "Call install with a render fixture first."));
                }
                self.new_session(fixture)?
            }
        };
        let s = self.sessions.get_mut(&session_id).expect("session exists");
        if s.package != package {
            return Err(ToolError::new("LAUNCH_FAILED", "target",
                format!("Session has '{}' installed, not '{package}'.", s.package),
                "Install the requested package or launch the installed one."));
        }
        if let Some(activity) = args.get("activity").and_then(Value::as_str) {
            s.activity = activity.to_string();
        }
        s.relaunch();
        let include = args.get("include_tree").and_then(Value::as_bool).unwrap_or(true);
        Ok(json!({
            "audit_id": new_audit_id(), "session_id": session_id, "mode": "render",
            "idempotency_replayed": false,
            "package_name": s.package, "activity": s.activity, "pid": null,
            "launch_duration_ms": started.elapsed().as_millis() as u64,
            "capability_report": fixture_report(),
            "initial_tree": if include {
                json!({"rev_id": s.rev, "root_package": s.package,
                       "root_activity": s.activity, "root": s.root})
            } else { Value::Null },
        }))
    }
}

/// Probe report overridden honestly for the fixture engine.
pub fn fixture_report() -> Value {
    let mut report = probe_capabilities();
    report["selected_mode"] = json!("render");
    report["reason"] = json!(
        "Render fixture engine (sample fixture, not real Android, not Robolectric); \
         emulator/device drivers not implemented yet");
    report["modes"]["render"] = json!({
        "available": true,
        "features": ["ui_tree", "tree_diff", "semantic_act", "screenshot", "logs"],
        "blocker": null, "hint": null,
        "details": {"engine": "rust-fixture", "is_sample_data": true,
                    "not_real_android": true, "robolectric": false},
    });
    report["unsupported_in_selected_mode"] = json!([
        "network_mock", "https_mitm", "time_mock", "locale_mock", "location_mock",
        "vm_snapshot", "fast_reset", "app_data_reset", "native_ndk_binaries",
        "webview_chromium_parity", "binder_ipc_multiprocess", "hardware_sensors",
    ]);
    report
}

fn load_fixture(path: &str) -> Result<(Value, Vec<u8>), ToolError> {
    let p = Path::new(path);
    let file: PathBuf = if p.is_dir() { p.join("render-fixture.json") } else { p.to_path_buf() };
    let bytes = std::fs::read(&file).map_err(|e| ToolError::new(
        "APK_INVALID", "validation",
        format!("Cannot read '{}': {e}", file.display()),
        "Pass an existing render-fixture.json (or its directory)."))?;
    if bytes.starts_with(b"PK\x03\x04") {
        return Err(ToolError::new("CAPABILITY_UNSUPPORTED", "capability",
            "Bare APK/AAB cannot run in render mode: Robolectric needs JVM \
             test-classpath bytecode, not dex/AAB modules.".into(),
            "Supply a render fixture/bundle from source, or route the APK to emulator/device (not implemented yet)."));
    }
    let fixture: Value = serde_json::from_slice(&bytes).map_err(|e| ToolError::new(
        "APK_INVALID", "validation", format!("Fixture is not valid JSON: {e}"),
        "Pass a render-fixture.json; see fixtures/render-app/."))?;
    let fixture = adapt_fixture(fixture)?;
    Ok((fixture, bytes))
}

fn envelope(e: &ToolError) -> Value {
    make_error_envelope(e.code, e.category, e.retryable, "render", None,
                        &e.message, &e.hint, None, e.details.clone())
}

/// Deterministic arg fingerprint for idempotency (sorted keys).
fn canonical(v: &Value) -> String {
    match v {
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            let parts: Vec<String> = keys.iter()
                .filter(|k| k.as_str() != "idempotency_key")
                .map(|k| format!("{k:?}:{}", canonical(&map[*k]))).collect();
            format!("{{{}}}", parts.join(","))
        }
        Value::Array(items) => format!("[{}]",
            items.iter().map(canonical).collect::<Vec<_>>().join(",")),
        other => other.to_string(),
    }
}

/// Accept both fixture shapes: render-app (`package_name`+`tree`) and
/// transcribed-tree fixtures (`fixture`+`root`, e.g. fixtures/base/).
/// For the latter, `test_tag` becomes `resource_id` (TreeNode schema has
/// no test_tag field) and the package is `fixture.<name>` — labelled
/// sample data either way, never a real package identity.
fn adapt_fixture(mut fixture: Value) -> Result<Value, ToolError> {
    if fixture.get("package_name").is_some() && fixture.get("tree").is_some() {
        return Ok(fixture);
    }
    if let Some(root) = fixture.get("root").cloned() {
        fn tag_to_rid(node: &mut Value) {
            if node.get("resource_id").is_none() {
                if let Some(tag) = node.get("test_tag").cloned() {
                    node["resource_id"] = tag;
                }
            }
            if let Some(kids) = node.get_mut("children").and_then(Value::as_array_mut) {
                kids.iter_mut().for_each(tag_to_rid);
            }
        }
        let mut tree = root;
        tag_to_rid(&mut tree);
        let name = fixture["fixture"].as_str().unwrap_or("unnamed")
            .chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '_' }).collect::<String>();
        let (w, h) = (tree["bounds"]["right"].as_u64().unwrap_or(412),
                      tree["bounds"]["bottom"].as_u64().unwrap_or(915));
        return Ok(json!({
            "is_sample_data": true, "package_name": format!("fixture.{name}"),
            "version_code": 0, "version_name": "fixture",
            "activity": ".MainActivity",
            "viewport": {"width": w, "height": h},
            "tree": tree, "transitions": [], "seed_logs": [
                {"level": "info", "tag": "Fixture",
                 "message": "transcribed-tree fixture installed (sample data, not live Android)"}],
        }));
    }
    Err(ToolError::new("APK_INVALID", "validation",
        "Fixture needs `package_name`+`tree` or `fixture`+`root`.".into(),
        "See fixtures/render-app/render-fixture.json or fixtures/base/."))
}
