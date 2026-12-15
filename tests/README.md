# tests/ — tests (none yet)

**Status: empty by design.** There is no implementation to test yet,
and no test runner is configured. This file records what must exist
before any capability is claimed as working.

## Planned test layers

| Layer | Covers (planned) |
| --- | --- |
| Unit | Semantic-tree normalization, pruning, diff computation; structured-error shapes; capability-probe parsing |
| Contract | MCP tool schemas (`capabilities`, `get_ui_tree`, `act`, `assert`, …) against fixtures in `../spec/` |
| Driver integration | Each mode (`render`, `emulator`, `device`) against a tiny fixture APK: install, launch, tree, act, screenshot, reset |
| Capability honesty | Hosts without virtualization report `emulator` unavailable with a blocker code — never silent TCG fallback |
| Security | Path traversal on `install_apk`, localhost-only binding, password-field redaction in trees/logs |
| UI | Static mockups render, developer-panel toggle works, contrast/focus checks |

## Rules

- A feature is "done" only when its tests pass and the run output is
  shown; prose is not proof.
- Fixture APKs and system images are fetched/generated locally and
  never committed (see `../.gitignore`).
- Agent testers exercise the agent surface exactly as an external
  agent would: semantic selectors first, screenshots on demand,
  token counts recorded.
- Sample data in tests and mockups must be labeled as sample data.
