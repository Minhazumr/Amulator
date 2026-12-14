# AGENTS.md — rules for AI agents in this repo

Applies to every AI agent (local or cloud) working here, with the
same standing as a human contributor and per-task permissions.

## Read first

1. `CONTEXT.md` — repo map and current status.
2. `CONCEPT.md` and `docs/ARCHITECTURE.md` before design or code work.
3. `ui/CRITIQUE.md` before UI work.

## Honesty rules (non-negotiable)

- This is a prototype scaffold. Never claim a feature works unless
  you ran it and can show the output. Planned ≠ implemented.
- Mockup data is sample data. Label it as such; never present it as
  live device, session, or test results.
- Capability limits stay visible: `render` is not real Android,
  `emulator` needs hardware virtualization, `device` has no VM
  snapshots. Do not soften these in docs or UI copy.
- `LICENSE` is a placeholder note until the owner replaces it with
  the full Apache-2.0 text. Do not describe the project as already
  Apache-2.0-licensed in public-facing copy without that caveat.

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

- Default shell: Material You (`ui/02` tokens). Developer density
  lives behind the dark developer panel toggle (`ui/03` tokens).
  Fluent (`ui/01`) is a later theme variant, not a third layout.
- Real text and tokenized CSS variables only; no AI-rendered
  screenshots of UI.
- Agent-primary information (semantic tree, MCP status, capability
  honesty, token counts) must not be hidden from the developer view.
- Accessibility: check contrast, focus visibility, and touch target
  size; dark panel included.

## Verification

- Before reporting done: list changed files, run whatever checks
  exist (today: file presence and HTML sanity), and state plainly
  what was not verified.
- Specialist review + owner-side verification gate every deliverable.
  No slop.
