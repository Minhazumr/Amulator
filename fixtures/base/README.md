# BASE fixture — dashboard tree from Roborazzi screenshot

Honest scope: **transcribed fixture, not a captured tree, not live
Android.** It gives selector/act/diff and the JVM worker a realistic
screen shape until the Robolectric lane (M1–M3 in
`docs/RENDER-SPIKE-PLAN.md`) can produce the real semantics tree.

## Provenance (2026-12-15)

Source: BASE v017 Roborazzi screenshots in
`~/workspace/base-agent/screens/v017-roborazzi/` (outside this repo).
All 1081×2401 PNGs:

| Screen | Bytes | sha256 (first 16) | Fixture |
| --- | --- | --- | --- |
| dashboard_overview_light | 184,734 | `816d06727157269f` | **transcribed** → `dashboard.tree.json` + PNG copied here |
| heatmap_monthly_light | 128,592 | `d0bff1ad2f37050b` | catalogued only |
| onboarding_step1_accounts_light | 180,910 | `401285031a17af7a` | catalogued only |
| settings_hub_dark | 195,861 | `9702cda472a49d01` | catalogued only |

BASE pins (from its `gradle/libs.versions.toml`): Robolectric 4.16.1,
Roborazzi 1.59.0.

## Transcription rules

- 45 nodes; visible text/amounts copied from the screenshot (seed/sample
  values, e.g. Cash ৳8,450, remaining ৳16,550 of ৳35,000).
- Bounds are approximate screenshot **pixels** (1081×2401), not dp.
- `test_tag`s: patterns verified in BASE source — `nav_tab_<name>`,
  `settings_button`, `account_balance_strip`, `account_card_<name>`,
  `financial_overview_card`, `upcoming_financial_events_section`,
  `overview_manage_obligations_btn`, `chat_manual_log_chip`. The rest
  (`dashboard_scroll`, `drawer_button`, `budget_progress`,
  `collect_button_rahim`, `chat_input`, …) are **fixture-assigned**;
  do not cite them as BASE's real tags.
- Partially off-screen nodes (Loans tab, third account card) are clipped
  to the viewport; the third card is omitted, not invented.

## Use

```python
from render_bridge import fixture_session
s = fixture_session()                      # contract stub, sample data
s.act("tap", {"test_tag": "nav_tab_history"})   # tab selection + diff
s.act("type", {"role": "input",
               "within": {"test_tag": "chat_bottom_sheet"}}, text="…")
```

JVM worker lane: `load_fixture` → `render_screen` (verbatim doc) →
`act` (selector resolution only, `executed:false`). See
`worker/jvm-proof/README.md`. Tests: `tests/test_base_fixture.py`.
