# src/ — Python Reference & Contract Stubs

Python 3 stdlib packages: render fixture/contract stub plus MCP `mode=emulator` phone-mode adb backend (RAM-gated, fake-adb tested, live online NOT_VERIFIED); no live Robolectric driver.

## Current packages

| Package | Responsibility |
| --- | --- |
| `capability_probe/` | Host/target detection (`kvm`, `adb`, `java`, OS, RAM) and `CapabilityReport` JSON CLI |
| `render_bridge/` | Semantic-tree normalization/pruning/diff engine, 1:1 PNG stub, APK/AAB intake classification, selector/assertions, RPC framing (`normalize_worker_error()`), and `StubRenderSession` / `fixture_session()` |
| `mcp_server/` | MCP stdio server (`initialize`, 11-tool `tools/list`); fixture/render stub plus `mode=emulator` phone backend (`session_registry.py`, `emulator_*.py`, loads `../scripts/phone_mode.py`, `RAM_GATE_BLOCKED` offline under gate, never auto-boots); `network`/`env` structured `CAPABILITY_UNSUPPORTED` |

Planned drivers (`device/` ADB, live Robolectric `render` worker) remain unimplemented; the human UI lives in `../app/` and `../ui/`.

## Rules when code lands here

- One feature package per directory, each with its own short README
  or `CONTEXT.md` entry when it grows.
- 400-line cap per file; small single-purpose modules.
- Uniform internal `Driver` interface across the three modes;
  mode-specific limits surface as structured capability errors.
- Tests in `../tests/` are the proof for every package.
- No secrets, signing keys, system images, or APKs in this tree
  (see `../.gitignore` and `../.aiignore`).
