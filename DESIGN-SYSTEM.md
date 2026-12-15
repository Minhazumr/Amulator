# Amulator Design System v3 — Windows 11 Fluent, lite corporate

Owner direction 2026-12-14: look like a Windows app or Apple app.
Decision: **Windows 11 Fluent primary** (target users on Windows/low-end
laptops; Android testing on Windows). macOS variant later, same layout.
Supersedes v2 web-corporate and AGENTS.md Material You default.

## Native shell
Title bar 40px: app icon + Amulator, search centre, SAMPLE badge,
minimise/maximise/close right (native caption buttons, close hover red).
NavigationView sidebar 240px Mica-tinted: Home, Running, Results,
Devices, Settings; selected item accent bar + soft fill; Settings pinned
bottom. Content pane white/soft grey, 24px padding.
Command bar/toolbar under title: primary action, secondary actions,
overflow …; breadcrumb page title 20px semibold.
Status bar bottom 28px: mode, plain status, Developer details expand.
InfoBar for limits/sample; TeachingTip only first run.

## Tokens (Fluent)
Font Segoe UI Variable / Segoe UI, body 14, caption 12, title 20/28.
Accent #0067C0, accent-hover #005A9E, text #1B1B1B, secondary #605E5C,
bg #F3F3F3, layer #FFFFFF, layer-alt #FAFAFA, stroke #E0E0E0,
selected #E5F1FB, success #107C10, error #C42B1C, warning #7A5200.
Radius control 4, card 8, flyout 8. Border 1px, subtle shadow cards.
Mica sidebar tint, acrylic only flyouts/menus. No gradients/pills.
Density compact corporate: rows 40, buttons 32-36, targets >=40.

## Components
Button accent primary one/screen; standard button white+stroke;
toggle switch, checkbox, combo box, list view rows, expander for
passed/not-run groups, progress bar, badge, info bar.
Results: failed expanded, passed collapsed, not-run collapsed.
Developer details: collapsed status-bar expander; MCP/tree/logs/
tokens inside only, never GUI default, failure does not auto-expand.
Plain GUI copy; SAMPLE every screen; screenshot only on failure.
Preview labelled not real Android; Full Android limit visible.

## Accessibility
Focus rectangle 2px accent, keyboard nav sidebar/list, icon+word
status, AA contrast, 200% scaling reflow sidebar collapses to icons.

## Critique
v2 looked like corporate website, not native app. v3 adds titlebar,
NavigationView, command bar, status bar, Fluent controls/radii.
Risk: Fluent clone bland; mitigated verdict hierarchy/plain copy.
macOS later: traffic lights, sidebar vibrancy, SF font, toolbar.
Not verified: real WinUI rendering, screen reader, scaling.

## macOS variant (2026-12-14)
Same layout/copy as Windows, native macOS shell: traffic lights,
vibrant translucent sidebar, integrated toolbar + search, SF-like
type (SF Pro on macOS), Apple accent #0071E3, 6-12px radii, grouped
lists. Developer details collapsed in status bar; MCP/tree/logs/
tokens inside only. Results failed expanded, passed/not-run collapsed.
Images: ui/hifi-mac-1-home.png, hifi-mac-2-session.png,
hifi-mac-3-results.png. SAMPLE on every screen; Preview not real
Android. Not verified: real AppKit/SwiftUI rendering, VoiceOver.
