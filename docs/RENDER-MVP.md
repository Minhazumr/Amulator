# Render-mode MVP (Day 1 sprint, 2026-12-15)

Rust MCP/core tools usable against a fixture. Honesty first: this is a
**declarative fixture engine**, not real Android and not Robolectric
(JVM worker blocked — see `worker/jvm-proof/ROBOLECTRIC-ATTEMPT.md`).
Capability reports say so (`not_real_android: true`, `robolectric:
false`, `is_sample_data: true`). A bare APK/AAB is rejected with
`CAPABILITY_UNSUPPORTED`, never silently "rendered".

## Implemented (7 of 11 tools)

| Tool | Behaviour |
| --- | --- |
| `install` | `apk_path` = `render-fixture.json` (or its directory), or a transcribed-tree fixture (`fixture`+`root`, e.g. `fixtures/base/dashboard.tree.json`; `test_tag` → `resource_id`). Creates/reuses session, idempotency-key replay, SHA-256 of fixture bytes, honest `CapabilityReport`. `mode: emulator/device` → structured unsupported, no silent fallback. |
| `launch` | Installed package (or embedded sample `com.example.notes.fixture` with no session). Returns `initial_tree`; `pid: null` (no process exists). |
| `tree` | Normalized/pruned/redacted semantic tree (passwords `[REDACTED]`, invisible/zero-area/decorative pruned), `full` or `diff` since `since_rev` (32-rev history; evicted → full + `fallback_reason`), `max_depth`/`max_nodes`/`root_selector`. |
| `act` | Selector (ref/resource_id/text/content_desc/role/class/within/index) or coords hit-test; tap/long/double/type/clear/scroll/swipe/back/home/keyevent/wait_idle; checkbox toggle, password `redacted_echo`, declarative fixture `transitions` (set_text/add_child/log), returns `TreeDiff` by default. `text_match: regex` → structured unsupported. |
| `screenshot` | PNG only (webp → unsupported), layout approximation: node bounds as role-coloured rects, `mode_fidelity: software_layout_approx`, scale/crop, own DEFLATE encoder (no new crates). |
| `logs` | Session log buffer (`jvm_shadow_log` label), cursor/tail/limit, level/tag/package/query filters, secret-pattern redaction counted. |
| `assert` | tree_exists/not, text_equals/contains, node_state, node_count, activity_is, package_is, log_contains/not; `match: all/any`; failure returns `passed: false` + failure screenshot (not an error). Network kinds honestly fail as unsupported. |

Not implemented: `network`, `env`, `snapshot`, `reset` — structured
`CAPABILITY_UNSUPPORTED` errors, as before.

## Fixture format

`fixtures/render-app/render-fixture.json`: sample Notes app
(`is_sample_data: true`) — package/version/activity/viewport, raw
`tree`, declarative `transitions` (rules-as-data), `seed_logs`.
Code: `crates/core/src/render/{mod,session,observe,tree,selector,png,deflate}.rs`
(each <400 lines), dispatched from `crates/mcp/src/lib.rs`.

## Token diff (measured 2026-12-15, release binary over stdio)

Full tree response 4,269 bytes; one tap's `act` diff 1,357 bytes;
`tree format=diff` since launch rev 1,357 bytes (~68% smaller).
Integration test (type + tap, diff vs full): ~420 vs ~954 estimated
tokens (bytes 1,677 vs 3,815). Estimate = bytes/4, labelled as such;
bytes are exact. Diff nodes still carry full TreeNode shape per spec,
so the win grows with screen size / unchanged-node count.

Screenshot at scale 0.5: 2,999-byte PNG (206×457), verified decodable
(Python zlib) with matching SHA-256.

## Verification

- `cargo test --workspace`: 14 passed (incl. MCP end-to-end in
  `crates/mcp/tests/render_mvp.rs` + BASE fixture install/act).
- Release binary driven over stdio; every response validated against
  `spec/tools.schema.json` `ToolOutputEnvelope`/`ErrorEnvelope`.
- Python suite unchanged: 74 passed. `cargo clippy` clean;
  `cargo fmt` not installed on VM (not installed — no network spend).

## Blockers / next

- Real render = Robolectric JVM worker (egress/RAM blockers, other lane).
- Emulator/device drivers not started; snapshot/reset/env/network stubbed.
- Fixture transitions are hand-written rules, not app logic; BASE
  transcribed fixture has no transitions yet (tap = focus only).
