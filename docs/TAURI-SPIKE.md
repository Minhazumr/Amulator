# Tauri/Rust spike report (ADR-001 gates, 2026-12-14)

Verdict: **Rust core + headless MCP feasible and built/tested on this
VM. Tauri shell scaffolded but NOT compiled here** — system webview dev
libraries are absent and were not installed (user-space-only spike).
Downloadable Win/mac/Linux builds must come from per-OS runners
(`.github/workflows/build.yml`, written, untested, unsigned artifacts)
or a machine with the prerequisites below. No gate is passed by
assertion; G3 is the only gate with evidence, and only on Linux.

## VM feasibility (measured)

- Ubuntu 24.04.5 x86_64, 7.8 GiB RAM (362 MiB available at start),
  144 GiB disk free. Node 24, Python 3.12, gcc present.
- No Rust initially. Installed user-space via rustup minimal profile:
  rustc/cargo 1.100.1, ~621 MB in `~/.rustup` + `~/.cargo`. Feasible.
- No Java, no adb, no qemu/crosvm, no `/dev/kvm` → probe honestly
  reports `selected_mode: "none"` on this VM.
- Tauri Linux prerequisites absent: `pkg-config` finds none of
  `webkit2gtk-4.1`, `gtk+-3.0`/`gdk-3.0`, `libsoup-3.0`, `librsvg-2.0`
  (GTK3 runtime `.so` exists, no `-dev` headers/`.pc` files);
  `apt-cache` has no candidate (package lists not populated).
  Proof: `cargo check` in `crates/shell` resolves tauri 2.13.1 /
  webkit2gtk-sys 3.1.0, then fails in `gdk-sys`:
  ``The system library `gdk-3.0` required by crate `gdk-sys` was not found``.
- Windows/macOS binaries cannot be produced on this Linux VM
  (macOS: impossible; Windows Tauri: needs MSVC/WebView2 toolchain).
  Cross-compiling the headless binary is possible in principle but
  was not attempted/tested — do not claim it.

## What was built

Cargo workspace (root `Cargo.toml`), shell excluded so headless work
never needs WebKitGTK:

| Crate | What | State |
| --- | --- | --- |
| `crates/core` | Capability probe, 11-tool registry (embeds `spec/tools.schema.json`), structured errors, RFC3339 time. Ports Python contract; no GUI dep. | tested |
| `crates/mcp` | MCP stdio: `initialize`, `ping`, `tools/list`, structured stub errors. Mirrors `src/mcp_server/`. | tested |
| `crates/cli` | `amulator-mcp` headless binary (`--probe`, `--version`); stdout = protocol only, logs → stderr. Links only libc/libgcc. | built+run |
| `crates/shell` | Tauri 2 shell, native decorations (no fake caption buttons), Fluent-token UI (`ui/`, SAMPLE + "Preview is not real Android" + collapsed developer details), one command: `capability_report` → core. Plain JS (ADR-001 TypeScript is follow-up). | scaffold only, NOT compiled |

Python stubs untouched and still the reference; Rust mirrors their
contract (same protocol `2025-03-26`, tool order, error codes/hints).
One deliberate difference: `serverInfo.name` is `amulator`
(version `0.1.0-spike`) vs Python `amulator-stub`.

## Measurements (Linux x86_64, release, stripped, thin LTO)

- `amulator-mcp` binary: **643,728 bytes** (293,846 gzipped) —
  far under the ≤35 MB core budget, but this is headless-only;
  GUI size/RAM (G1) is unmeasured until the shell builds per OS.
- Idle RSS after `initialize`: **10.5 MiB**; child max RSS 11.7 MiB.
- Cold start `--version`: ~2.3 ms average (20 runs).
- `cargo test --workspace`: 6 passed. Python suite: 63 passed.
- Smoke: initialize → tools/list (exact 11, spec order) → `tree`
  call → `CAPABILITY_UNSUPPORTED`/`stub_unimplemented`; unknown tool
  → `INVALID_ARGUMENT`; bad JSON → `-32700`; notification → no reply;
  stderr carried only the banner. G3 evidence (Linux only).

## Exact blockers / how to get downloadable builds

1. **Linux shell**: install system dev libs (needs sudo/apt lists):
   `sudo apt-get update && sudo apt-get install -y libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev`
   then `cargo install tauri-cli --version "^2"` and
   `cd crates/shell && cargo tauri build` → `.deb`/`.rpm`/AppImage.
   Runtime users need WebKitGTK 4.1 present (`.deb` declares it).
2. **Windows shell**: Windows machine/CI with MSVC Build Tools +
   WebView2 (bootstrapper mode already set in `tauri.conf.json`;
   do not bundle fixed WebView2 — size budget). NSIS/MSI unsigned
   until Authenticode cert (G5).
3. **macOS shell**: Mac/CI with Xcode CLT; `.app`/DMG unsigned until
   Developer ID + notarization (G5). Universal vs per-arch undecided.
4. **CI route (no local machines)**: `.github/workflows/build.yml`
   matrix (windows/macos/ubuntu-24.04) runs core tests, builds
   `amulator-mcp`, builds+bundles the shell via tauri-action, uploads
   unsigned artifacts. **Untested** — first run is the test; expect
   fixes (e.g. icon formats: only `icon.png` provided, Tauri may want
   `.ico`/`.icns` generated via `cargo tauri icon`). Nothing is
   published/released by the workflow; artifacts only. Not pushed.

## Gate status (ADR-001 §7)

- G1 size/startup/RAM: headless numbers above; GUI **not measured**.
- G2 design/a11y: Fluent UI scaffold only; **not rendered anywhere**,
  no screen-reader/scaling evidence.
- G3 MCP headless: **evidence on Linux** (above); Win/mac pending CI.
- G4 process kill-tree: not started (no drivers/supervisor yet).
- G5 packaging/signing: workflow written, **untested, unsigned**.

Production build-out remains gated. Next cheapest step: push to a
repo with Actions (owner decision) and run `build.yml` once; fix what
it surfaces; then measure G1/G2 on real Win/mac/Linux.
