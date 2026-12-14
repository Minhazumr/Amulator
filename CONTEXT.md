# CONTEXT.md — Amulator repo map

Read this first. It is the index; details live in the linked files.

## Status in one line

Prototype scaffold + Python stdlib v0.1 stubs: capability probe CLI,
render-bridge Phase 0 sample stub, and MCP stdio stub (`initialize` +
11-tool `tools/list` + structured unimplemented errors). No live
emulator, Robolectric JVM worker, or ADB driver is implemented yet.
Never describe planned or stubbed capability as working.

## Map

| Path | What it is |
| --- | --- |
| `README.md` | Public-facing showcase; honest prototype framing |
| `CONCEPT.md` | One-page concept, modes, team assignment |
| `docs/ARCHITECTURE.md` | v0.1 spec: modes, agent API/MCP, capability probe, security, packaging, size budget, honest limits |
| `docs/RENDER-BRIDGE.md` | `render` mode bridge spec (v0.1 planned; Phase 0 Python sample stub in `src/render_bridge/`) |
| `ui/index.html` | Recommended shell: Material You (from `ui/02`) + dark developer panel toggle (from `ui/03`); static, sample data |
| `ui/01-windows-fluent.html` | Explored direction: Windows Fluent |
| `ui/02-material-you.html` | Explored direction: Material You (chosen default shell) |
| `ui/03-dark-developer.html` | Explored direction: Dark Developer (chosen as toggle panel) |
| `ui/CRITIQUE.md` | UI comparison and recommendation |
| `src/capability_probe/` | Python stdlib host/target probe CLI (`kvm`, `adb`, `java`, OS, RAM -> `CapabilityReport` JSON) |
| `src/render_bridge/` | Python stdlib Phase 0 stub (synthetic sample tree, redaction/pruning, 1:1 PNG stub) |
| `src/mcp_server/` | Python stdlib MCP stdio stub (`initialize`, 11-tool `tools/list`, structured errors) |
| `tests/` | `unittest` suite for `capability_probe`, `render_bridge`, and `mcp_server` contract |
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
6. Human UI is secondary: Material You shell, developer panel toggle;
   Fluent tokens as a later Windows theme variant.
7. Security: localhost-only control plane, untrusted APKs sandboxed,
   password fields redacted in trees/logs.
8. Open-source core + donations; paid cloud runner only later.

## Open questions / not decided

- Implementation language and repo layout for the control plane.
- Exact MCP tool schemas (to land in `spec/`).

- Whether/when the repo goes public; contributions are not open yet.
