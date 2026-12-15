//! End-to-end render-mode MVP over MCP: install -> launch -> tree ->
//! act (diff) -> tree diff -> screenshot -> logs -> assert, against
//! fixtures/render-app/render-fixture.json (sample data, not Android).

use amulator_core::render::tree::estimate_tokens;
use amulator_mcp::McpServer;
use serde_json::{json, Value};

fn call(s: &mut McpServer, id: u64, tool: &str, args: Value) -> Value {
    let resp = s
        .handle_message(&json!({"jsonrpc":"2.0","id":id,"method":"tools/call",
            "params":{"name":tool,"arguments":args}}))
        .unwrap();
    resp["result"].clone()
}

fn ok(s: &mut McpServer, id: u64, tool: &str, args: Value) -> Value {
    let r = call(s, id, tool, args);
    assert_eq!(r["isError"], false, "{tool} failed: {r}");
    assert_eq!(r["structuredContent"]["ok"], true);
    assert_eq!(r["structuredContent"]["tool"], tool);
    r["structuredContent"]["output"].clone()
}

#[test]
fn render_mvp_end_to_end_with_token_diff() {
    let fixture = format!(
        "{}/../../fixtures/render-app/render-fixture.json",
        env!("CARGO_MANIFEST_DIR")
    );
    let mut s = McpServer::new();
    s.handle_message(&json!({"jsonrpc":"2.0","id":0,"method":"initialize","params":{}}));

    let install = ok(&mut s, 1, "install", json!({
        "mode": "render", "apk_path": fixture, "idempotency_key": "inst-1"}));
    let sid = install["session_id"].as_str().unwrap().to_string();
    assert!(sid.starts_with("ses_"));
    assert_eq!(install["package_name"], "com.example.notes.fixture");
    assert_eq!(install["mode"], "render");
    assert_eq!(install["apk_sha256"].as_str().unwrap().len(), 64);
    assert_eq!(
        install["capability_report"]["modes"]["render"]["details"]["not_real_android"],
        true
    );
    // Idempotent replay: same key+args, no new session.
    let replay = ok(&mut s, 2, "install", json!({
        "mode": "render", "apk_path": fixture, "idempotency_key": "inst-1"}));
    assert_eq!(replay["idempotency_replayed"], true);
    assert_eq!(replay["session_id"], sid);

    // Tree before launch is a structured error, not a fake tree.
    let early = call(&mut s, 3, "tree", json!({"session_id": sid}));
    assert_eq!(early["structuredContent"]["error"]["code"], "LAUNCH_FAILED");

    let launch = ok(&mut s, 4, "launch", json!({
        "session_id": sid, "package_name": "com.example.notes.fixture"}));
    assert_eq!(launch["activity"], ".MainActivity");
    assert!(launch["initial_tree"]["root"]["children"].is_array());
    let rev0 = launch["initial_tree"]["rev_id"].as_u64().unwrap();

    let full = ok(&mut s, 5, "tree", json!({"session_id": sid}));
    assert_eq!(full["format_returned"], "full");
    assert!(full["pruned_node_count"].as_u64().unwrap() >= 2);
    let full_text = full.to_string();
    assert!(!full_text.contains("super-secret-pin"), "password leaked");
    assert!(full_text.contains("[REDACTED]"));
    assert!(!full_text.contains("hidden_debug_label"), "pruned node leaked");

    // Act: type into search, then tap New Note (fixture transition).
    let typed = ok(&mut s, 6, "act", json!({"session_id": sid, "action": "type",
        "selector": {"resource_id": "search_input"}, "text": "groceries"}));
    assert_eq!(typed["redacted_echo"], false);
    assert!(typed["after_rev_id"].as_u64().unwrap() > typed["before_rev_id"].as_u64().unwrap());
    assert_eq!(typed["diff"]["changed"].as_array().unwrap().len(), 1);

    let tapped = ok(&mut s, 7, "act", json!({"session_id": sid, "action": "tap",
        "selector": {"resource_id": "new_note_btn", "role": "button"}}));
    assert_eq!(tapped["diff"]["added"].as_array().unwrap().len(), 1);
    assert!(tapped["diff"]["changed"].as_array().unwrap().iter()
        .any(|c| c["node"]["text"] == "Note created (fixture)"));

    // Token diff: diff since launch must be far smaller than full tree.
    let diff = ok(&mut s, 8, "tree", json!({"session_id": sid,
        "format": "diff", "since_rev": rev0}));
    assert_eq!(diff["format_returned"], "diff");
    assert_eq!(diff["base_rev_id"], rev0);
    let (full_tok, diff_tok) = (estimate_tokens(&full), estimate_tokens(&diff["diff"]));
    eprintln!("token-diff: full~{full_tok} diff~{diff_tok} (bytes {} vs {})",
        full.to_string().len(), diff["diff"].to_string().len());
    assert!(diff_tok * 2 < full_tok, "diff {diff_tok} not < half of full {full_tok}");

    // Screenshot: real PNG bytes, honest fidelity label.
    let shot = ok(&mut s, 9, "screenshot", json!({"session_id": sid, "format": "png", "scale": 0.5}));
    assert_eq!(shot["mode_fidelity"], "software_layout_approx");
    assert_eq!(shot["screenshot"]["width"], 206);
    assert!(shot["screenshot"]["bytes"].as_u64().unwrap() > 100);
    assert_eq!(shot["screenshot"]["sha256"].as_str().unwrap().len(), 64);
    let webp = call(&mut s, 10, "screenshot", json!({"session_id": sid, "format": "webp"}));
    assert_eq!(webp["structuredContent"]["error"]["code"], "CAPABILITY_UNSUPPORTED");

    // Logs + cursor.
    let logs = ok(&mut s, 11, "logs", json!({"session_id": sid, "level_min": "info"}));
    assert_eq!(logs["log_source"], "jvm_shadow_log");
    assert!(logs["entries"].as_array().unwrap().iter()
        .any(|e| e["message"].as_str().unwrap().contains("note created")));
    let cursor = logs["next_cursor"].as_str().unwrap().to_string();
    let more = ok(&mut s, 12, "logs", json!({"session_id": sid, "cursor": cursor}));
    assert_eq!(more["entries"].as_array().unwrap().len(), 0);

    // Assert pass + fail (failure is a result, not an error).
    let pass = ok(&mut s, 13, "assert", json!({"session_id": sid, "assertions": [
        {"id": "status", "kind": "text_equals",
         "selector": {"resource_id": "status_text"}, "expected_text": "Note created (fixture)"},
        {"kind": "node_count", "selector": {"role": "list_item"},
         "expected_count": 3, "count_op": "eq"},
        {"kind": "package_is", "expected_value": "com.example.notes.fixture"},
        {"kind": "log_contains", "expected_text": "note created"},
    ]}));
    assert_eq!(pass["passed"], true, "{pass}");
    assert_eq!(pass["failure_screenshot"], Value::Null);
    let fail = ok(&mut s, 14, "assert", json!({"session_id": sid, "assertions": [
        {"kind": "text_contains", "selector": {"resource_id": "header_title"},
         "expected_text": "Nope"}]}));
    assert_eq!(fail["passed"], false);
    assert_eq!(fail["failure_screenshot"]["format"], "png");
}

#[test]
fn honest_rejections() {
    let mut s = McpServer::new();
    // Emulator mode: not implemented, no silent fallback.
    let r = call(&mut s, 1, "install", json!({"mode": "emulator", "apk_path": "x.apk"}));
    assert_eq!(r["structuredContent"]["error"]["code"], "CAPABILITY_UNSUPPORTED");
    // Missing file.
    let r = call(&mut s, 2, "install", json!({"mode": "render", "apk_path": "/nope/fixture.json"}));
    assert_eq!(r["structuredContent"]["error"]["code"], "APK_INVALID");
    // Bare APK (PK magic) cannot render.
    let apk = std::env::temp_dir().join("amulator-fake.apk");
    std::fs::write(&apk, b"PK\x03\x04fake").unwrap();
    let r = call(&mut s, 3, "install",
        json!({"mode": "render", "apk_path": apk.to_str().unwrap()}));
    assert_eq!(r["structuredContent"]["error"]["code"], "CAPABILITY_UNSUPPORTED");
    assert!(r["structuredContent"]["error"]["message"].as_str().unwrap().contains("Bare APK"));
    // Unknown package launch without install.
    let r = call(&mut s, 4, "launch", json!({"package_name": "com.unknown.app"}));
    assert_eq!(r["structuredContent"]["error"]["code"], "LAUNCH_FAILED");
    // Embedded fixture launches directly (pre-installed sample).
    let out = ok(&mut s, 5, "launch", json!({"package_name": "com.example.notes.fixture"}));
    assert!(out["session_id"].as_str().unwrap().starts_with("ses_"));
}

#[test]
fn base_transcribed_fixture_installs() {
    // Parallel BASE lane fixture shape (fixture+root, test_tag identity).
    let path = format!("{}/../../fixtures/base/dashboard.tree.json", env!("CARGO_MANIFEST_DIR"));
    if !std::path::Path::new(&path).exists() {
        return; // fixture lane not present in this checkout
    }
    let mut s = McpServer::new();
    let install = ok(&mut s, 1, "install", json!({"mode": "render", "apk_path": path}));
    let sid = install["session_id"].as_str().unwrap().to_string();
    let pkg = install["package_name"].as_str().unwrap().to_string();
    assert!(pkg.starts_with("fixture."));
    ok(&mut s, 2, "launch", json!({"session_id": sid, "package_name": pkg}));
    let tree = ok(&mut s, 3, "tree", json!({"session_id": sid}));
    assert!(tree.to_string().contains("drawer_button"));
    let act = ok(&mut s, 4, "act", json!({"session_id": sid, "action": "tap",
        "selector": {"resource_id": "drawer_button"}}));
    assert!(act["target_ref"].as_str().unwrap().starts_with("n_"));
}

#[test]
fn am03_non_clickable_tap_and_regex_mode_are_structured() {
    // AM-03 parity: header_title is enabled/visible but clickable=false;
    // regex text_match (incl. invalid pattern "[") must be a structured
    // error in the fixture engine, never a crash or silent tap.
    let mut s = McpServer::new();
    let out = ok(&mut s, 1, "launch",
        json!({"package_name": "com.example.notes.fixture"}));
    let sid = out["session_id"].as_str().unwrap().to_string();
    let r = call(&mut s, 2, "act", json!({"session_id": sid, "action": "tap",
        "selector": {"resource_id": "header_title"}}));
    assert_eq!(r["isError"], true);
    assert_eq!(r["structuredContent"]["error"]["code"],
        "ELEMENT_NOT_ACTIONABLE");
    assert!(r["structuredContent"]["error"]["message"].as_str().unwrap()
        .contains("not clickable"));
    let r = call(&mut s, 3, "act", json!({"session_id": sid, "action": "tap",
        "selector": {"text": "[", "text_match": "regex"}}));
    assert_eq!(r["isError"], true);
    assert_eq!(r["structuredContent"]["error"]["code"],
        "CAPABILITY_UNSUPPORTED");
    // Clickable button still taps.
    ok(&mut s, 4, "act", json!({"session_id": sid, "action": "tap",
        "selector": {"resource_id": "new_note_btn"}}));
}
