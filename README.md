# Amulator

**A lightweight Android emulator for agents and humans — honest prototype in the making.**

[![Status](https://img.shields.io/badge/status-honest%20prototype-yellow.svg)](#status--honest-limits) [![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE) [![Agent surface](https://img.shields.io/badge/agent%20surface-MCP%20stdio-purple.svg)](#for-agents) [![Shell](https://img.shields.io/badge/shell%20design-Fluent%20%2B%20macOS%20variant-teal.svg)](#for-humans) [![Tests](https://img.shields.io/badge/tests-215%20Python%20%C2%B7%2016%20Rust-green.svg)](#evidence)

Built for **both agents and humans**, with the agent as the biggest user in mind. Agents get a compact semantic UI tree with diffs instead of screenshots and pixel coordinates. Humans get a clutter-free, lightweight shell that feels native to their OS — plain pass/fail first, developer detail collapsed until asked.

![Approved hi-fi mockup of the Amulator home screen, sample data, nothing connected](ui/hifi-home.svg)

*Approved hi-fi mockup (Windows Fluent; macOS variant in [`ui/`](ui/)). Sample data — not a running app.*

| For agents | For humans | Honest limits |
|---|---|---|
| Semantic tree + step diffs | Calm, native-feeling shell | Preview ≠ real Android |
| Act by meaning, not coordinates | Plain pass/fail, no clutter | Full Android needs virtualization |
| Screenshot only on demand | Developer detail collapsed | Phone mode: no VM snapshots |

## Status — honest limits

**Prototype, not a shipped product.** Today: a fixture-backed MCP/render bridge and Rust core, tested; a Linux headless MCP binary; unsigned Windows/macOS/Linux dev-build workflow. **ATL mode runs real Android apps** on Linux with no KVM (Android Translation Layer under Xvfb, screenshot/coords, no UI tree — [`docs/ATL-MODE.md`](docs/ATL-MODE.md)); real rendering (Robolectric/JVM) is spiked and blocked on host RAM/egress, recorded in [`docs/RENDER-SPIKE.md`](docs/RENDER-SPIKE.md). Nothing here is presented as working beyond what the tests below prove.

## For agents

One MCP (stdio) contract, 11 tools, four modes — fixture `render`, phone-AVD `emulator`, `device`, and real-app `atl` (no UI tree); `network`/`env` structured-unsupported:

`install` · `launch` · `tree` · `act` · `screenshot` · `logs` · `network` · `env` · `snapshot` · `reset` · `assert`

- **Tree first, diffs always.** Roles, labels and state in a compact tree; each step returns what changed. Measured on the fixture: a tap diff is ~68% smaller than the full tree ([`docs/RENDER-MVP.md`](docs/RENDER-MVP.md)).
- **Act by meaning.** Tap/type/swipe target semantic selectors (`resource_id`, `text`, `content_desc`, `role`, `node_ref`), coordinates only as a documented canvas/game fallback.
- **Capability honesty.** Every session probes the host first; unsupported actions fail with structured errors instead of silently degrading. Password fields are redacted in trees and logs.
- Bare APK/AAB (and unimplemented source-built bundles) are rejected in Preview today — sample/fixture JSON only (`fixtures/base/`, `fixtures/render-app/`, `is_sample_data: true`); fixture screenshots are layout approximations, not app pixels.
- Contract: [`spec/MCP-API.md`](spec/MCP-API.md) + [`spec/tools.schema.json`](spec/tools.schema.json).

## For humans

- **Native feeling per OS.** Windows 11 Fluent shell, macOS variant with the same layout and copy, Linux credible — one shared core, no fake window controls.
- **Clutter-free.** Home / Running / Results / Devices. Results say what passed, what failed, and why, in plain words.
- **Developer detail on request.** MCP, tree and log detail lives collapsed in the status bar; it never takes over the screen, including on failure.
- Design: [`DESIGN-SYSTEM.md`](DESIGN-SYSTEM.md), mockups in [`ui/`](ui/) (sample data, labelled).

## Modes

| Mode | Backing | Limit, stated plainly |
|---|---|---|
| Preview (`render`) | Fixture engine today; Robolectric/JVM blocked (RAM/egress) | Not real Android: no native `.so`, no real WebView/Binder |
| Full Android (`emulator`) | AOSP image under QEMU/crosvm | Needs hardware virtualization (KVM/WHPX/HVF) |
| My phone (`device`) | Real phone over ADB | No VM snapshots; reset = app-data clear |
| Translated app (`atl`) | Android Translation Layer process under Xvfb, no KVM | Not a phone OS: no Play services, no UI tree, one app at a time, trusted APKs only |

## Evidence

- Python suite **215 tests**, Rust workspace **16 tests**, Node core-state **5 tests** (AG-AM-49 verified targeted `amulator-core tools::tests` 2/2; remaining suites not re-run in this slice).
- Headless `amulator-mcp` binary built and smoke-tested on Linux against a sample fixture (install/launch/tree/act/screenshot/assert).
- Unsigned Windows/macOS/Linux dev builds in CI ([`.github/workflows/build.yml`](.github/workflows/build.yml)) with a size/RAM gate (≤35 MiB download, ≤90 MiB unpacked, ≤120 MiB idle RAM).
- Architecture, limits and spike evidence: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`CONTEXT.md`](CONTEXT.md), [`CONCEPT.md`](CONCEPT.md).

## Direction

Open-source core; small by design — thin core, heavy runtimes fetched only when a mode needs them. A paid cloud runner reusing the same protocol is a possible later tier. Neither donations nor cloud exist yet.

## License

Apache-2.0. See [`LICENSE`](LICENSE). External contributions are not open yet; the scaffold is being shaped internally first.
