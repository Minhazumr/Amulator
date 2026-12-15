# Amulator

> **Status: honest prototype.** Fixture-backed MCP/render bridge and
> Rust core exist and are tested; no real Android driver or installable
> package yet. Nothing here should be presented as a shipped product.

Android testing built for agents first — that is the goal, not a claim
about current capability.

## The idea

Most Android testing tools were built for humans watching a screen.
An AI agent driving them pays for that: video frames, screenshots on
every step, brittle pixel coordinates.

Amulator is designed the other way around:

- **Semantic UI tree first.** The agent reads a compact tree of roles,
  labels, and state — and diffs between steps — instead of images.
- **Screenshot on demand.** Pixels only when the agent asks, or an
  assertion fails.
- **Act by meaning.** Tap / type / swipe target semantic selectors
  (`id`, `text`, `content_desc`, `role`), not raw coordinates.
- **Honest capability report.** Every session starts by probing what
  the host can actually do, and unsupported actions fail with
  structured errors instead of silently degrading.

## Planned modes (design, not implemented)

| Mode | Planned backing | Honest limit |
| --- | --- | --- |
| `render` | Robolectric on the host JVM | Not real Android: no native `.so`, no real WebView/Binder |
| `emulator` | Reused AOSP image under QEMU/crosvm | Needs hardware virtualization (KVM/WHPX/HVF) |
| `device` | Real phone over ADB | No VM snapshots; reset = app-data clear only |

Full detail, including limits we will not hide, is in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and
[`CONCEPT.md`](CONCEPT.md).

## What is actually in this repo today

- [`CONCEPT.md`](CONCEPT.md) — one-page concept and team notes.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — v0.1 architecture
  specification: modes, agent API/MCP surface, capability probing,
  security model, packaging and size budgets, honest limits.
- [`ui/`](ui/) — static, tokenized HTML mockups (real text, no AI
  renders): `01-windows-fluent.html`, `02-material-you.html`,
  `03-dark-developer.html`, plus [`ui/CRITIQUE.md`](ui/CRITIQUE.md).
  [`ui/index.html`](ui/index.html) combines the recommended direction:
  a Material You shell with a toggleable dark developer panel.
  All data in the mockups is sample data; no button talks to a device.
- [`src/`](src/), [`crates/`](crates/), [`app/`](app/), [`fixtures/`](fixtures/) —
  Python MCP/render bridge (7/11 tools fixture-wired), Rust workspace,
  Fluent GUI, BASE fixture, and tests. Logs/network/env/assert remain
  structured-unimplemented; render is fixture-backed, not real Android.

## Agent surface

`capabilities`, `start_session`, `install_apk`, `launch`,
`get_ui_tree` (full/diff), `act`, `screenshot`, `logs`,
`network_mock`, `set_env` (time/location/locale), `snapshot`,
`reset`, `assert` — over MCP (stdio). Install/launch/tree/act/
screenshot/snapshot/reset are fixture-wired; the rest return structured
unimplemented errors. See the architecture doc for the contract.

## Direction

- Open source core, donations welcome; a paid cloud runner is a
  possible later tier reusing the same protocol. Neither exists yet.
- Small by design: thin core, heavy runtimes (system images,
  hypervisors) fetched only when a mode needs them.
- Humans are secondary operators: a minimal Material You shell, with
  the developer panel one toggle away.

## License

License: Apache-2.0. See [`LICENSE`](LICENSE).

## Contributing

Not open for external contributions yet — this scaffold is being
shaped internally first. When that changes, this section will say so.
