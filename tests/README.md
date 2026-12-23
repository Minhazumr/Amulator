# tests/ — Offline Test Suites

Active offline test suites verifying the Python prototype, Rust core/MCP workspace, and frontend state helpers.

## Current test layers

| Suite | Runner | Measured scope |
| --- | --- | --- |
| Python `unittest` (`tests/test_*.py`) | `python3 -m unittest discover -s tests` | **215 tests** (`tests/test_*.py` across `capability_probe`, `render_bridge`, `mcp_server` contract + envelope guard, `size_ram_gate`, offline pack/classpath/audit/overlap, dependency staging, `BootProbe` sampler, `SandboxProbe`/`SdkProbe`/`NativeProbe`/`AarProbe`/`ComposeProbe` gated harnesses, `repo_hygiene`, and token benchmark invariants) |
| Rust workspace (`crates/{core,mcp}/`) | `cargo test --workspace` | **16 tests**: capability probe, 11-tool registry (`allOf` parity), structured errors, RFC3339 time, render-mode fixture MVP (`7` implemented tools, PNG/DEFLATE, MCP stdio end-to-end) |
| Node core-state (`tests/test_core_state.mjs`) | `node --test tests/test_core_state.mjs` | **5 tests**: `app/core-state.js` state snapshot rendering, honest limits/stub labelling, Tauri IPC fallback |

*(Real Robolectric/Gradle/Android integration tests remain **NOT_VERIFIED**: Micro-step 1 `--sandbox-probe` passed live in `AG-AM-41`, Micro-step 2 `--sdk-probe` live execution is `NOT_EXECUTED`, and Micro-steps 3–5 `--native-probe`, `--aar-probe`, and `--compose-probe` are offline prep only / `NOT_VERIFIED` live.)*

## Rules

- A feature is "done" only when its tests pass and the run output is
  shown; prose is not proof.
- Fixture APKs and system images are fetched/generated locally and
  never committed (see `../.gitignore`).
- Agent testers exercise the agent surface exactly as an external
  agent would: semantic selectors first, screenshots on demand,
  token counts recorded.
- Sample data in tests and mockups must be labeled as sample data.
