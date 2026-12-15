# ADR-001: Cross-platform stack — Tauri 2 shell, Rust core, sidecar drivers

- **Status:** Accepted, spike-gated (2026-12-14). Production build-out
  starts only after the gates in §7 pass or the owner waives a named gate.
- **Deciders:** Owner direction (Windows Fluent hi-fi approved; must run
  Windows/macOS/Linux; native-feel lite corporate; agent-first, MCP
  collapsed in GUI; small footprint; agents carry complexity) +
  specialist evaluation below.
- **Inputs:** `DESIGN-SYSTEM.md` (Fluent v3, macOS variant),
  `docs/ARCHITECTURE.md` (modes, size budget), `spec/MCP-API.md`,
  existing HTML hi-fi in `ui/` and Python stdlib stubs in `src/`.

## 1. Context and constraints

Amulator is agent-first: the product is the MCP/control plane over
`render` (JVM/Robolectric), `emulator` (QEMU/crosvm + AOSP image) and
`device` (ADB) modes. The GUI is a secondary, lite corporate observer:
Home / Running / Results / Devices / Settings, plain copy, developer
details (MCP, tree, logs, tokens) collapsed in the status bar and
never auto-expanded. Hard constraints:

1. One GUI codebase for Windows, macOS, Linux; Windows 11 Fluent is
   primary, macOS is the same layout in a native mac shell, Linux must
   run credibly (not a broken port).
2. Size budget (`docs/ARCHITECTURE.md` §8): core download ≤35 MB,
   unpacked ≤90 MB, core RAM ≤120 MB; heavy runtimes (JRE/Robolectric,
   QEMU + system image) are separate per-mode packs, fetched lazily.
3. Headless MCP over stdio must work with no GUI, no display, and no
   webview — CI and agents are the primary users.
4. The core must supervise hostile-to-manage child processes: a JVM
   worker, QEMU/crosvm, `adb` — spawn, stream logs with backpressure,
   time out, and kill the whole process tree with no orphans.
5. Accessibility is a requirement, not polish: keyboard, visible
   focus, screen reader, 200% scaling, AA contrast (per design system).
6. Maintainability by a small human team plus AI agents: boring,
   typed, testable code; 400-line file cap; fix existing, no rewrites
   beside working code.

## 2. Decision

**Tauri 2 for the GUI shell + a shared Rust core, shipped as two thin
binaries over one Cargo workspace. TypeScript + semantic HTML/CSS for
the UI. JVM, QEMU/crosvm and ADB run only as supervised sidecar
processes, never in-process.**

```text
crates/
  core/        session state, capability probe, tree/diff, errors
  drivers/     render | emulator | device (process supervision)
  mcp/         MCP stdio server (stdout = protocol only, logs -> stderr)
  cli/         amulator-mcp / CLI binary — headless, no webview linked
  shell/       Tauri 2 GUI binary — a client of core, owns no logic
ui/            TypeScript + HTML/CSS, Fluent tokens (DESIGN-SYSTEM.md)
sidecars/      JVM Robolectric worker (own process, JSON-RPC/stdio),
               QEMU/crosvm, adb — per-mode packs, not in core download
```

Rules that make this decision safe:

- **GUI is replaceable.** All session/driver/MCP logic lives in Rust
  crates with no Tauri dependency. If the shell fails a gate, we swap
  the shell (Avalonia or a native Windows shell) without touching the
  core, drivers, or MCP contract.
- **MCP never loads the webview.** The headless binary is separate;
  stdout carries protocol frames only. GUI and MCP share state only
  through core APIs, never through the DOM.
- **No SPA framework initially.** The UI is lists, forms, status and
  expanders. Framework-free TypeScript components + semantic HTML keep
  the bundle small, accessibility native to the platform webview, and
  agent edits reviewable. Revisit only if state complexity proves it.
- **Python stubs are reference, not runtime.** The stdlib stubs in
  `src/` define behaviour via their tests; port them behind the same
  contract tests into Rust. Do not ship a Python interpreter in core.
- **Native window behaviour first.** Use native decorations/caption
  behaviour per OS; custom Fluent title bar / Mica / vibrancy only
  where the spike proves drag, snap, keyboard and screen-reader
  behaviour intact. Never fake another OS's window controls in content.
- **Process supervision is core code, not shell code:** Windows Job
  Objects, Unix process groups, kill-tree on timeout/cancel/exit,
  bounded log buffers, paths with spaces/Unicode, no shell-string
  command construction (argv arrays only — APK paths are untrusted).

Why Tauri 2 wins here: it reuses the approved HTML/CSS hi-fi almost
directly (Fluent tokens already exist as CSS), uses the system webview
(WebView2 / WKWebView / WebKitGTK) so no browser engine ships in the
download, and its Rust backend is exactly the language the core wants
for process control and a single static binary. It is the only
candidate that satisfies size + one codebase + approved-design reuse
+ strong process control simultaneously. Its weaknesses (webview
variance, not true native controls) are real and are gated in §7.

## 3. Evaluation matrix

Scores: ● strong, ◐ workable, ○ weak, ✕ disqualifying. Size = typical
core download order of magnitude, to be measured in the spike, not
taken on faith.

| Candidate | Size | Native feel | A11y | Packaging/signing | JVM/QEMU/ADB + MCP stdio | Agent maintainability |
| --- | --- | --- | --- | --- | --- | --- |
| **Tauri 2 + Rust** | ● ~5–15 MB | ◐ Fluent clone, native window | ◐ semantic HTML in system webview | ◐ bundler + per-OS signing | ● Rust supervision, stdio purity | ● TS + typed Rust, reuses `ui/` |
| Electron | ✕ 80–150+ MB | ◐ same clone, heavier | ● Chromium a11y | ◐ mature, large artifacts | ◐ Node supervision workable | ● JS everywhere |
| Flutter desktop | ◐ ~20–40 MB | ○ own renderer, not Fluent/native | ○ semantics layer, desktop gaps | ◐ per-OS runners | ◐ Dart process APIs, plugins | ○ Dart niche, custom controls |
| Avalonia (.NET) | ◐ ~30–80 MB self-contained | ◐ Fluent theme, custom-drawn | ◐ native peers, Linux newest | ◐ trimming/AOT pitfalls | ● C# supervision, stdio fine | ● C#/XAML agent-friendly |
| .NET MAUI | ◐ | ● native controls Win/mac | ● native | ○ Mac Catalyst desktop | ◐ | ◐ |
| Compose Multiplatform | ○ JVM + Skia ~80–150 MB | ○ Material/custom drawn | ✕ desktop: Linux unsupported, Windows via Java Access Bridge (off by default) | ○ jpackage per OS | ◐ Kotlin, but UI JVM ≠ worker JVM | ◐ Kotlin, Gradle weight |
| Qt (Widgets/QML) | ◐ ~30–70 MB | ● Widgets native-ish / QML custom | ● mature | ○ LGPL/commercial, deploy tooling | ● C++ supervision | ○ C++ memory-safety + agent error cost |
| Native shells + shared core | ● per-OS small | ● best possible | ● best possible | ○ 3 signing/packaging pipelines | ● if Rust core | ✕ 3 UI codebases, triple QA |

## 4. Rejected alternatives

- **Electron** — best web consistency and Chromium accessibility, but
  bundling Chromium + Node breaks the ≤35 MB core budget by multiples
  and contradicts "super-lite" positioning. Reconsider only if the
  owner drops the size budget.
- **Flutter** — one codebase, but it draws every pixel itself: Fluent
  on Windows and a Mac shell both become hand-built imitations, text/
  scaling/screen-reader behaviour rides on its semantics layer, and
  Dart is the weakest agent/hiring pool here. No advantage over
  reusing the existing HTML hi-fi.
- **Avalonia** — strongest runner-up and the designated fallback.
  Real Fluent theme, one C#/XAML codebase across all three OSes,
  native accessibility peers. Rejected for v1 because controls are
  custom-drawn (native-feel ceiling similar to Tauri), self-contained
  .NET size and trimming/AOT edge cases threaten the budget, and it
  discards the approved HTML/CSS work. If Tauri fails the Linux or
  accessibility gate, spike Avalonia before anything else.
- **.NET MAUI** — disqualified: no supported Linux desktop target
  (Windows via WinUI 3, macOS via Mac Catalyst only). The Avalonia
  MAUI backend is preview-grade and would make us Avalonia anyway.
- **Compose Multiplatform** — tempting for Kotlin/Robolectric synergy,
  but that synergy is illusory: the Robolectric worker must be an
  isolated JVM process regardless, so a second bundled JVM + Skia only
  adds size. Desktop accessibility (Linux unsupported, Windows behind
  Java Access Bridge) fails constraint 5 outright.
- **Qt** — technically capable, native Widgets feel, mature a11y.
  Rejected on total cost: C++ (or QML + C++) is the most expensive
  option for agent-written, agent-reviewed code, plus LGPL/commercial
  licensing diligence for an open-source-with-paid-cloud product and
  heavier per-OS deployment. Reconsider only with a Qt-fluent hire.
- **Native shells + shared core** (WinUI 3 / SwiftUI-AppKit / GTK4) —
  best native feel and accessibility, worst economics: three UIs,
  three QA matrices, design drift between Fluent and Mac variants,
  for a secondary observer GUI. Agents carrying complexity does not
  repeal triple maintenance. Kept as the escape hatch the Rust-core
  split deliberately preserves — e.g. a WinUI shell later if Windows
  native feel becomes the differentiator, core unchanged.
  - Shared-core language if that day comes: **Rust** (same as now);
    **Go** is simpler for process/MCP work but has weak GUI bindings
    and GC pauses in log streaming; **Python** is fine for stubs but
    shipping an interpreter + PyInstaller-style packaging breaks size,
    startup and signing cleanliness for core.

## 5. Packaging and signing consequences

- Windows: NSIS/MSI via Tauri bundler, Authenticode signing,
  WebView2 evergreen bootstrapper (do not bundle a fixed WebView2
  runtime — it destroys the size budget; offline machines get the
  documented bootstrapper path).
- macOS: `.app`/DMG, Developer ID signing + notarization, hardened
  runtime; universal or per-arch builds decided by spike size data.
- Linux: `.deb`/`.rpm` with system WebKitGTK dependency as primary
  (small, honest); AppImage only if it can meet budget without
  bundling all of WebKitGTK — otherwise it is a documented non-goal
  for v1, not a silent omission.
- Updates: Tauri updater with its own signing key, separate from OS
  code-signing; tampered-update rejection is a spike gate. No signing
  keys, certs or tokens in the repo (existing `AGENTS.md` rule).
- Heavy packs (render-pack, emu-pack) stay separate downloads with
  SHA-256 verification, per `docs/ARCHITECTURE.md` §7–8.

## 6. Risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| WebKitGTK variance/lag on Linux distros | Broken layout/a11y on the weakest leg | Conservative CSS/JS baseline, Linux in CI from day 1, gate G2/G5; Avalonia fallback |
| GUI RAM exceeds 120 MB budget (WebView2 is Chromium) | Budget breach, "lite" claim false | Measure in G1; if exceeded, owner revises budget explicitly or GUI becomes opt-in — never silently relabel |
| Fluent clone feels fake vs real WinUI | Owner/user rejection on primary OS | Native window behaviour, Fluent tokens, side-by-side hi-fi review in G2; WinUI shell escape hatch |
| Screen-reader gaps in webview (NVDA/VoiceOver/Orca) | Constraint 5 failure | Semantic HTML first, ARIA only where needed, real SR smoke tests in G2 |
| Rust compile times / borrow-checker churn for agents | Slow iteration | Small crates, pinned toolchain/deps, no clever macros, `cargo test`+clippy as the agent loop |
| Orphaned QEMU/JVM/adb processes | Wedged devices, RAM leaks | Job Objects/process groups, kill-tree tests in G4, supervisor owns every child |
| MCP stdout pollution by logs/GUI | Protocol corruption for agents | Separate headless binary, logs to stderr, contract test in G3 |
| Signing/notarization cost and delay | Unsigned scary installers | Start cert procurement early; spike proves pipeline with dev certs first |

## 7. Spike validation gates (all must pass, or owner waives by name)

Timebox: one spike branch, throwaway UI wiring, real measurements
recorded in the spike report. No gate is "passed" by assertion.

- **G1 Size/startup/RAM:** release builds on Win/mac/Linux; record
  download, unpacked, cold-start, idle RAM vs §8 budget. Fail =
  over budget with no credible trim path.
- **G2 Design + accessibility:** Home/Session/Results screens from
  `ui/hifi.html` in the real shell on all three OSes; screenshot diff
  vs hi-fi, 200% scaling reflow, full keyboard path, visible focus,
  NVDA + VoiceOver + Orca smoke pass, AA contrast check.
- **G3 MCP headless:** `amulator-mcp` with no display/webview:
  `initialize`, `tools/list` (11 tools), one structured error;
  stdout contains protocol frames only.
- **G4 Process control:** spawn/kill-tree a fake long-running child
  plus real `adb` (if present) and a JVM echo worker; timeout,
  cancel and parent-exit leave zero orphans on each OS; log flood
  does not deadlock or OOM the core.
- **G5 Packaging:** clean-VM install/uninstall per OS, including
  Windows without WebView2 preinstalled and a stock Linux distro
  WebKitGTK; macOS Gatekeeper/notarization dry run; updater rejects
  a tampered package.
- **Fallback triggers:** G2/G5 fail on Linux or a11y → Avalonia spike
  on the same Rust-core boundary (via FFI/stdio client). G2 fail on
  Windows feel only → cost a WinUI 3 shell. G1 RAM fail → owner
  budget decision before proceeding.

## 8. Consequences

- Repo grows a Cargo workspace + TypeScript UI build; `ui/*.html`
  prototypes become the design reference, not shipped code as-is.
- `CONTEXT.md` and `AGENTS.md` updated with this decision and the
  Fluent-primary UI rule (superseding Material You default).
- `docs/ARCHITECTURE.md` §1/§4.6/§7 still describe Material You and
  generic packaging; aligning it is a follow-up doc task, not done
  silently here.
- Nothing in this ADR claims any mode works: `render`, `emulator`,
  `device` remain unimplemented until their own drivers land with
  tests. Planned ≠ implemented.
