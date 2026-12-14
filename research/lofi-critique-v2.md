# Amulator lo-fi critique — My Team UX/design trio

Date: 2026-12-14. Reviewed lofi-1..4 PNGs + wireframes.md.
Owner rules: MCP collapsed default; GUI simple pass/fail only; plain language;
screenshot only on failure; rerun visible; sample labelled in image.

## Verdict: Reject v1. Redo before hi-fi.
Labelled empty boxes, grey lines. No copy/buttons/hierarchy/states tested.
wireframes.md overclaims locked decisions images do not show.

Scorecard: MCP collapsed FAIL (expanded ~40% session right side); simple GUI FAIL
(tree/MCP/tokens/diff/probe dominate); plain language FAIL; screenshot rule unclear;
rerun FAIL absent; sample label FAIL in PNGs (live-looking facts).

Per screen:
1 Home: no button, Drop/Probe conflated, Render/Emulator/Device unexplained,
equal cards false choice, NAV anonymous, recent = lines.
Fix: Open app file primary; status rows Preview ready-not real Android /
Full Android cannot run plain reason / No phone connected; sample rows or empty.
2 Probe: jargon title, empty checklist, Selected who/why, works list absent,
no Continue/Back/recheck/TCG warning. Fix: "Can this computer run your app?",
checklist, verdict sentence, Use Preview/Check again/Back, tech collapsed.
3 Session: MCP expanded violates owner; tree flat lines; no status/step/Pause/Stop;
app screen ambiguous mirror vs screenshot; tokens front-facing.
Fix: Running—Step plain, Pause/Stop, preview labelled not real Android,
Developer details collapsed drawer (MCP/tree/logs/tokens inside).
4 Results: counts look live, no rerun, no named tests, explanation lines,
diff+screenshot conflated, landscape screenshot vs portrait phone, skip unexplained.
Fix: 1 test failed / All passed headline, named list, expected/got/step plain,
portrait failure screenshot captioned sample, Run failed again primary, diff collapsed.

wireframes.md fixes needed: screenshot on-demand -> only failure; tokens visible ->
collapsed; add rerun + MCP-collapsed decision; GUI copy rule (user words vs dev terms);
8 screens claimed, 4 PNGs only.

## Improved v2 (this pass)
Images: lofi-v2-1-home.png, lofi-v2-2-session.png, lofi-v2-3-result-pass.png,
lofi-v2-4-result-fail.png. SAMPLE in header, real copy, primary buttons,
Developer details collapsed, simple Passed/Failed + plain reason + Run again,
failure screenshot only.
Still missing: Probe simplified image, Snapshots/Settings/Empty/Error simplified,
named test list, Pause beside Stop, portrait failure screenshot shape check,
accessibility rendered check. Not hi-fi approved.
No push.
