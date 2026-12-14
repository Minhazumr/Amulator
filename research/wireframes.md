# Amulator — Low-fi wireframes

Companion to [`wireframes.html`](wireframes.html) (open in any browser; no
build, no scripts, no network).

**Honest status:** research sketch only. Amulator is a prototype scaffold —
no emulator, MCP server, driver, device connection, or test runner exists
yet. All names, sessions, counts, logs, and errors in the wireframes are
fictional sample data for layout review, never live results.

Sources: `../CONCEPT.md`, `../docs/ARCHITECTURE.md`, `../spec/MCP-API.md`,
`../ui/CRITIQUE.md`. Shell direction stays Material You + dark developer
panel toggle; these wireframes are grayscale on purpose so structure is
judged before colour/brand.

## Screens list

| # | Screen | Purpose | Entry → exit |
| --- | --- | --- | --- |
| 1 | Home / Devices | Which modes can this host really run? Start from APK or recent session | Launch → probe (2) or session (3) |
| 2 | Capability probe | Selected mode + reason, blockers, unsupported features, explicit slow-TCG override | Home / first run → session (3) |
| 3 | Session: phone + tree | Agent-primary core: semantic tree + diff, act by selector, screenshot on demand, MCP trace | Install/launch → results (4), snapshots/logs (5) |
| 4 | Test run results + diff | Pass/fail per assertion; added/removed/changed nodes and screenshot only at failure | Run ends → back into session at failure revision |
| 5 | Snapshots / Logs | Named checkpoints labelled by mode kind; filtered, redacted, cursor-paged logs | Session → restore/reset → session |
| 6 | Settings / Permissions | Localhost-only control plane, per-agent read/write/sensitive scopes, caps, expiry, revoke, audit | Any screen → back |
| 7 | Empty state | First run: no APK/session/device; teach modes, offer the path that works here | Launch → probe (2) |
| 8 | Error state | Structured error (`code`, `category`, `retryable`, `capability_gap`, `hint`), same for human and agent | Any failure → capability report or fix |

Flow: `1 → 2 → 3 → 4`, with `5` off the session, `6` global, and `7`/`8`
able to replace any screen.

## Design decisions the wireframes lock in

1. **Honesty first, above the fold.** Blocked modes stay visible with their
   blocker code (`NO_HARDWARE_VIRT`, `NO_ADB_DEVICE`); limits (`render` ≠
   real Android, `device` = no VM snapshots) are printed on the control,
   not hidden in tooltips or docs.
2. **Tree first, pixels on demand.** Screen 3 defaults to the semantic tree
   and its diff; the phone is a mirror, screenshot is an explicit button
   (or auto-captured only on assertion failure, screen 4). No video stream.
3. **Act by meaning.** Primary actions are selectors (`id=pay`); raw
   coordinates exist only as a labelled fallback for sparse-tree canvas /
   game UIs.
4. **No silent fallback.** Slow software emulation (TCG) is an explicit,
   warned, off-by-default override (screen 2). Errors say
   `retryable: no` when retrying cannot help (screen 8).
5. **Redaction is not a setting.** Password fields and tokens show
   `[REDACTED]` in tree, logs, and echoes; destructive device commands
   (`fastboot`, flashes) are blocked with no UI off-switch (screen 6).
6. **Agent parity, bounded.** Per-agent read/write/sensitive scopes with
   mandate cap, expiry, confirmation for sensitive actions, instant
   revoke, and an audit log carrying agent identity (screen 6).
7. **Token economy is visible.** Tree revision and approximate token cost
   sit in the session/run headers so humans see what the agent paid for.

## Annotation index

Pins in the HTML match the numbered list under each frame. Summary:
1 = mode availability before marketing; 2 = probe reason + unsupported
list; 3 = synced phone/tree selection, on-demand screenshot, redaction;
4 = failure row + 3-line diff; 5 = snapshot kind per mode; 6 = localhost
fact, scopes, non-toggleable safety; 7 = empty teaches the fix;
8 = plain cause first, machine fields second.

## Open questions (not decided by these wireframes)

- Does the developer panel replace the right column of screen 3, or dock
  below it on narrow windows?
- Run history: list in-app (screen 4) vs files-only export for CI?
- Snapshot naming/retention limits per mode, and disk-budget warnings.
- Where network-mock and `set_env` (time/location/locale) controls live —
  session screen vs a separate "Environment" panel (not sketched yet).
- Accessibility pass (contrast, focus order, target size) is required at
  hi-fi; low-fi only keeps semantic HTML and visible focus.

## Verification

- Files exist; HTML is static, script-free, grayscale-only, real text.
- Every screen named in the task is present: home/devices, capability
  probe, session phone+tree, test run results diff, snapshot/logs,
  settings/permissions, empty, error.
- Not verified: visual rendering in a browser (no screenshot taken),
  hi-fi design, and any product behaviour — none exists yet.
