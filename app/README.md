# Amulator frontend (`app/`)

Production-shaped static frontend converted from the owner-approved
Windows Fluent hi-fi (`ui/hifi.html`, `DESIGN-SYSTEM.md` v3). Semantic
HTML + tokenized CSS + framework-free ES modules. **No build step** —
the folder is served as-is, which is exactly what a Tauri 2 shell
wants as `frontendDist`.

Honest status: inside the Tauri shell (`crates/shell/`) the GUI is
wired to the Rust core via the `app_state` command — Home, Devices,
Results and collapsed developer details render real capability/MCP
state (results empty, session null: **no driver or test runner
yet**). In a plain browser there is no core, so every screen shows
labelled SAMPLE data. Running/Settings stay sample either way.
Actions that need a driver say so instead of faking success.
Preview is not real Android, Full Android needs hardware
virtualization, and a real phone has no VM snapshots — those limits
stay on the main surface. The shell has not compiled on the dev VM
(no WebKitGTK dev libs); CI builds it unsigned (see
`docs/PACKAGING.md`).

## Files

| File | What |
| --- | --- |
| `index.html` | Shell + Home / Running (session) / Results / Devices / Settings |
| `styles.css` | Fluent tokens; macOS token variant via `[data-platform="mac"]`; narrow/200% reflow |
| `main.js` | Hash routing, rendering, core wiring, honest notices. Owns no driver logic |
| `core-state.js` | Pure `app_state` → row/dev-text mapping + Tauri invoke seam (Node-tested) |
| `sample-data.js` | All sample data in one place — the seam replaced by core results later |
| `tauri.conf.example.json` | Draft Tauri 2 config (see below); not a live config |

## Rules baked in

- Plain GUI copy; SAMPLE badge on the app bar and every view.
- Developer details (MCP, semantic tree, logs, tokens) live only in
  the collapsed status-bar expander. Nothing auto-expands it —
  including a failed test.
- Results: multiple tests, failed group expanded, passed and not-run
  collapsed; search filters the sample test list.
- Native window behaviour first: no fake caption buttons or traffic
  lights in content; the OS/Tauri frame owns the window.
- Accessibility: semantic landmarks, visible focus, full keyboard
  path, `aria-current` nav, progressbar role, live-region notices,
  ≥40px targets, reduced-motion support. Screen-reader smoke
  (NVDA/VoiceOver/Orca) is **not yet verified** — that is gate G2.

## Run it (static preview)

```sh
python3 -m http.server 1420 --directory app
# open http://localhost:1420
```

Opening `index.html` via `file://` will not load ES modules in most
webviews; use a local server or the Tauri shell.

## Wiring into Tauri (done, CI-untested)

`crates/shell/tauri.conf.json` points `frontendDist` at `../../app`;
the shell exposes `capability_report` + `app_state` commands and
owns no logic; the headless MCP binary stays separate. Still open:
replace identifier `dev.amulator.app` with the real reverse-DNS id
before any distributed build, and keep the CSP (no remote assets;
widen `connect-src` only for a named, reviewed need). SAMPLE
labelling drops only where real core data flows.

Packaging for Windows/macOS/Linux: `docs/PACKAGING.md` and the draft
workflow `.github/workflows/packaging.yml`.
