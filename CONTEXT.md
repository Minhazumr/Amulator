# CONTEXT.md — Amulator repo map

Read this first. It is the index; details live in the linked files.

## Status in one line

Prototype scaffold + Python stdlib v0.1 stubs: capability probe CLI,
render-bridge Phase 0 sample stub, and MCP stdio stub (`initialize` +
11-tool `tools/list` + structured unimplemented errors). No live
emulator, Robolectric JVM worker, or ADB driver is implemented yet.
Never describe planned or stubbed capability as working.
Stack decided 2026-12-14 (ADR-001, spike-gated): Tauri 2 shell +
TypeScript/HTML/CSS Fluent UI + shared Rust core (headless MCP binary
separate from GUI); JVM/QEMU/ADB as supervised sidecars only. Spike
gates G1–G5 not yet run; no Rust/Tauri code exists yet.

## Map

| Path | What it is |
| --- | --- |
| `README.md` | Public-facing showcase; honest prototype framing |
| `CONCEPT.md` | One-page concept, modes, team assignment |
| `docs/ARCHITECTURE.md` | v0.1 spec: modes, agent API/MCP, capability probe, security, packaging, size budget, honest limits |
| `docs/RENDER-BRIDGE.md` | `render` mode bridge spec (v0.1 planned; Phase 0 Python sample stub in `src/render_bridge/`) |
| `docs/RENDER-SPIKE-PLAN.md` | Real Robolectric/JVM worker spike plan: verified no-Java/no-KVM VM, intake decision table, milestones M0–M6 + acceptance, Paparazzi/Roborazzi fallback |
| `docs/adr/ADR-001-cross-platform-stack.md` | Stack decision: Tauri 2 + Rust core + sidecar drivers; rejected Electron/Flutter/Avalonia/MAUI/Compose/Qt/native shells; spike gates G1–G5 |
| `DESIGN-SYSTEM.md` | Design system v3: Windows 11 Fluent lite corporate (owner-approved hi-fi), macOS variant same layout; supersedes Material You default |
| `ui/hifi.html` + `ui/hifi-win-*.png` / `ui/hifi-mac-*.png` | Approved hi-fi: Fluent (Windows) and macOS variant, Home/Session/Results; static, sample data |
| `ui/index.html` | Earlier recommended shell (Material You + dark developer toggle); superseded by Fluent hi-fi, kept as reference |
| `ui/01-windows-fluent.html` | Explored direction: Windows Fluent (became the approved primary) |
| `ui/02-material-you.html` | Explored direction: Material You (superseded as default shell) |
| `ui/03-dark-developer.html` | Explored direction: Dark Developer (developer details now collapsed in status bar, never GUI default) |
| `ui/CRITIQUE.md` | UI comparison and recommendation |
| `src/capability_probe/` | Python stdlib host/target probe CLI (`kvm`, `adb`, `java`, OS, RAM -> `CapabilityReport` JSON) |
| `src/render_bridge/` | Python stdlib Phase 0 + contract stub (sample tree, redaction/pruning, 1:1 PNG, APK/AAB intake classification, selector/diff, RPC framing, act/snapshot/reset semantics; no JVM/Android) |
| `src/mcp_server/` | Python stdlib MCP stdio stub (`initialize`, 11-tool `tools/list`, structured errors) |
| `tests/` | `unittest` suite for `capability_probe`, `render_bridge`, `mcp_server` contract (schema vs `tools/list`, error shapes, idempotency/audit fields), and token benchmark invariants |
| `benchmarks/token_benchmark.py` | Stdlib token benchmark: Amulator compact/diffed tree vs representative (not live-captured) Appium XML / Maestro JSON hierarchy formats on fixture screens |
| `docs/TOKEN-BENCHMARK.md` | Token benchmark method, 2026-12-14 results, caveats; diff is the win, full tree only modestly smaller than verbose formats |
| `spec/MCP-API.md` | Agent API & MCP v0.1 spec (11-tool surface, `CapabilityReport`, errors, idempotency) |
| `spec/tools.schema.json` | Machine-readable JSON Schema Draft 2020-12 for the 11 MCP tools |
| `research/competitive.md` | Competitive research vs AVD, Genymotion, BlueStacks, Appium, Maestro, Firebase Test Lab, BrowserStack, Robolectric/Paparazzi/Roborazzi; pricing caveats, gaps, differentiation (2026-12-14) |
| `LICENSE` | Apache-2.0 full text |
| `AGENTS.md` | Rules for AI agents working in this repo |
| `.aiignore` | Paths agents should not load by default |
| `.gitignore` | Build artifacts, images, secrets, local state |

## Core design commitments (from CONCEPT + ARCHITECTURE)

1. Agent-first: semantic UI tree + diffs by default, screenshot on demand.
2. One agent contract across three modes: `render` (Robolectric),
   `emulator` (QEMU/crosvm + reused AOSP image), `device` (ADB).
3. Honest capability reporting: probe first, structured errors,
   no silent fallback (e.g. no slow TCG emulation by default).
4. Token economy: compact trees, pruning, server-side assertions.
5. Small footprint: thin core; heavy runtimes fetched per mode.
6. Human UI is secondary: Windows 11 Fluent lite corporate primary
   (owner-approved hi-fi), macOS variant same layout, Linux must run;
   MCP/developer details collapsed in status bar, never GUI default.
   Stack: Tauri 2 + Rust core, spike-gated (ADR-001).
7. Security: localhost-only control plane, untrusted APKs sandboxed,
   password fields redacted in trees/logs.
8. Open-source core + donations; paid cloud runner only later.

## Open questions / not decided

- Spike gates G1–G5 (ADR-001 §7): size/RAM, Fluent + accessibility,
  headless MCP, process kill-tree, packaging/signing per OS.
- Aligning `docs/ARCHITECTURE.md` §1/§4.6/§7 (still Material You /
  generic packaging) with ADR-001 + DESIGN-SYSTEM.md.

- Whether/when the repo goes public; contributions are not open yet.
