# CONTEXT.md — Amulator repo map

Read this first. It is the index; details live in the linked files.

## Status in one line

Prototype scaffold + Python stdlib v0.1 stubs + Rust render-mode MVP
(2026-12-15, `docs/RENDER-MVP.md`): MCP `install/launch/tree/act/
screenshot/logs/assert` usable against a declarative fixture
(`fixtures/render-app/`, also `fixtures/base/` transcribed tree) with
token diffs — sample fixture engine, NOT real Android/Robolectric;
`network/env/snapshot/reset` still structured-unimplemented. No live
emulator, Robolectric JVM worker, or ADB driver is implemented yet.
Never describe planned or stubbed capability as working.
Stack decided 2026-12-14 (ADR-001, spike-gated): Tauri 2 shell +
TypeScript/HTML/CSS Fluent UI + shared Rust core (headless MCP binary
separate from GUI); JVM/QEMU/ADB as supervised sidecars only.
Rust spike 2026-12-14 (`docs/TAURI-SPIKE.md`): Cargo workspace
`crates/core|mcp|cli` built+tested on Linux (headless `amulator-mcp`
643,664 B, idle RSS 10.5 MiB, G3 evidence Linux-only); Tauri shell
`crates/shell` NOT compiled on this VM (no WebKitGTK dev libs).
Sprint 2026-12-15: Fluent GUI wired to core state — shell `app_state`
command (`crates/core/src/state.rs`: capability + MCP stub state +
empty results + null session) rendered by `app/core-state.js`/
`main.js` on Home/Devices/Results + collapsed developer details;
browser fallback stays labelled SAMPLE, session/settings stay sample
(no driver). Win/mac/Linux unsigned CI canonicalised in
`.github/workflows/build.yml` (`packaging.yml` = manual caller) with
`scripts/size_ram_gate.py` G1 gate (≤35 MiB download, ≤90 MiB
unpacked, ≤120 MiB idle RAM; Windows RAM not measured yet).
CI has NOT run (no push); gates G1/G2/G4/G5 not passed.

## Map

| Path | What it is |
| --- | --- |
| `README.md` | Public-facing showcase; honest prototype framing |
| `CONCEPT.md` | One-page concept, modes, team assignment |
| `docs/ARCHITECTURE.md` | v0.1 spec: modes, agent API/MCP, capability probe, security, packaging, size budget, honest limits |
| `docs/RENDER-BRIDGE.md` | `render` mode bridge spec (v0.1 planned; Phase 0 Python sample stub in `src/render_bridge/`) |
| `docs/RENDER-SPIKE.md` | AG-AM-01 render spike decision: external Robolectric 4.16.1/RNG JVM sidecar + source render bundle, proof plan P0–P5, measured `WorkerProof` RSS/blockers, budget & next-step files |
| `docs/RENDER-SPIKE-PLAN.md` | Real Robolectric/JVM worker spike plan: verified no-Java/no-KVM VM, intake decision table, milestones M0–M6 + acceptance, Paparazzi/Roborazzi fallback |
| `docs/ROBOLECTRIC-OFFLINE-CACHE.md` | AG-AM-03 DevOps plan (not yet executed): `curl`-seeded offline Maven cache for Robolectric 4.16.1 + API 34 closure, deterministic artifact manifest methods, SHA-256 checks, size/RAM gates, zero spend |
| `docs/adr/ADR-001-cross-platform-stack.md` | Stack decision: Tauri 2 + Rust core + sidecar drivers; rejected Electron/Flutter/Avalonia/MAUI/Compose/Qt/native shells; spike gates G1–G5 |
| `DESIGN-SYSTEM.md` | Design system v3: Windows 11 Fluent lite corporate (owner-approved hi-fi), macOS variant same layout; supersedes Material You default |
| `ui/hifi.html` + `ui/hifi-win-*.png` / `ui/hifi-mac-*.png` | Approved hi-fi: Fluent (Windows) and macOS variant, Home/Session/Results; static, sample data |
| `app/` | Fluent frontend (Tauri `frontendDist`): Home/Running/Results/Devices/Settings; in Tauri renders core `app_state` (Home/Devices/Results/dev-details), browser fallback SAMPLE-labelled; developer/MCP details collapsed, never auto-expanded; mac token variant, no fake window controls |
| `docs/PACKAGING.md` + `.github/workflows/build.yml` (`packaging.yml` caller) | Unsigned dev CI: Win NSIS/MSI, mac app/DMG, Linux deb/rpm + headless MCP, checksums, size/RAM gate; signing path + G5 checklist; CI untested until first push/run |
| `ui/index.html` | Earlier recommended shell (Material You + dark developer toggle); superseded by Fluent hi-fi, kept as reference |
| `ui/01-windows-fluent.html` | Explored direction: Windows Fluent (became the approved primary) |
| `ui/02-material-you.html` | Explored direction: Material You (superseded as default shell) |
| `ui/03-dark-developer.html` | Explored direction: Dark Developer (developer details now collapsed in status bar, never GUI default) |
| `ui/CRITIQUE.md` | UI comparison and recommendation |
| `src/capability_probe/` | Python stdlib host/target probe CLI (`kvm`, `adb`, `java`, OS, RAM -> `CapabilityReport` JSON) |
| `src/render_bridge/` | Python stdlib Phase 0 + contract stub (sample tree, redaction/pruning, 1:1 PNG, APK/AAB intake classification, selector/diff, RPC framing, act/snapshot/reset/logs/assertions over `StubRenderSession`; no JVM/Android) |
| `src/mcp_server/` | Python stdlib MCP stdio stub (`initialize`, 11-tool `tools/list`, structured errors); AG-AM-02: `install/launch/tree/act/screenshot/logs/snapshot/reset/assert` (UI+log predicates) dispatch to `StubRenderSession` sample/fixture (`session_tools.py`, `observe_tools.py`, bare APK rejected), while `network`, `env`, and `assert` `network_*` validate inputs and return structured `CAPABILITY_UNSUPPORTED` |
| `crates/core/src/render/` + `fixtures/render-app/` + `docs/RENDER-MVP.md` | Render fixture engine: 7 MCP tools vs declarative fixture (diff/redact/PNG/logs/assert), honest not-Android labelling, measured token diff |
| `Cargo.toml` + `crates/core|mcp|cli` | Rust workspace: core probe/tools/errors/state snapshot, MCP stdio, headless `amulator-mcp` binary (tested Linux) |
| `scripts/size_ram_gate.py` | G1 gate: artifact download/unpacked size + idle MCP RSS vs §8 budgets; unmeasured RAM never passes silently |
| `crates/shell/` | Tauri 2 Fluent shell scaffold (excluded from workspace; not compiled on spike VM) |
| `docs/TAURI-SPIKE.md` | Spike report: feasibility, measurements, exact blockers, gate status |
| `.github/workflows/build.yml` | Untested unsigned Win/mac/Linux artifact builds (manual/tag) |
| `worker/jvm-proof/` | Pure-Java JVM worker proof (2026-12-15): real process + `protocol.py` framing, handshake/shutdown, fixture lane (`load_fixture`/`render_screen`/`act` selector-resolve, `executed:false`), `robolectric_available:false`; toolchain record (Temurin JDK 17.0.21.1+2 + Android SDK in `~/workspace/toolchains/`), blockers + unblock paths in `ROBOLECTRIC-ATTEMPT.md` |
| `fixtures/base/` | BASE dashboard tree fixture transcribed from v017 Roborazzi screenshot (45 nodes, PNG + provenance/hashes; sample data, not captured semantics); `render_bridge.fixture_session()` selector-act over it, `test_tag` in canonical tree/selector |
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
