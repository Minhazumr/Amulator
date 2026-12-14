# CONTEXT.md — Amulator repo map

Read this first. It is the index; details live in the linked files.

## Status in one line

Prototype scaffold only: concept + architecture draft + static UI
mockups. No emulator, MCP server, driver, or package exists yet.
Never describe planned capability as working.

## Map

| Path | What it is |
| --- | --- |
| `README.md` | Public-facing showcase; honest prototype framing |
| `CONCEPT.md` | One-page concept, modes, team assignment |
| `docs/ARCHITECTURE.md` | v0.1 spec: modes, agent API/MCP, capability probe, security, packaging, size budget, honest limits |
| `ui/index.html` | Recommended shell: Material You (from `ui/02`) + dark developer panel toggle (from `ui/03`); static, sample data |
| `ui/01-windows-fluent.html` | Explored direction: Windows Fluent |
| `ui/02-material-you.html` | Explored direction: Material You (chosen default shell) |
| `ui/03-dark-developer.html` | Explored direction: Dark Developer (chosen as toggle panel) |
| `ui/CRITIQUE.md` | UI comparison and recommendation |
| `src/README.md` | What source will live in `src/` (none yet) |
| `tests/README.md` | What tests will live in `tests/` (none yet) |
| `spec/` | Reserved for protocol/API specs (empty) |
| `LICENSE` | Apache-2.0 placeholder note — full text TODO before public release |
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
- Copyright holder line for the Apache-2.0 `LICENSE`.
- Whether/when the repo goes public; contributions are not open yet.
