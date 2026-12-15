# Amulator concept
Goal: Android testing built for agents first.
Reuse Android system image + QEMU/crosvm where virtualization exists; Robolectric render fallback; ADB real device.
Agent API/MCP: install APK, launch, UI tree, tap/type/swipe by semantics, screenshot, logs, network mock, time/location, snapshot/reset, assertions, structured errors.
Token-friendly: semantic tree first, screenshot on demand, diffs.
Modes: render-only, emulator, device. Honest capability report.
- Minimal human UI: Material You / Windows Fluent inspired, agent-primary, Dynamic UI components.
- Owner 21:01: build during idle/gated time; open source + donations, paid cloud later.
Team: My Team Lead Engineer architecture, QA Engineer + Agent Testers x3 product/testing, UI Engineer minimal UI, DevOps packaging, Security review. Office idle quota for research/prototype chunks. Mizu verification.
GitHub: repo Amulator, branches main (stable) + dev (work). Antigravity connected to GitHub for pushes/PRs.
Tagline: Agentic-first, super-lite emulator for agents and humans.
