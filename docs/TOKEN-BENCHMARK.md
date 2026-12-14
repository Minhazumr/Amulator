# Token Benchmark — Compact Diffed Tree vs Verbose Tree Formats

**Status: representative-format benchmark, run 2026-12-14. Not a live
competitor measurement.** No Maestro or Appium binary was run, no device or
emulator was involved, and Amulator itself has no working `tree` driver yet
(MCP server is a stub). What was measured is payload size of four
*renderings of the same fixture screens*. This is the harness the
competitive research (`../research/competitive.md`, proof obligation 1)
asks for; replacing the representative renderings with live captures is the
remaining step before any external claim.

Harness: [`../benchmarks/token_benchmark.py`](../benchmarks/token_benchmark.py)
(stdlib only). Invariants pinned by `../tests/test_token_benchmark.py`;
Amulator payloads are validated against `TreeOutput` in
`../spec/tools.schema.json` by that suite.

## Method

- **Fixtures (sample data, deterministic):** three synthetic screens built
  in code — `login` (10 source nodes, incl. a password field, an invisible
  node, decorative wrappers), `shop_list` (90 nodes, 12 product rows),
  `settings` (149 nodes, 24 switch rows). Every format renders the *same*
  source tree, so node content is held constant; a test asserts the verbose
  formats carry every source node.
- **Formats:**
  - `amulator_full` — spec `TreeOutput` envelope, pruned (invisible and
    decorative containers dropped, children promoted), password text
    redacted, compact JSON. Null fields are kept, as in the spec example;
    no extra compaction beyond the spec was applied.
  - `amulator_diff` — spec `TreeOutput` with a `TreeDiff` for one step:
    2 changed nodes (full node objects, per schema), 1 added node,
    `unchanged_count` for the rest.
  - `appium_xml_representative_*` — hand-built UiAutomator `pageSource`
    XML shape (18 attributes per node incl. `bounds="[l,t][r,b]"`,
    `displayed`, `long-clickable`), all source nodes kept. Representative
    of Appium MCP hierarchy output; **not captured from Appium**.
  - `maestro_json_representative_*` — hand-built nested
    `{attributes: {...}, children: [...]}` hierarchy JSON shape, all source
    nodes kept. Representative of Maestro hierarchy output; **not captured
    from Maestro**.
  - Verbose formats are measured both pretty-printed (as MCP text content
    commonly arrives) and minified, so the comparison does not depend on
    whitespace.
- **Counting:** character and byte counts are exact. Token counts in the
  table below are a documented regex estimate (`regex-estimate-uncalibrated`:
  letter runs ≈5 chars/token, digit runs ≈3, punctuation runs ≈2,
  whitespace free) because no real tokenizer was available in the run
  environment. If `tiktoken` is installed, the harness automatically uses
  exact `cl100k_base` counts and labels them as such. Treat estimated
  absolute token values as uncalibrated; use chars for exact comparisons
  and tokens for relative ordering.

## Results (2026-12-14 run)

Token method: `regex-estimate-uncalibrated` (competitor formats representative, not live captures).

| Screen (source nodes) | Format | Chars | Tokens | vs Amulator full |
| --- | --- | ---: | ---: | ---: |
| login (10) | amulator_diff | 1753 | 677 | 0.66x |
| login (10) | amulator_full | 2747 | 1029 | 1.00x |
| login (10) | appium_xml_representative_minified | 3716 | 1269 | 1.23x |
| login (10) | appium_xml_representative_pretty | 3832 | 1270 | 1.23x |
| login (10) | maestro_json_representative_minified | 2876 | 1060 | 1.03x |
| login (10) | maestro_json_representative_pretty | 6591 | 1192 | 1.16x |
| shop_list (90) | amulator_diff | 1768 | 682 | 0.07x |
| shop_list (90) | amulator_full | 26363 | 9800 | 1.00x |
| shop_list (90) | appium_xml_representative_minified | 33429 | 11470 | 1.17x |
| shop_list (90) | appium_xml_representative_pretty | 35249 | 11482 | 1.17x |
| shop_list (90) | maestro_json_representative_minified | 26388 | 9813 | 1.00x |
| shop_list (90) | maestro_json_representative_pretty | 82043 | 11000 | 1.12x |
| settings (149) | amulator_diff | 1796 | 691 | 0.05x |
| settings (149) | amulator_full | 40990 | 15219 | 1.00x |
| settings (149) | appium_xml_representative_minified | 55423 | 19008 | 1.25x |
| settings (149) | appium_xml_representative_pretty | 58578 | 19032 | 1.25x |
| settings (149) | maestro_json_representative_minified | 43753 | 16240 | 1.07x |
| settings (149) | maestro_json_representative_pretty | 136060 | 18231 | 1.20x |

### Per-session model (derived arithmetic, not a measurement)

A 20-step session modelled as 1 full tree + 19 one-step diffs (Amulator)
vs 20 full verbose trees (representative formats, minified), estimated
tokens from the table above:

| Screen | Amulator model | Appium XML repr. | Maestro JSON repr. |
| --- | ---: | ---: | ---: |
| login | 13,892 | 25,380 (1.83x) | 21,200 (1.53x) |
| shop_list | 22,758 | 229,400 (10.08x) | 196,260 (8.62x) |
| settings | 28,348 | 380,160 (13.41x) | 324,800 (11.46x) |

## Findings (honest reading)

1. **The diff is the differentiator, not the full tree.** A one-step diff
   is ~1.75–1.80k chars regardless of screen size (10→149 nodes), while
   every full-tree format grows with the screen. On large screens a diff
   step is ~5–7% of Amulator's own full tree.
2. **Amulator's full tree is only modestly smaller than verbose formats**
   (~1.17–1.25x vs representative Appium XML, ~1.00–1.07x vs minified
   representative Maestro JSON — i.e. essentially tied on `shop_list`).
   The 9-boolean `state` object, null fields, and `bounds` object per node
   eat the pruning win. Any claim of a dramatically cheaper *full* tree
   would be false on this evidence. Compaction candidates if this ever
   matters: omit null optional fields, omit default-false state flags
   (schema change; `TreeNodeState` currently requires all nine).
3. **Pretty-printing is a real but secondary cost** in chars (up to ~3.1x
   chars for Maestro-style JSON on `settings`); the estimator prices
   whitespace at zero, so real tokenizers will show a larger pretty penalty
   than the token column does.

## Caveats

- Representative competitor payloads are hand-built shapes, not captures.
  Real Appium/Maestro MCP outputs may include extra envelope text, fewer
  attributes, filtering, or their own compaction — in either direction.
  Do not quote these numbers as "Appium costs X" or "Maestro costs Y".
- Fixture screens are synthetic and wrapper-light compared with real
  Compose/View hierarchies; real screens usually have more decorative
  depth (which would help pruning) and longer text (which would not).
- The diff scenario is a small change (2 changed + 1 added). Navigation to
  a new screen falls back to full (`screen_changed` / `ROOT_CHANGED`), so
  real sessions mix full and diff observations; the 20-step model assumes
  no screen changes and no screenshots, logs, or tool-schema overhead.
- Tool-definition overhead (`tools/list` schemas) is excluded for all
  sides. Amulator's advertised schemas embed the full `$defs` per tool;
  that cost is real, unmeasured here, and should be benchmarked before
  claiming end-to-end token economy.
- Token estimates are uncalibrated (see Method). Re-run with `tiktoken`
  installed for exact `cl100k_base` counts; other model tokenizers differ.
- This table is a transcription of one run; the harness is deterministic,
  so re-running is the source of truth if numbers ever disagree.

## Reproduce / extend

```sh
python3 benchmarks/token_benchmark.py            # plain rows
python3 benchmarks/token_benchmark.py --markdown # table as above
python3 benchmarks/token_benchmark.py --json     # machine-readable
python3 -m unittest discover -s tests            # invariants
```

To upgrade from representative to measured: capture real `pageSource` /
hierarchy payloads from Appium MCP and Maestro MCP on the same app/screen,
add them as fixture files with capture provenance (tool version, date,
device/emulator), render the Amulator side from the same screen, and
re-run. Until then, every competitor number here stays labelled
representative.
