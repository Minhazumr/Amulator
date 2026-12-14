# Amulator UI audit — `ui/index.html` + directions 01/02/03

Date: 2026-12-14. Scope: static audit only, no UI edits made.
Files: `ui/index.html` (181 lines), `ui/01-windows-fluent.html`,
`ui/02-material-you.html`, `ui/03-dark-developer.html`, judged against
`AGENTS.md` (honesty rules, UI rules, accessibility) and `ui/CRITIQUE.md`.
Method: source read + computed WCAG contrast ratios from the CSS tokens.
Not verified: rendered layout in a browser, screen-reader behaviour,
200% zoom, forced-colors mode. Line refs are to `index.html` unless a
direction file is named (01/02/03 are minified to ~11–15 lines, so
findings cite selectors/copy instead).

Severity: **P0** = breaks honesty rule or unusable · **P1** = major
accessibility / hierarchy / responsive defect · **P2** = should fix ·
**P3** = polish.

## Verdict in one paragraph

`index.html` is an honest, reasonably accessible prototype shell and a
clear improvement over the three directions — it labels sample data,
disables dead controls, fixes the phone contrast bug, and has focus
styles and breakpoints. The three direction files, taken alone, violate
the repo's own honesty rules (live/connected/pass claims with no sample
label), have no responsive behaviour, and carry a contrast failure
inside the phone mock. Across all four files the product is named
"Amulator", never "Amulator", and the agent-primary story
(semantic tree, MCP, tokens, capability) is visually subordinate to a
big phone and a disabled Run button.

---

## P0 — Honesty / naming

### P0-1. Directions 01/02/03 present sample data as live results
No "sample", "prototype", or "mockup" label anywhere in 01, 02, or 03,
while the copy asserts live state:
- 01: "● Connected", "42 nodes · 3 actions queued", "Last run ✓ …
  Accessibility: pass", "Render-only on this host. No KVM detected."
  (a fabricated capability-probe result).
- 02: "● Live", "Checks ✓ Accessibility ✓ Bangla rendering", "Render-only
  mode" as a host fact.
- 03: "● connected · 12ms", `assert … pass`, "3 passed · 1 warning",
  "snapshot #128".
This directly breaks `AGENTS.md`: "Mockup data is sample data. Label it
as such; never present it as live device, session, or test results" and
"Capability limits stay visible." A screenshot of any direction shared
outside the repo reads as a working product. Fix: add the same badge +
disabled controls `index.html` has, or a persistent "static mockup —
sample data" banner, to all three; change "Connected/Live" to
"Not connected (sample)" and probe claims to "probe not implemented".

### P0-2. The UI never says "Amulator"
`README.md`, `CONCEPT.md`, and `CONTEXT.md` name the product **Amulator**
(repo name too). All four UI files use only "Amulator" /
`Amulator` (`index.html:6` title, `:85` H1, `:134` dev-panel
heading; same in 01 titlebar, 02 H1, 03 H1) and the CLI sample is
`$ ae test` (`index.html` dev panel). A user landing on the shell sees a
generic descriptive name with no brand, and screenshots won't match the
README/repo. Fix: H1/title = "Amulator", keep "agentic emulator" once
as the descriptor/tagline (e.g. "Amulator — Android testing for agents"),
dev-panel heading and CLI prompt to match (`amulator`, `$ amulator test`
or whatever binary name is decided). Note the same drift exists outside
`ui/` (`docs/ARCHITECTURE.md`, `spec/MCP-API.md` still say "Agentic
Emulator") — out of scope here, flagged for the owner.

## P1 — Accessibility

### P1-1. Phone "muted" text fails contrast in all three directions
`.phone .mut` ("Liquid balances") inherits the shell muted colour onto
the dark phone gradient:
- 01: `#5b6b7c` on `#0f766e` ≈ **1.0:1** (effectively invisible)
- 02: `#556155` on `#1b4332` ≈ **1.7:1**
- 03: `#8b949e` on `#134e4a` ≈ **3.1:1**
All fail WCAG AA (4.5:1 normal text). `index.html` already fixes this
(`.phone .mut{color:rgba(255,255,255,.75)}`, ≈6.9:1) — port that rule
back, or retire the directions as superseded. Everything else measured
passes AA: shell text/muted (5.5–15.3:1), white on primary `#386a20`
(6.5:1), container pairs (13.2–13.3:1), dev-panel text/muted/accent/
success/warning on `#0d1117` (6.2–16.0:1), Fluent muted/accent/success
(4.9–5.7:1). Contrast is not the weak point of this UI — the one
inherited-colour bug is.

### P1-2. Interactive-looking elements that aren't interactive
- Device pills (`index.html` `.devices .dev`, same in 02) are `<span>`s
  styled as selectable chips; selected state is colour + bold only, no
  button/radio semantics, no `aria-current`/`aria-pressed`. Keyboard and
  screen-reader users get no device switcher at all.
- 03's icon rail is `<div>`s (▣ ▶ ◉ ☰ ⚙) — not buttons, no labels.
- 01's nav links are `href="#"` (jump-to-top dead links), and the fake
  window controls "— □ ×" are plain text that looks clickable.
- The phone omni bar and balance chips look tappable/input-like in all
  four files but are inert text.
Fix: real `<button>`/radio-group for devices (disabled + labelled
"sample" while prototype), labelled buttons or removal for rail/window
chrome, and mark the whole phone mock `aria-hidden` or as an image with
one summary label (see P1-3).

### P1-3. Heading outline and screen-reader noise
- 01 has no `<h1>`; first heading is the phone balance `<h2>৳85,231</h2>`.
  02/03/index also make the sample balance an `<h2>`, so the document
  outline is "product name → someone's bank balance".
- Card titles in `index.html` aside and dev panel are `<b>`, not
  headings ("Agent session", "Checks", "agent / mcp"), so AT users
  can't navigate by heading to the agent info.
- Decorative glyphs (▶ ➤ ▰ ● ○ ✓ △ ▾) have no `aria-hidden`; they will
  be announced ("black right-pointing triangle…") and status is carried
  by symbol + colour with no text equivalent ("✓ Accessibility" never
  says "pass" in 02/index checks card).
- Bangla text (বাজারে ৫০০ টাকা খরচ) has no `lang="bn"`, so screen
  readers will pronounce it as English.
Fix: balance → `<p class="metric">`, card titles → `<h2>/<h3>`,
`aria-hidden="true"` on glyphs with visually-hidden status words,
`lang="bn"` on Bangla strings.

### P1-4. Touch targets and small text below platform guidance
`index.html` tonal buttons (padding 10px) ≈ 40px tall, dev toolbar
buttons (7px) ≈ 32px, 01 nav links ≈ 38px — under Material's 48px and
WCAG 2.5.8's 24px floor is met but 2.5.5 AAA 44px is not. This
contradicts CRITIQUE's claim that 02 has "large touch targets" (only
the Run FAB qualifies). Status/tree/mono text is 12–13px in all files;
fine for a dev panel, marginal for the friendly shell. Fix: min-height
44–48px on shell controls; keep dense sizing only inside the dev panel.

### P1-5. Toggle semantics and disabled-control explanations
- Developer-panel toggle (`index.html`) uses `aria-pressed`; it is a
  disclosure, so `aria-expanded` (+ `aria-controls`, already present)
  is the correct pattern. Focus is not moved into the panel on open —
  acceptable, but the panel appears far below the toggle; consider
  moving focus to its heading or at least keeping DOM order adjacent
  (it is after the layout grid, so tab order reaches it late).
- Every other control is `disabled` with the reason only in `title=`
  ("Prototype only…"). Disabled buttons aren't focusable and `title`
  doesn't appear on touch, so the reason is undiscoverable for exactly
  the users who need it. The badge + footer do carry the message
  visually; add visible helper text near Run/Snapshot instead of
  tooltip-only. (`opacity:.55` on disabled also drops their text well
  under AA — exempt for disabled controls, but combined with
  tooltip-only reasons it reads as broken, not prototype.)

## P1 — Hierarchy / agent-primary

### P1-6. Default view is phone-primary, not agent-primary
`AGENTS.md`: "Agent-primary information (semantic tree, MCP status,
capability honesty, token counts) must not be hidden from the developer
view." In `index.html` all four live behind a closed-by-default toggle;
the default screen is a large phone mock, a disabled Run button (the
biggest, most saturated element), and a card whose hero number is "42"
with the explanation in muted small text. MCP status and token counts
are invisible until the toggle; capability honesty ("This host") is the
third card, below the fold on shorter screens. CRITIQUE chose this
trade deliberately ("default friendly"), but it undersells the product's
one differentiator to a first-time viewer and makes the shell look like
a phone-mirroring app. 01 hides agent state in a side card; 02 reduces
it to the "42" metric; only 03 leads with tree/MCP/tokens — and 03 is
the one not shipped as default. Fix (cheap, keeps friendly default): an
always-visible agent status strip under the header — mode + capability,
MCP connected/not, nodes, tokens, last diff — so the agent story is
present before any toggle; demote Run until it exists; promote
capability above Checks.

### P1-7. Tagline overclaims against the honesty rules
"Test Android like an agent, on any laptop" (`index.html:86`, 02) sits
next to a badge saying nothing is connected, and "any laptop" softens
the documented limits (emulator needs KVM/WHPX/HVF; render is not real
Android). Device pills named "Pixel Low-End · Render / Galaxy A ·
Emulator / My Phone · ADB" also imply three available targets, and mix
naming schemes (mode names `render`/`emulator` vs transport `ADB` —
the third mode is `device` in CONCEPT/ARCHITECTURE). Fix: tagline that
survives the limits ("Android testing for agents — semantic trees, not
screenshots"), pills labelled sample, and `device (ADB)` for mode
consistency.

## P1 — Responsive

### P1-8. Directions have no breakpoints at all
01 (`220px 1fr 280px`), 02 (`1fr 340px`, header flex without wrap), and
03 (`52px 240px 1fr 320px` = 612px of fixed columns before the 390px
phone) will squeeze/overflow on tablet and phone widths despite having
viewport meta tags. If they remain in-repo as references, they should
either get the index breakpoints or a "desktop mockup only" note.

### P1-9. `index.html` breakpoints exist but have rough edges
- Layout collapses at 820px and dev panel at 900px — good — but between
  901–1120px the dev panel's `240px 1fr 320px` leaves the centre column
  very narrow for tree/log text.
- When the dev panel stacks (≤900px), `.side` keeps `border-right` and
  `.panel` keeps `border-left`, drawing stray vertical rules; switch to
  `border-bottom`/`border-top` in the stacked query.
- Phone `min-height:430px` + `margin:24px auto` app padding wastes
  vertical space on small screens; chips/omni Bangla text can wrap
  awkwardly at ~320px. No `prefers-reduced-motion` (no animation yet —
  fine), no forced-colors support, no dark variant for the shell
  (dev panel is dark-only, shell light-only; a user in dark mode gets a
  bright page with a dark panel).

## P2 — Sample-data honesty in `index.html` (mostly good, residual gaps)

Positives first: prototype badge in the header, "○ Not connected",
disabled controls, "(sample)" on checks and phone overview, footer
stating nothing is running, capability card admitting the probe isn't
implemented. This is the standard the directions should meet. Residual:
- The dev-panel tree still shows `actions 3 queued`, `snapshot #128`,
  `tap(label="Record")`, `assert … pass`, `3 passed` — labelled only by
  the panel `aria-label`, "render mode (sample)" in the sidebar, and
  "sample trace" above part of it. A cropped screenshot of the panel
  loses the label. Put "(sample)" in the panel header itself.
- Realistic BASE finances (৳85,231, bKash ৳14,281, income/spending) with
  only a `<small>(sample)</small>` — reads as a real person's money in a
  screenshot. Use obviously round/fake figures or a visible SAMPLE
  watermark on the phone.
- Fake status bar (9:41, 5G) is conventional mockup language, but in a
  product whose pitch is honesty, consider "sample device" in the
  status bar instead of a fake clock/carrier.

## P2 — Design-system / maintainability

- The phone CSS block is copy-pasted across all four files and has
  already drifted (contrast fix and `.metric` margin exist only in
  `index.html`; radii differ). Per the 400-line/feature-package
  standards, extract shared tokens/phone styles before a fifth copy.
- Fonts are named but never loaded (Roboto, Inter, JetBrains Mono,
  Segoe UI) — rendering depends on the viewer's machine, so the
  "Material You" and "Fluent" directions don't reliably look like
  either. Self-host or accept system-ui explicitly in tokens.
- Brand risk already noted in CRITIQUE and still true: the green
  Material palette + BASE phone content makes Amulator look like a BASE
  companion app; 03's palette is GitHub's dark theme near-verbatim and
  01 is a Fluent clone — none of the three is a distinctive Amulator
  identity yet. Dynamic-colour (the actual Material You idea) is not
  demonstrated anywhere.
- No visible focus style in 01/02/03 (browser default only, easy to
  lose on coloured surfaces); `index.html` does this right (3px outline,
  accent variant in dev panel) — another fix to backport or retire.

## P3 — Polish

- `.dev.on` selected pill and `.nav a.on` rely on weight/colour only;
  add a check/dot indicator (also helps P1-2 semantics).
- Checks card uses `<br>`-separated lines instead of a list; tree uses
  `<p>` with `white-space:pre-wrap` instead of `<pre>`/list — both
  hurt AT navigation and copy-paste fidelity.
- `index.html` footer cites `ui/CRITIQUE.md` — good for contributors,
  meaningless for end users; keep only while prototype.
- Emoji/glyph rendering (▶ ➤ ▰) varies by platform/font; inline SVG
  icons would be consistent once this leaves mockup stage.

## Recommended fix order

1. Name the product Amulator in all UI files (P0-2); sample-label or
   retire 01/02/03 (P0-1, P1-1, P1-8) — cheapest path: mark directions
   "superseded by index.html, kept for reference" in CRITIQUE.md and
   add the badge to each.
2. Always-visible agent status strip + capability promotion (P1-6);
   tagline/mode naming (P1-7).
3. Semantics pass: device buttons, headings, glyph `aria-hidden`,
   `lang="bn"`, `aria-expanded` (P1-2, P1-3, P1-5).
4. Target sizes, stacked-panel borders, mid-width dev panel (P1-4, P1-9).
5. Shared tokens/phone CSS extraction before further UI work (P2).

## What was not checked

No browser rendering, screenshots, screen-reader pass, zoom/reflow at
200–400%, forced-colors, or touch-device testing was performed; layout
findings are from the CSS grid/breakpoint values, contrast from token
math. A rendered pass at 320/768/1024/1440px with keyboard-only
navigation is the next verification step before any of this is called
accessible.

## P0 resolution — 2026-12-14

Directions 01/02/03 now carry a persistent "Static mockup — sample
data" banner, disabled controls, "Not connected" agent state, and
sample labels on checks/tree/host claims. Product naming is Amulator
throughout the UI, including `$ amulator test`. Quick basics also
landed: phone muted-text contrast, 48px minimum control height,
focus-visible outlines, `lang="bn"` on Bangla omni text, balance no
longer a heading, and `aria-expanded` on the developer-panel toggle.
Remaining P1/P2 items above still stand unless explicitly named here.
