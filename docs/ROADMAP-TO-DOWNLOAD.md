# Amulator roadmap to downloadable real-user build

Owner: design approved (Windows Fluent), Mizu leads rest until Minhaz can
download and test like a real user. Honest status 2026-12-15.

## Done and verified
- JDK 17.0.21.1 + Android SDK (adb 37.0.3, platform/build-tools 34) in
  `~/workspace/toolchains/`; JVM worker framing proof passes,
  `robolectric_available:false`.
- Rust core/MCP/CLI built: `amulator-mcp` 643,728 B, idle RSS 10.5 MiB,
  cargo tests pass; Python suite 63/63.
- Windows Fluent frontend `app/` (SAMPLE, MCP collapsed), Tauri shell
  scaffold `crates/shell` pointing at `app/`.
- Linux preview zip in `dist/` (headless MCP + GUI preview, unsigned).

## Blockers to real GUI installers
1. Linux Tauri compile needs WebKitGTK/GTK dev libs (apt install attempt
   in progress on VM; CI ubuntu runner installs them).
2. Windows/macOS installers cannot build on Linux VM: need GitHub Actions
   per-OS runners (`.github/workflows/build.yml`, untested) or Win/Mac
   machines. Push to dev + run workflow is next gate.
3. Signing: unsigned dev builds warn SmartScreen/Gatekeeper; certs are
   owner spending decisions.
4. Real Android: Robolectric worker blocked on JVM proxy egress + RAM on
   this VM; emulator needs KVM (absent). Render/emulator/device drivers
   not implemented; MCP tools return structured stub errors.

## Sequence
1. Push dev, run build.yml, fix CI failures, download Win/mac/Linux
   unsigned artifacts, measure G1 size/RAM/startup, G2 a11y smoke.
2. Minhaz tests Windows build like real user; design/copy fixes.
3. Render worker M1-M3 on CI/machine with egress+RAM; fixture app.
4. Device driver via adb; emulator driver where virtualization exists.
5. Signing/notarization, updater tamper gate, release.
