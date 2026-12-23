# Packaging plan — Windows / macOS / Linux (draft)

Status: **CI written, not yet run.** The Tauri shell exists
(`crates/shell/`, GUI wired to core `app_state`) but has not compiled
on the dev VM (no WebKitGTK dev libs) and no workflow run has
happened (no push yet), so CI has not produced any installer artifact
(local `dist/` holds only unsigned Linux fixture/preview archives).
Canonical workflow: `.github/workflows/build.yml`;
`packaging.yml` is a manual-dispatch caller. Planned ≠ implemented.

Inputs: ADR-001 §5 (packaging/signing), `docs/ARCHITECTURE.md` size
budget (core download ≤35 MB, unpacked ≤90 MB, core RAM ≤120 MB —
to be measured at gate G1, not assumed), `app/tauri.conf.example.json`.

## Artifact matrix (target, per release)

| OS | Runner (draft) | Artifacts | Runtime dependency |
| --- | --- | --- | --- |
| Windows x64 | `windows-latest` | NSIS `.exe` (per-user) + MSI | WebView2 evergreen via download bootstrapper — never bundle a fixed runtime (size budget); offline machines use the documented bootstrapper path |
| macOS arm64 (+ x64/universal TBD by G1 size data) | `macos-latest` | `.app` + `.dmg` | System WKWebView; minimum macOS 11 in draft config |
| Linux x64 | `ubuntu-24.04` | `.deb` + `.rpm` primary; AppImage only if it meets budget without bundling all of WebKitGTK, else documented non-goal for v1 | System WebKitGTK 4.1 + GTK 3 declared as package dependencies |

Heavy per-mode packs (JRE/Robolectric render-pack, QEMU + system
image emu-pack) stay separate lazy downloads with SHA-256
verification — never inside the core installer.

The headless MCP binary ships alongside / separately and must work
with no GUI, display, or webview linked (gate G3). It is not bundled
into the GUI process.

## Unsigned dev builds — caveats (read before sharing any build)

Until signing is procured and wired, CI artifacts are **unsigned
developer builds**. They are for the team only:

- **Windows:** SmartScreen will warn ("Windows protected your PC");
  some antivirus will flag unsigned NSIS installers. Users must not
  be trained to click through warnings for a public release.
- **macOS:** Gatekeeper will refuse/quarantine an unsigned,
  un-notarized `.app` ("damaged" / "unidentified developer").
  Right-click → Open or `xattr` workarounds are dev-only, never
  user instructions in release notes.
- **Linux:** `.deb`/`.rpm` install fine unsigned, but there is no
  repo signature or update channel; users verify SHA-256 manually.
- **Updater:** Tauri updater needs its own signing key, separate
  from OS code-signing. No updater ships until tampered-package
  rejection passes (gate G5). An unsigned updater is worse than none.
- Never commit signing keys, certificates, passwords, or tokens.
  CI reads them from repository/organization secrets only; the
  workflow references secret *names*, never values.

## Signing path (procure early — lead time is the risk)

1. **Windows:** Authenticode certificate (OV or EV; EV/ Azure Trusted
   Signing reduces SmartScreen friction fastest). Sign NSIS + MSI
   and the inner `.exe`; timestamp signatures.
2. **macOS:** Apple Developer ID Application certificate, hardened
   runtime (already in draft config), notarization + stapling for
   both `.app` and `.dmg`.
3. **Linux:** GPG-sign packages/repos if a repo is published;
   publish SHA-256 checksums + signatures with every release.
4. **Updater keypair:** generated offline, private key in CI secrets
   only, public key in `tauri.conf.json`; rotation plan written
   before first public release.

## CI workflow behaviour

`.github/workflows/build.yml` (canonical; `packaging.yml` calls it):

- Triggers: manual (`workflow_dispatch`), version tags (`v*`), and
  `workflow_call` from `packaging.yml`. No PR builds.
- Matrix: `windows-latest` (`windows-x64`: `nsis,msi`) / `macos-latest`
  (`macos-arm64`: `app,dmg`) / `ubuntu-24.04` (`linux-x64`: `deb,rpm`);
  `fail-fast: false`.
- Always: frontend checks (JS syntax, Node core-state tests, Python
  suite incl. SAMPLE/MCP-collapsed invariants), cargo workspace
  tests, headless `amulator-mcp` build, Tauri bundle, SHA-256
  checksums, `UNSIGNED-DEV-BUILD.txt` label in every artifact.
- Size/RAM gate (`scripts/size_ram_gate.py`, G1): each installer and
  the headless binary ≤35 MiB, frontend unpacked ≤90 MiB, idle MCP
  RSS ≤120 MiB (measured Linux/macOS; Windows RAM reported NOT
  MEASURED, never a fake pass). Over-budget fails the job.
- Signing is inert until the named secrets exist
  (`WINDOWS_CERTIFICATE`, `APPLE_CERTIFICATE`; absent secrets emit
  a `::warning::`); every run writes `UNSIGNED-DEV-BUILD.txt` and
  uploads `amulator-<label>-unsigned-dev` artifacts only (14-day
  retention, no release published).

Pin action/tool versions before first real release; the draft uses
major-version tags for readability. Cache Rust builds per OS once
build times justify it.

## Release checklist (gate G5, clean machines)

- [ ] Clean-VM install + uninstall per OS; no orphan processes.
- [ ] Windows VM **without** WebView2 preinstalled (bootstrapper path).
- [ ] Stock Linux distro: WebKitGTK dependency resolves from the
      package manager; app launches, keyboard + Orca smoke.
- [ ] macOS Gatekeeper: signed + notarized build opens with no
      workaround; VoiceOver smoke.
- [ ] NVDA smoke on Windows; 200% scaling reflow on all three.
- [ ] Artifact sizes vs ≤35 MB core budget recorded (gate G1);
      over-budget is an owner decision, never a silent relabel.
- [ ] SHA-256 checksums published; updater rejects a tampered package.
- [ ] SAMPLE labelling removed only where real data actually flows;
      capability limits (Preview ≠ real Android, virtualization,
      no device snapshots) still visible.
- [ ] `identifier` is the real reverse-DNS id, not the example.

## Open decisions

- macOS universal vs per-arch (decide from G1 size data).
- AppImage in or out for v1 (budget test above).
- Windows certificate type / Trusted Signing; Apple Developer
  account ownership. Both are spending decisions for the owner —
  no purchase is authorised by this plan.
