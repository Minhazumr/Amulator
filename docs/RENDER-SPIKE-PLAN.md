# Render Bridge — Real Spike Plan

**Status:** Spike plan + Python contract stub. **No live Android, Robolectric,
or JVM worker exists yet.** Companion to `docs/RENDER-BRIDGE.md` (design spec)
and ADR-001 (Rust core, JVM sidecar, Python stubs are reference only).

**Spike question:** can a supervised JVM worker running Robolectric +
Compose UI Test render a real debug/test-classpath Android app screen,
return the canonical semantic tree, act by selector, capture a screenshot,
and reset deterministically — headless, without KVM, inside the size/RAM
budget (`ARCHITECTURE.md` §8: render pack ≤180 MB, worker ≤1.5 GB RSS)?

**Timebox:** 5 working days once unblocked (§2). Each milestone has a
go/no-go gate; a failed gate routes to the fallback (§10), not to more hope.

---

## 1. Verified environment (2026-12-14, this VM)

Checked directly, not assumed:

| Item | Result |
| --- | --- |
| `java` / `javac` / `kotlinc` | **missing** (no `/usr/lib/jvm`, `JAVA_HOME` unset) |
| `adb` / `emulator` / `sdkmanager` / `aapt2` / `bundletool` | **missing** (`ANDROID_HOME`/`ANDROID_SDK_ROOT` unset, no `~/Android`) |
| `gradle` / `mvn` | **missing** |
| `/dev/kvm` | **absent** — emulator mode impossible here regardless |
| Python | 3.12.3 (stdlib stub + tests run) |
| CPU / RAM / disk | 4 cores, ~8 GB RAM (~3.1 GB available at check), 144 GB free |

Conclusion: the JVM spike **cannot start on this VM as-is**. What was done
instead, honestly: the host-side contract (intake classification, selector
resolution, tree diff, RPC framing, snapshot/reset semantics) is implemented
and tested in Python (`src/render_bridge/{intake,selector,protocol,session}.py`,
`tests/test_render_contract.py`). That is the reference the Rust core and JVM
worker must match; it proves nothing about Robolectric itself.

## 2. Unblock prerequisites (owner/infra decision)

1. **JDK** — install a JDK matching the pinned Robolectric/AGP matrix
   (expect 17+; confirm against the pinned versions at spike start, record
   exact versions in the spike report — do not float). Either system package
   or a `render-pack`-bundled JRE; the pack route is the product answer,
   a system JDK is enough for the spike.
2. **Network egress to Maven Central / Google Maven** for Robolectric,
   `android-all-instrumented` jars, Compose test artifacts, Roborazzi/RNG
   natives — or a pre-seeded content-addressed cache
   (`~/.cache/agentic-emu/render/`). Measure cold-download bytes; that number
   is a spike deliverable against the ≤180 MB budget.
3. **A fixture app**: tiny open-source-style Compose app built from source
   in-repo (`fixtures/render-app/`, not committed binaries): 3 screens
   (list, editor with password field, settings with switch), Room in-memory,
   `testTag`s, one classic `View` screen if cheap. Built as debug/unit-test
   variant only.
4. No KVM/adb needed for this spike. That is the point of render mode.

## 3. Worker architecture

```text
Rust core (drivers/render)                JVM worker (sidecar, 1 per session)
  spawn argv[] only, no shell               main(): read frames, dispatch
  stdin/stdout = length-prefixed JSON-RPC   stdout = frames ONLY
  stderr = bounded log ring buffer          stderr = logs (ShadowLog, println)
  watchdog: per-call timeout, kill-tree     one app + one SDK level per worker
  pool cap min(2, free_ram/1GB)             sequential: main-looper thread owns UI
        |                                            |
        +-- handshake / load_bundle / list_screens --+
        +-- render_screen / act / screenshot --------+
        +-- set_env / snapshot / reset / assert -----+
        +-- shutdown ---------------------------------+
```

- **Framing:** 4-byte big-endian length + UTF-8 JSON, 16 MiB cap, incremental
  decode. Reference implementation + fixture:
  `src/render_bridge/protocol.py`, `tests/fixtures/render/worker-rpc.json`.
  Unknown method / oversized frame = drop connection, recycle worker.
- **Handshake** returns worker version, protocol version, JDK version,
  Robolectric version, cached SDK levels, graphics mode (legacy vs RNG),
  and capability flags (`interactive_actions`, `screenshot_fidelity`, …).
  Core merges this into `CapabilityReport`; never claim what handshake
  didn't report.
- **Threading:** Robolectric/Compose test APIs are main-thread bound.
  Worker = one UI thread executing requests serially + IO thread for frames.
  No concurrent renders in one worker; parallelism = more workers.
- **Classloading:** Robolectric's `SandboxClassLoader` is per SDK level +
  config. Changing SDK, app, or persona seed class = new sandbox or new
  process (see reset, §7). Budget 350–700 MB heap per sandbox; measure RSS.
- **Determinism:** paused looper (`LooperMode.PAUSED`), Compose
  `mainClock` manual advance with idle budget (default 2 s wall), fixed
  clock/locale/timezone/font-scale per persona, animations disabled or
  clock-stepped. Infinite animation ⇒ `RENDER_INFINITE_ANIMATION_TIMEOUT`,
  never a hang.

## 4. APK / AAB intake — the honest decision table

Robolectric executes **JVM bytecode from a unit-test classpath** with merged
manifest + compiled resources. It does not execute an APK. `classes.dex` is
Dalvik bytecode; converting dex→jar is lossy (R8 obfuscation, missing debug
registry, binary `resources.arsc`, split configs) and is **not** a supported
path. Intake therefore classifies and routes; it never pretends.

| Input | Render verdict | Route |
| --- | --- | --- |
| Source project / debug+test build output ("render bundle": `classes.jar` + test classes + merged `AndroidManifest.xml` + `resources.ap_`/`R.txt` + `render-catalog.json`) | **Supported** (primary) | Worker `load_bundle` |
| Debug APK (even debuggable) | Inspect-only: manifest/entry/ABI report | Rebuild render bundle from source, or emulator/device |
| Release/R8 APK | Inspect-only, opaque | `RENDER_APK_ONLY_OPAQUE` → emulator/device |
| AAB | Inspect-only (modules listed) | `bundletool build-apks` → emulator/device; render needs source |
| Split APK set | Inspect-only | emulator/device |
| Corrupt / zip-slip / oversized archive | Rejected | `APK_INVALID` / `PATH_TRAVERSAL_BLOCKED`, never extracted |

Implemented now (stdlib zip inspection, no extraction):
`src/render_bridge/intake.py` — kind detection (apk/aab/zip), dex list,
native ABIs, manifest/resources/catalog presence, structured errors,
native-`.so` warning. The Rust port must keep: magic-byte check, entry-count
and entry-size caps, traversal rejection, argv-only paths.

**Render bundle format** (spike deliverable, versioned `bundle.json`):
`{schema_version, package, sdk_levels[], classpath[], manifest, resources,
catalog, personas_dir, sha256 per file}`. Produced by a Gradle task in the
fixture app first; a shipped Gradle plugin is post-spike.

## 5. Semantic tree extraction

Single pass after looper/clock settle, merged from both hierarchies:

1. **Compose:** `SemanticsOwner` roots via Compose UI Test
   (`createAndroidComposeRule` / `createComposeRule` under Robolectric),
   merged tree by default (`useUnmergedTree=false`), unmerged on request.
   Map `SemanticsNode.config` → role/text/content_desc/state
   (clickable/editable/checked/focused/password…), `boundsInRoot` → bounds,
   `testTag` → stable identity.
2. **Views:** walk `Activity` decor view; splice Compose subtree in place of
   `AndroidComposeView` (no duplicate wrapper). Map widget class → role,
   `resource-id` short+full forms, `EditText` input type → password flag.
3. **Canonicalize host-side** (already implemented + tested):
   `tree.py` pruning (invisible, zero-area, decorative containers hoisted),
   password redaction to `[REDACTED]`, 200-char text truncation, stable
   `n_<6hex>` refs from testTag/resource_id+role+sibling index.
   Worker emits raw nodes; core owns canonical form so all three modes
   share one normalizer.
4. **Diff:** `selector.diff_trees` (added/removed/changed with dotted
   `state.*` fields, unchanged count). Screen change or >60% churn ⇒ full
   tree with `fallback_reason`, per `spec/MCP-API.md` §5.3.

Spike must verify: refs stable across an unrelated sibling insertion;
password never appears in tree/diff/logs; tree node count deterministic
across 5 identical renders.

## 6. Act-by-selector, screenshot

**Selector resolution** (host-side contract implemented in `selector.py`):
`node_ref`, `resource_id` (short or `pkg:id/x`), `text`/`content_desc`
(exact|contains|regex), `role`, `class_name`, nested `within`, `index`,
`must_be_visible/enabled`. Zero matches ⇒ `ELEMENT_NOT_FOUND` (retryable),
many without index ⇒ `AMBIGUOUS_SELECTOR` with sample refs, disabled/
non-editable/non-scrollable ⇒ `ELEMENT_NOT_ACTIONABLE`.

Worker execution of a resolved node, in preference order:
Compose semantics action (`performClick`, `performTextInput/Replacement/
Clearance`, `performScrollToIndex`, touch input for long-press/swipe) →
View `performClick`/`setText`+watchers → synthesized `MotionEvent` at
bounds center (last resort, flagged `input_source: "synthetic_touch"`).
Then settle looper/clock, re-extract, return diff + `before/after_rev_id`.
WebView DOM, system dialogs, IME ⇒ `ACTION_NOT_SUPPORTED_IN_RENDER` with
emulator/device hint. Typing into a password node: `redacted_echo: true`,
text never logged (contract-tested in `session.py` stub).

**Screenshot:** same laid-out frame, on demand only.
Robolectric Native Graphics (`@GraphicsMode(NATIVE)`, Skia host natives)
via Roborazzi capture; legacy shadow canvas only as degraded fallback with
`mode_fidelity` downgraded in the report — never silently. PNG first
(WebP if encoder is free), bounds↔pixels 1:1 at declared density, optional
crop by selector/bounds, `sha256` + dimensions in artifact (shape already
proven by `screenshot.py` stub). Spike measures: capture latency, RNG native
lib size per OS/arch, font/emoji divergence notes.

## 7. Snapshot / reset — no heap-serialization magic

A JVM heap cannot be snapshotted generically. Render snapshot is a
**checkpoint contract**, and docs/UI must say so:

- `snapshot(name)` = {persona + seed, env overrides, fixture DB dump
  (Room/SQLite file copy or table export), nav route + args, fake-repo
  state export if the catalog provides it}. Size + scope `jvm_memory`
  reported (name kept for MCP compatibility; meaning documented here).
- `reset(snapshot)` = restore DB dump, re-seed fakes, relaunch screen at
  saved route, re-apply env. `rev_id` keeps increasing (never rewinds) —
  contract-tested in the stub.
- `reset(app_data)` = wipe sandbox files/prefs/DB, relaunch.
- `reset(clean_boot)` = **recycle worker process** (generation+1), clear
  snapshots. This is also the leak cure: static singletons, Hilt graphs,
  native SQLite handles.
- Fast in-process reset (recompose + clear looper + reseed) is an
  optimization to prove in M4; if state leaks are observed, default to
  process recycle and publish the measured latency instead of claiming
  "instant".

## 8. Process isolation & security

- One worker process per session; untrusted app bytecode never runs in core.
- Scrubbed env, private temp working dir per session (deleted on stop),
  read-only artifact cache, argv-array spawn (no shell), kill-tree on
  timeout/cancel/exit (Unix process group / Windows Job Object, per ADR-001).
- Network deny-by-default: worker egress blocked at OS level where possible
  (netns/seccomp on Linux, firewall rule elsewhere) + in-process HTTP
  interceptor for `network_mock`; unmatched host ⇒ deterministic failure,
  not a real request. (`SecurityManager` is deprecated/removed — do not
  design on it; `RENDER-BRIDGE.md` §2.4 mention is superseded by this.)
- Resource caps: `-Xmx`, CPU/wall timeouts per call, frame-size cap,
  stdout frame purity (app `println` captured to log ring, never corrupts
  RPC), recycle after N renders / OOM / native crash, RSS watchdog.
- Password redaction in tree, diff, act echo, logs, crash reports.
- Known residual risk: JVM sandboxing is weaker than a VM. Render mode is
  for the user's own/CI apps; hostile-APK analysis belongs in emulator mode.
  Say so in capabilities/docs.

## 9. Milestones & acceptance tests

| # | Milestone | Acceptance (all must pass, output shown) |
| --- | --- | --- |
| M0 | Contract stub (done, this change) | Python suite green: intake apk/aab/invalid/traversal, selector found/ambiguous/not-found/actionable, diff, RPC framing chunked+oversized, snapshot/reset/redaction. No Android claimed. |
| M1 | Worker boots | Headless Linux, no KVM: spawn worker, handshake reports real JDK/Robolectric/SDK versions; cold start→handshake timed; kill-tree leaves no orphan; stdout purity under app `println`. |
| M2 | First real render | Fixture app list screen via render bundle: canonical tree matches golden JSON (refs, roles, bounds sane), password redacted, 5 runs byte-identical tree; cold render <3 s target, warm <500 ms target (report actuals). |
| M3 | Act + diff + screenshot | tap→editor, type (incl. password, redacted echo), submit→list; diff smaller than full tree; ambiguous/not-found errors structured; PNG dimensions = root bounds 1:1, sha256 matches; RNG vs legacy fidelity labeled. |
| M4 | Personas, env, snapshot/reset | empty vs dense persona deterministic counts; dark+RTL+font-scale 1.5 changes bounds/direction; mutate→snapshot→mutate→reset restores; clean_boot recycles (new PID/generation); leaked-static test case decides fast-vs-recycle default. |
| M5 | Intake & failure honesty | Real debug APK, release APK, AAB classified inspect-only with correct codes; native-`.so` app fails `RENDER_NATIVE_SO_UNSUPPORTED`; shadow-gap API fails `RENDER_SHADOW_GAP`; WebView act fails with escalation hint; egress attempt blocked. |
| M6 | Budget & soak | 50 sequential renders: RSS ≤1.5 GB, no growth trend; cold cache download + unpacked pack size vs ≤180 MB; worker pool cap enforced; report published with versions pinned. |

**Go/no-go after M3:** if Compose semantics + act + RNG screenshot don't work
on the fixture app within the timebox, stop and take §10 fallback; do not
extend silently. **After M6:** decide render-pack packaging (bundled JRE vs
system JDK) from measured bytes.

## 10. Fallbacks: Paparazzi / Roborazzi

| Option | What it gives | What it cannot do | When chosen |
| --- | --- | --- | --- |
| **Robolectric + Roborazzi/RNG** (primary) | Interactive loop, Activity/Nav, Room, semantics, Skia screenshot | Native .so, WebView, Binder, pixel-exact GPU | Default if M1–M3 pass |
| **Paparazzi** (layoutlib) | Stateless `@Preview`/composable render, high-fidelity layout screenshot, no Robolectric shadows | No Activity lifecycle, no act loop, no Room/nav; semantics partial | Stateless design-system lane; or primary if Robolectric shadow gaps block fixture screens — then `capabilities` must mark `act`/lifecycle unavailable (`MODE_CAPABILITY_GAP`), product becomes screenshot+tree viewer, owner decision required |
| **Roborazzi alone** | Screenshot capture/compare on Robolectric | Not an engine; inherits Robolectric limits | Already part of primary; never a standalone fallback |
| **Emulator/device only** | Real Android | Needs KVM/adb; slow loop | If both JVM lanes fail M3 gate: render mode cut, honest capability report says so |

Paparazzi lane, if built, is a second worker type behind the same RPC
(`engine: "layoutlib"`), sharing intake/tree/screenshot contracts.

## 11. Risks & open questions

- **Version matrix:** Robolectric × AGP × Compose × JDK × SDK level
  compatibility is the top spike risk. Pin, record, test one SDK level
  first (fixture `compileSdk`), expand only after M3.
- **android-all jar weight** per SDK level vs 180 MB pack: measure in M6;
  lazy per-SDK download likely required.
- **RNG native binaries** per OS/arch (Linux x64/arm64, macOS arm64,
  Windows x64): availability + size unknown until M3/M6.
- **Hilt/DI-heavy apps:** catalog factories must construct screens with
  fakes; apps that only wire via Hilt modules need a debug module — adoption
  cost, documented in `RENDER-BRIDGE.md` §8, not solved by the spike.
- **Owner decisions pending** (`RENDER-BRIDGE.md` §10): SDK levels to
  pre-cache, APK-only priority (this plan: defer, inspect-only), KSP vs
  explicit registry (this plan: explicit first, KSP later).

## 12. What exists today vs not

Exists (tested): canonical tree normalize/prune/redact, sample PNG artifact,
intake classification, selector resolution, tree diff, RPC framing,
act/snapshot/reset contract stub — all Python stdlib, sample data labeled.
Not exists: JVM worker, Robolectric anything, Gradle fixture app, render
bundle producer, Rust port. Next action is §2 unblock, then M1.
