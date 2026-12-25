# AM-16 / AM-17 — GitHub Actions verification

Owner route 2026-12-25: use GitHub Actions flow instead of low-RAM VM.

- Fix already on main (68d7ccd): schema sync + matching src/tests;
  Python suite 95 tests OK locally on clean clone.
- CI workflow `.github/workflows/ci.yml`: push to main + PR +
  manual dispatch; node checks, Python unittest, `cargo test
  --workspace`, `cargo build --release -p amulator-cli` on
  ubuntu-24.04 runner.
- Build workflow `.github/workflows/build.yml`: manual dispatch /
  `v*` tags; windows-x64, macos-arm64, linux-x64 unsigned bundles
  uploaded as artifacts. Packaging workflow calls it manually.
- Dev synced with main fix + ci.yml 2026-12-25. Note: modifying
  workflow files via the GitHub App returns 403, so CI branch
  triggers stay [main] until owner edits via web UI.
- Status: Fixed pending Gemini remote re-test; CI green alone is
  not Done.
