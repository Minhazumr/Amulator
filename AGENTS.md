# AGENTS.md — rules for AI agents in this repo

Applies to every AI agent (local or cloud) working here, with the
same standing as a human contributor and per-task permissions.

## Read first

1. `CONTEXT.md` — repo map and current status.
2. `CONCEPT.md` and `docs/ARCHITECTURE.md` before design or code work.
3. `DESIGN-SYSTEM.md` and `docs/adr/ADR-001-cross-platform-stack.md`
   before UI or stack work; `ui/CRITIQUE.md` is historical reference.

## Honesty rules (non-negotiable)

- This is a prototype scaffold. Never claim a feature works unless
  you ran it and can show the output. Planned ≠ implemented.
- Mockup data is sample data. Label it as such; never present it as
  live device, session, or test results.
- Capability limits stay visible: `render` is not real Android,
  `emulator` needs hardware virtualization, `device` has no VM
  snapshots. Do not soften these in docs or UI copy.
- `LICENSE` contains the full Apache-2.0 text.

## Code standards (owner mandate, stack-wide)

- Small single-purpose files, 400-line cap; split before exceeding.
- Feature packages, not god files. Fix existing code; never scaffold
  a replacement beside it.
- Rules as data where practical; tests are the proof, not prose.
- Keep `CONTEXT.md` current when structure changes.
- Token-friendly: compact names, no boilerplate dumps, respect
  `.aiignore`.

## Permissions

- Read/write inside this repo for the assigned task.
- No external communication, no publishing, no spending, no pushing
  to remotes, and no deleting owner documents without explicit
  owner instruction for that action.
- Sensitive actions (secrets, credentials, network egress, device
  control) need explicit confirmation and an audit trail.
- Never commit secrets, signing keys, tokens, or personal data.
  Check `.gitignore` before adding new artifact types.

## UI rules

- Default shell: Windows 11 Fluent, lite corporate (`DESIGN-SYSTEM.md`
  v3, owner-approved hi-fi `ui/hifi.html` / `ui/hifi-win-*.png`).
  This supersedes the earlier Material You default (`ui/02`) by owner
  direction 2026-12-14. macOS variant: same layout/copy, native mac
  shell (`ui/hifi-mac-*.png`). Linux must run credibly. Material You
  and Dark Developer (`ui/02`, `ui/03`) are reference only.
- Stack (ADR-001, spike-gated): Tauri 2 shell, TypeScript + semantic
  HTML/CSS, shared Rust core; headless MCP binary separate from GUI;
  JVM/QEMU/ADB only as supervised sidecar processes. GUI owns no
  session/driver logic. Do not start production build-out before
  spike gates G1–G5 pass or the owner waives a named gate.
- Developer details (MCP, semantic tree, logs, token counts) live
  collapsed in the status-bar expander only: never GUI default,
  failure does not auto-expand. Capability honesty and SAMPLE labels
  stay visible on the main surface.
- Real text and tokenized CSS variables only; no AI-rendered
  screenshots of UI. Native window behaviour first; never fake
  another OS's window controls in content.
- Accessibility: AA contrast, visible focus, full keyboard path,
  screen-reader smoke (NVDA/VoiceOver/Orca), 200% scaling reflow,
  targets >=40px per design system.

## Verification

- Before reporting done: list changed files, run whatever checks
  exist (today: file presence and HTML sanity), and state plainly
  what was not verified.
- Specialist review + owner-side verification gate every deliverable.
  No slop.
