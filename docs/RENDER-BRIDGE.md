# Render-Mode Bridge Specification (`render` Driver)

**Status:** Design Specification (v0.1 — Planned, not yet implemented)  
**Related:** [CONCEPT.md](../CONCEPT.md), [ARCHITECTURE.md](./ARCHITECTURE.md)

This document specifies the `render` mode bridge for Agentic Emulator: an off-device JVM runtime that renders Android Jetpack Compose and View screens, extracts compact semantic UI trees and structural diffs in a single pass, captures on-demand screenshots, and dispatches semantic actions without requiring a booted Android OS or hardware virtualization.

---

## 1. Purpose & Honest Positioning

`render` mode is the **fast, virtualization-free execution lane** in Agentic Emulator's unified three-mode contract (`render`, `emulator`, `device`).

- **Where `render` fits:** Sub-2-second (target) session startup and instant in-memory reset on restricted CI containers, low-RAM laptops, and tight agent edit-verify loops where UI semantics, navigation logic, state transitions, and layout checks matter more than OS/hardware fidelity.
- **What `render` is NOT:** `render` is **not real Android**. It executes app JVM/ART-compatible Kotlin/Java bytecode against host framework shadows (`Robolectric`) or Android Studio `layoutlib` (`Paparazzi`), not the Linux kernel, Bionic libc, ART runtime, Binder IPC, or hardware GPU drivers.
- **When to escalate:** Any workflow touching native `.so`/NDK libraries, real Chromium `WebView`, multi-process Binder services, camera/BLE/biometrics, Play Services/DRM, or pixel-exact OEM rendering **must** fail fast with `CAPABILITY_UNSUPPORTED` and escalate to `emulator` (KVM/WHPX/HVF) or `device` (ADB).

---

## 2. Engine Comparison & Host Architecture

### 2.1 Honest Engine Comparison

| Dimension | **Robolectric** | **Paparazzi** | **Roborazzi** |
| :--- | :--- | :--- | :--- |
| **Core Mechanism** | JVM Android framework shadows (`ShadowLooper`, `ShadowSQLite`, `ShadowActivity`) + `ComposeTestRule` | Android Studio `layoutlib` running directly on host JVM without Robolectric | Screenshot capture & comparison layer built on top of Robolectric (+ Robolectric Native Graphics, RNG) |
| **Interactive Loop (`act`)** | **Yes.** Supports `ComposeTestRule` semantics actions, `MotionEvent` / `KeyEvent` dispatch, `ActivityScenario`, and state mutation | **No.** Single-shot stateless layout/draw pass; no live looper, `Activity` lifecycle, or multi-step user input loop | **Yes** (inherits Robolectric test loop; captures frames between actions) |
| **Semantic Tree Extraction** | **Full.** Direct access to Compose `SemanticsOwner` and `View` hierarchy in the same frame | **Partial.** `layoutlib` View/Compose render tree exists internally, but no full Android `Activity` / test semantics harness | **Full** (via underlying Robolectric / Compose test node host) |
| **Room / Repo / Coroutines** | **Yes.** Runs SQLite (via `sqlite4java`/bundled native sqlite) and JVM ViewModels/coroutines | **Manual only.** Requires pre-built static UI state passed directly into a `@Composable` | **Yes** (same JVM test environment as Robolectric) |
| **Graphics / Screenshot Output** | Legacy shadow canvas (low fidelity) unless **RNG (`@GraphicsMode(NATIVE)`)** is enabled | High-fidelity Skia/`layoutlib` software rendering (close to Studio Layout Inspector) | Uses **RNG** (Skia/native host binaries) or PixelCopy/view bitmap capture + diffing |
| **Artifact Input Model** | Source test classpath (debug/unit-test) or compiled classes + merged resources/manifest | Source test classpath + merged resources (`layoutlib` jar + platform resources) | Same as Robolectric |
| **Primary Failure Modes** | Shadow gaps for newer/vendor APIs; static state leaks between tests; RNG native lib OS matrix | Cannot run `Activity`, navigation controllers, Room, or multi-step flows | Inherits Robolectric shadow gaps + RNG host native binary packaging weight |

### 2.2 Recommendation: Primary + Fallback Combination

- **Primary Engine — Robolectric + Compose UI Test Rule + Roborazzi/RNG:**
  - **Justification:** Agentic Emulator requires an **interactive multi-step loop** (`launch` → `get_ui_tree` → `act` → `get_ui_tree(diff)` → `assert`), not merely static screenshot diffing. Robolectric provides `Activity`/`NavController` lifecycle, in-memory Room/SQLite, deterministic clock/locale shadows, and `SemanticsNode` inspection. Enabling Robolectric Native Graphics (`@GraphicsMode(NATIVE)`) via Roborazzi's capture pipeline provides real Skia-backed screenshots on demand from the exact same frame as the semantic tree.
- **Secondary / Stateless Fast-Lane — Paparazzi (`layoutlib`):**
  - **Justification:** When an app only needs stateless, single-screen `@Preview` or pure-Compose rendering (e.g., design-system components, or screens blocked by a Robolectric framework shadow gap), a `layoutlib` runner can render the composable without booting a Robolectric `Application` or shadow environment.
  - **Honest Constraint:** When the `layoutlib` lane is active, `capabilities` explicitly marks `interactive_actions`, `room_persistence`, and `activity_lifecycle` as unavailable (`MODE_CAPABILITY_GAP`).

### 2.3 Bridge Module Layout

```text
src/render-bridge/
├── bridge-protocol/        # JSON-RPC / stdio framing, canonical tree, error & persona DTOs
├── bridge-host-cli/        # Control-plane driver adapter (spawns & supervises JVM workers)
├── bridge-worker-robo/     # Isolated JVM worker: Robolectric + ComposeTestRule + RNG capture
├── bridge-worker-layout/   # Optional stateless JVM worker: Paparazzi/layoutlib fast-lane
├── bridge-annotations/     # Lightweight @RenderScreen / RenderRegistry API (no-op in release)
└── bridge-fixtures/        # Deterministic clock, locale, fake-repo & persona loader contracts
```

### 2.4 Hosting, Isolation & Lifecycle

1. **Worker JVM Process Isolation:**
   - Control plane (`agentic-emu`) never runs untrusted app bytecode in-process. It spawns a dedicated worker JVM subprocess per session over `stdin`/`stdout` length-prefixed JSON-RPC (or a `0600` Unix domain socket).
   - Worker runs with a restricted `working_dir`, scrubbed environment variables, and a JVM `SecurityManager`-replacement OS sandbox (read-only cache mounts, deny-by-default outbound sockets via custom `SocketImplFactory` / proxy env + seccomp/netns where supported).
2. **Inputs (Source-Available vs Compiled APK):**
   - **Primary (Source-Available / Gradle Artifact):** Consumes the debug/test runtime classpath (`classes.jar`, test-only `RenderRegistry`, merged `AndroidManifest.xml`, compiled resources `resources.ap_`, and `R.txt`).
   - **Limited APK-Only Fallback:** An APK's `classes.dex` can be converted via `dex2jar` / D8-reverse or loaded via Robolectric `ApkLoader` only for manifest/resource inspection and simple `Activity` inflation; complex apps with obfuscated R8 classes or missing debug registries face severe limits (see §7).
3. **Classloader & Reset Between Renders:**
   - Robolectric creates an `InstrumentingClassLoader` (`SandboxClassLoader`) per Android SDK level + `Application` configuration.
   - **Fast Reset (`reset(scope: "screen")`)**: Resets Compose composition, clears main `ShadowLooper` queues, resets fake repositories/Room in-memory DB, and restores `FakeClock`/locale without tearing down the JVM.
   - **Hard Reset (`reset(scope: "session")`)**: Disposes the `SandboxClassLoader` (or recycles the worker JVM process) when static singletons, Hilt/Dagger graphs, or native SQLite handles leak state.
4. **Concurrency Limits & Jar Caching:**
   - **Concurrency:** Each Robolectric sandbox holds ~350–700 MB heap (target <= 1.5 GB total RSS per worker per `ARCHITECTURE.md` §8). Default worker pool cap is `min(2, floor(free_ram_mb / 1024))`; a single worker executes one render/action pass sequentially on its main looper thread.
   - **Artifact Cache:** `android-all-instrumented-*.jar`, RNG native Skia binaries, and `layoutlib` platform jars are stored content-addressed under `~/.cache/agentic-emu/render/` (mounted read-only into workers) so repeated sessions avoid Maven/network fetches.

### 2.5 Worker JSON-RPC Interface & Render Sequence

Control plane (`bridge-host-cli`) communicates with `bridge-worker-robo` over length-prefixed JSON-RPC on `stdin`/`stdout`:

```json
// Request: Control Plane -> Worker JVM
{
  "id": "req-014",
  "method": "render_screen",
  "params": {
    "screen_id": "note_list",
    "args": { "filter": "all" },
    "persona": "dense_edge",
    "env": { "theme": "light", "font_scale": 1.0, "locale": "en-US", "viewport": [412, 915, 420] },
    "tree_opts": { "mode": "diff", "since_rev": 3, "max_depth": 12 },
    "capture_screenshot": false
  }
}
```

```text
Agent -> Control Plane: launch(screen_id="note_list", persona="dense_edge")
Control Plane -> Worker JVM: RPC { method: "render_screen", screen_id, persona, env }
  Worker: 1. Apply env overrides (Locale, ZoneId, FakeClock, FontScale, Theme, DisplayMetrics)
  Worker: 2. Seed deterministic persona fixtures into in-memory DB / fake repos
  Worker: 3. Instantiate screen via RenderCatalog factory inside ComposeTestRule
  Worker: 4. Advance main looper + Compose test clock (advanceUntilIdle, bounded)
  Worker: 5. Single-pass walk: SemanticsOwner + ViewRootImpl -> raw node tree
  Worker: 6. Prune, redact passwords, assign stable refs, compute diff vs rev_id
  Worker: 7. (Only if requested or assert failed) Render RNG bitmap -> WebP/PNG
Worker -> Control Plane: { rev_id, tree_or_diff, metrics: { render_ms, node_count }, screenshot_opt }
Control Plane -> Agent: Canonical get_ui_tree / launch response
```

---

## 3. Compose Screen Registry

An app under test exposes screens deterministically so agents do not have to click blindly from a cold splash screen.

### 3.1 Registration Mechanisms (Priority Order)

1. **Explicit Registry API (`RenderCatalog`) — Primary:**
   - Debug/test source set registers screens in a dedicated `AppRenderCatalog` object discovered via `ServiceLoader` (`META-INF/services/dev.agenticemu.render.RenderCatalog`).
   - Supports constructor/DI fake-repo wiring, navigation arguments, and custom state setups.
2. **Annotation + KSP Discovery (`@RenderScreen`) — Ergonomic Wrapper:**
   - Developers annotate wrapper composables with `@RenderScreen(id = "...", title = "...", tags = [...])`; a lightweight KSP processor generates the `RenderCatalog` implementation in `build/generated/ksp/debug/` so release builds compile zero bridge code.
3. **`@Preview` Discovery — Zero-Config Fallback:**
   - If no explicit `RenderCatalog` exists, the build-time scanner indexes `@Preview` functions (excluding private/multi-parameter previews without `@PreviewParameter`) and synthesizes registry entries (`id = "preview:<fqn>"`, `entry_type = "preview"`).

### 3.2 Kotlin Bridge Contract (`bridge-annotations`)

```kotlin
interface RenderCatalog {
    val schemaVersion: String get() = "1.0"
    fun entries(): List<RenderScreenEntry>
}

interface RenderScreenEntry {
    val id: String
    val version: String
    val title: String
    @Composable fun Content(env: RenderEnvironment, args: Map<String, Any?>)
}

@Target(AnnotationTarget.FUNCTION)
@Retention(AnnotationRetention.SOURCE)
annotation class RenderScreen(
    val id: String,
    val title: String = "",
    val version: String = "1.0.0",
    val tags: Array<String> = []
)
```

### 3.3 Registry Entry Schema

```json
{
  "id": "note_editor",
  "version": "1.2.0",
  "title": "Note Editor",
  "entry_type": "composable",
  "factory_class": "com.example.fieldnotes.debug.render.NoteEditorEntry",
  "nav_route": "notes/{noteId}?draft={isDraft}",
  "deep_link": "app://fieldnotes/notes/{noteId}",
  "args_schema": {
    "type": "object",
    "properties": {
      "noteId": { "type": "string", "default": "note-001" },
      "isDraft": { "type": "boolean", "default": false }
    }
  },
  "required_permissions": ["android.permission.CAMERA"],
  "required_state_tags": ["room_seeded", "auth_signed_in"],
  "supported_personas": ["empty_state", "typical", "dense_edge", "large_text_rtl_dark"],
  "tags": ["offline_first", "form", "room"]
}
```

### 3.4 Versioning, Non-Compose Views & Navigation

- **Versioning:** Each entry carries a `version` string and `catalog_schema_version` (initially `"1.0"`). Breaking changes to `args_schema` bump the entry version; the agent receives `REGISTRY_ARGS_MISMATCH` with the expected JSON schema in `hint`.
- **Build-Time vs Runtime Discovery:** A Gradle task / KSP pass emits `render-catalog.json` alongside test classes for fast `capabilities` / `list_screens` inspection without booting the JVM; the worker validates `factory_class` existence on `launch`.
- **Non-Compose `View` / XML Screens:** Supported via `entry_type: "activity"` or `"fragment_view"`, inflated inside Robolectric `ActivityController` / `AndroidViewBinding` and walked through the merged View-to-Semantic mapper (§5.1).
- **NavGraph & Deep-Link Alternatives:** Apps using Jetpack Navigation can register a single `entry_type: "nav_graph"` pointing at their `NavHost` with `startDestination` overridden per `nav_route`, or use `entry_type: "deep_link"` to launch an `Activity` via `Intent(ACTION_VIEW, Uri.parse(...))`.

---

## 4. Sample Data & Personas

### 4.1 Fixture & Persona Model

All render-mode data is **synthetic sample data**—never real user exports, production tokens, or PII. A **Persona** bundles seed data + environment overrides under a stable identifier:

| Persona ID | Purpose | Environment Overrides | Seed Data Shape |
| :--- | :--- | :--- | :--- |
| `empty_state` | Verify zero-data placeholders, CTAs, and empty-list accessibility | `en-US`, `1.0x`, light | 0 records, signed-in offline profile, empty sync queue |
| `typical` | Standard happy-path agent navigation & CRUD verification | `en-US`, `1.0x`, light | 12 records, 2 categories, 1 pending sync item |
| `dense_edge` | Overflow, truncation, long titles, special UTF-8, pagination boundaries | `en-US`, `1.0x`, light | 250 records, 300-char titles, multi-line tags, conflict flag |
| `large_text_rtl_dark` | Accessibility & layout stress (overlap, clipping, contrast, RTL mirroring) | `ar-EG` (RTL), `1.5x` font scale, dark theme | Mixed LTR/RTL strings, long numeric values, error banner |

### 4.2 Deterministic Seeding, Env Injection & Fixture Format

- **Deterministic Seeding:** Seed generators take a fixed `seed: Long` (default `42L`) and deterministic IDs (`"item-0001"`), never `UUID.randomUUID()` or `System.currentTimeMillis()`.
- **Fake Repositories & Injection:** The bridge passes a `RenderEnvironment` into the screen factory:
  ```kotlin
  interface RenderEnvironment {
      val persona: String
      val seed: Long
      val clock: RenderClock          // fixed instant, advanceable via set_env
      val locale: Locale
      val zoneId: ZoneId
      val isDarkTheme: Boolean
      val fontScale: Float
      fun <T : RoomDatabase> inMemoryDb(klass: Class<T>): T
      fun fixtureTable(tableName: String): List<Map<String, Any?>>
  }
  ```
  Outbound internet sockets are denied by the worker sandbox; HTTP clients route to the bridge's local mock interceptor rules (`networkFixtures`).
- **Fixture File Format:** Stored in `src/debug/assets/render-fixtures/<persona>.json` (or `.sql` seed scripts for Room):
  ```json
  {
    "persona": "dense_edge",
    "is_sample_data": true,
    "seed": 42,
    "env": { "locale": "en-US", "timezone": "UTC", "clock_iso": "2026-01-15T09:30:00Z", "theme": "light", "font_scale": 1.0 },
    "tables": {
      "notes": [
        { "id": "note-001", "title": "Boundary sample title...", "updated_at_epoch_ms": 1768469400000, "sync_state": "CONFLICT" }
      ]
    }
  }
  ```
- **Isolation Guarantee:** Each `launch` / `reset` creates a fresh in-memory Room instance and fresh fake repository instances; mutating actions in one test never leak into the fixture JSON on disk or into subsequent sessions.

---

## 5. Screenshot + Semantic Tree Extraction

### 5.1 Single-Pass Render & Merged Semantic Walk

After advancing the main looper and Compose test clock (`mainClock.advanceTimeUntil(...)`, capped at a configurable idle budget e.g. 2,000 ms to prevent infinite animation hangs):
1. **Compose Walk:** Iterate `ComposeTestRule`'s `SemanticsOwner` roots (`useUnmergedTree = false` by default; `true` optional for debug) to collect `SemanticsNode` instances with `layoutInfo`, `config`, and `boundsInRoot`.
2. **View Hierarchy Merge:** Walk `WindowManagerGlobal` / `Activity`'s `ViewRootImpl` `View` tree for any classic Views (`EditText`, `RecyclerView`, `Toolbar`, `AndroidView` interop wrappers). Where an `AndroidComposeView` hosts Compose content, splice the Compose `SemanticsNode` subtree in place of the opaque `AndroidComposeView` leaf so there are no duplicate wrappers.

### 5.2 Canonical Node Schema, Stability, Pruning & Diffs

Consistent with `ARCHITECTURE.md` §4.2:

```json
{
  "rev_id": 4,
  "mode": "render",
  "screen_id": "note_list",
  "is_sample_data": true,
  "root": {
    "ref": "n_a19f02",
    "role": "list",
    "text": null,
    "desc": "Notes list",
    "resource_id": "notes_recycler",
    "bounds": [0, 168, 1080, 2160],
    "state": { "scrollable": true, "enabled": true },
    "children": [
      {
        "ref": "n_b44c11",
        "role": "textfield",
        "text": "[REDACTED]",
        "desc": "PIN entry",
        "resource_id": "pin_input",
        "bounds": [48, 220, 1032, 340],
        "state": { "editable": true, "focused": true, "password": true, "enabled": true },
        "children": []
      }
    ]
  }
}
```

- **Stable `ref` Generation:** `ref` is a short deterministic hash (`"n_" + sha1_6hex(path_or_testTag + resource_id + role + sibling_index)`) rather than an ephemeral array counter, keeping refs stable across minor sibling additions when `testTag` / `resource_id` is set.
- **Pruning & Token Economy:**
  - Drop nodes with zero area (`width <= 0 || height <= 0`), `invisibleToUser` / `View.GONE` / `View.INVISIBLE`, and layout-only containers (`Box`/`Column`/`FrameLayout`) that carry no text, desc, `resource_id`, or interactive/state flags—hoisting their children up.
  - Truncate excessively long `text` fields beyond a configurable limit (default 200 chars, returning `text_truncated: true`).
- **Diff vs Previous `rev_id`:** When `get_ui_tree(mode: "diff", since_rev: 3)` is called, the tree engine computes `{ base_rev, rev_id, added: [...], removed: ["n_..."], changed: [{ ref, patch }] }` using `ref` matching. If >60% of nodes changed or `screen_id` changed, it falls back automatically to `mode: "full"` with `diff_fallback_reason: "MAJOR_LAYOUT_CHANGE"`.
- **Password Redaction:** Any node with Compose `SemanticsProperties.Password` or View `InputType.TYPE_TEXT_VARIATION_PASSWORD` / `TYPE_NUMBER_VARIATION_PASSWORD` unconditionally emits `text: "[REDACTED]"` in trees, diffs, action echoes, and logs.

### 5.3 Screenshot Capture, Sizing & Coordinate Mapping

- **Same-Pass Capture:** When `screenshot` is called (or on `assert` failure), the worker reads the exact laid-out root view via Roborazzi/RNG (`captureRoboImage` / `View.draw(SkiaCanvas)`) at the configured density without re-creating the screen.
- **Formats & Sizing:** Defaults to WebP (lossy q=85 or lossless) or PNG; optional `max_width` downscaling and `crop: [x1, y1, x2, y2]` (or `node_ref` auto-crop using the node's `bounds`).
- **Coordinate Mapping:** Tree `bounds` are reported in **physical viewport pixels** `[left, top, right, bottom]` relative to the active window root `(0, 0)`, matching the screenshot bitmap pixel coordinates 1:1 (`px = round(dp * density)`). Window insets/status-bar chrome offsets are normalized to `(0, 0)` unless `include_system_bars: true` is requested.

### 5.4 Action Dispatch in Render Mode & Limits

- **Supported Actions (`act`):**
  - `tap` / `long_press`: Resolves `node_ref` or semantic selector (`id`, `text`, `desc`, `role`) to a `SemanticsNodeInteraction` (`performClick()` / `performTouchInput { longClick() }`) or View (`performClick()` / `MotionEvent` down+up at center bounds), then advances the looper.
  - `type` / `clear`: Calls `performTextReplacement` / `performTextInput` / `performTextClearance` on Compose editable nodes or `EditText.setText` + `TextWatcher` dispatch.
  - `scroll` / `swipe`: Calls `performScrollTo()` / `performScrollToIndex()` on `SemanticsActions.ScrollBy` or `performTouchInput { swipeUp() }`.
  - `back` / `keyevent`: Dispatches `OnBackPressedDispatcher` or `KeyEvent` to the Robolectric `Activity`.
- **Action Limits:** Software soft-keyboard (`IME`) height animations, system share sheets, permission dialogs outside the app process, and `WebView` internal DOM clicks do not execute authentically in `render` mode and return `ACTION_NOT_SUPPORTED_IN_RENDER`.

---

## 6. Agent API Mapping & Render Errors

### 6.1 Unified Tool Surface Mapping

| Unified Tool (`ARCHITECTURE.md`) | `render` Mode Behavior & Parameters |
| :--- | :--- |
| `capabilities` | Probes JRE, cached `android-all` / RNG / `layoutlib` jars, and reads `render-catalog.json`. Reports `selected_mode: "render"` and explicit `unsupported_in_selected_mode` list. |
| `start_session` | Spawns isolated worker JVM with viewport (`width_dp`, `height_dp`, `density_dpi`), `engine` (`"robolectric"` default or `"layoutlib"`), and egress policy. |
| `install_apk` | Registers debug classpath / APK path; verifies magic bytes/manifest and rejects missing debug symbols/registry honestly if APK-only cannot inflate screens. |
| `launch` | Renders a target screen directly (`screen_id`, `args`, `persona`, `theme`, `font_scale`, `locale`) or launches main `Activity` (`activity_name` / `deep_link`). |
| `get_ui_tree` | Returns canonical tree (`mode: "full" \| "diff"`, `max_depth`, `include_unmerged`). |
| `screenshot` | Captures on-demand WebP/PNG (`format`, `crop` or `node_ref`, `max_width`). |
| `act` | Dispatches semantic action (`tap`, `long_press`, `type`, `clear`, `scroll`, `swipe`, `back`). |
| `set_env` | Mutates `FakeClock`, `timezone`, `locale`, `theme` (`"light"\|"dark"`), `font_scale`, or `viewport` (`width_dp`, `height_dp`, `density_dpi`) and triggers recomposition. |
| `network_mock` | Installs route fixtures/faults on the worker's in-process HTTP interceptor / OkHttp mock bridge; non-matching external hosts fail closed. |
| `snapshot` / `reset` | `snapshot` saves in-memory Room dump + seed/env state marker; `reset` restores checkpoint or cleanly restarts sandbox (`scope: "screen"\|"session"`). |
| `assert` | Evaluates predicates (`node_exists`, `text_equals`, `is_checked`, `count_gte`, `no_text_clipping`) server-side inside the worker, returning pass/fail + optional failure screenshot. |
| `logs` | Streams captured JVM `println` / `ShadowLog` (`Log.d/w/e`) entries filtered by `tag` and `min_level`. |
| `stop_session` | Terminates worker JVM and deletes ephemeral session temp directory. |

### 6.2 Structured Error Codes

All failures follow `{ code, category, retryable, mode: "render", capability_gap, message, hint }`:

| `code` | `category` | `capability_gap` | Meaning & Agent Recovery Hint |
| :--- | :--- | :--- | :--- |
| `RENDER_NATIVE_SO_UNSUPPORTED` | `CAPABILITY` | `native_ndk_binaries` | App invoked JNI `System.loadLibrary` for an unavailable native `.so`. Escalate to `emulator` or `device`. |
| `RENDER_SHADOW_GAP` | `RUNTIME` | `framework_shadow_missing` | Android framework class/method lacks a Robolectric shadow on this SDK level. Try `layoutlib` lane for stateless preview or escalate to `emulator`. |
| `RENDER_INFINITE_ANIMATION_TIMEOUT` | `TIMING` | `null` | `mainClock.advanceTimeUntil` exceeded budget due to repeating animation/coroutine. Pass `pause_animations: true` or fixed clock step. |
| `REGISTRY_SCREEN_NOT_FOUND` | `INPUT` | `null` | Requested `screen_id` absent from `render-catalog.json`. Call `list_screens` or verify debug variant build. |
| `REGISTRY_ARGS_MISMATCH` | `INPUT` | `null` | Provided `args` failed `args_schema` validation; `hint` includes expected keys/types. |
| `RENDER_APK_ONLY_OPAQUE` | `CAPABILITY` | `source_classpath_required` | Release/R8-obfuscated APK without debug registry cannot be reliably instantiated in `render` mode. Provide debug classpath or use `emulator`/`device`. |
| `ACTION_NOT_SUPPORTED_IN_RENDER` | `CAPABILITY` | `system_ui_or_webview` | Target is a WebView DOM, system dialog, or IME action. Escalate to `emulator` or `device`. |

---

## 7. Honest Limitations & Escalation Rules

| Limitation Area | Honest Reality in `render` Mode | Escalation Target |
| :--- | :--- | :--- |
| **Native `.so` / NDK** | Host JVM cannot execute Android ARM/x86 Bionic `.so` binaries (crypto, SQLCipher NDK, image codecs, ML runtimes) unless a pure-JVM/host-compiled test stub exists. | `emulator` / `device` |
| **WebView / Chromium** | `ShadowWebView` does not run Blink/V8; HTML/JS flows, OAuth web logins, and rich web content cannot be tested. | `emulator` / `device` |
| **Binder & Multi-Process** | Cross-process AIDL, `ContentProvider` across packages, `WorkManager` OS job scheduling, and foreground services are single-process simulated or no-op. | `emulator` / `device` |
| **Hardware & OS Sensors** | Camera2/CameraX capture, BLE/NFC, fingerprint biometrics, GPS hardware, battery thermal states, and audio/video `MediaCodec` pipelines are absent or mocked. | `device` (or `emulator` for virtual GPS/camera) |
| **Animations & Wall-Clock Timing** | Compose test clock is discrete/controlled; real frame-pacing, jank/dropped-frame profiling, and 60/120 Hz Choreographer timing are not measurable. | `device` / `emulator` |
| **Fonts & Emoji** | Host OS/bundled `layoutlib` fallback fonts may differ from OEM Android `NotoColorEmoji` / vendor system fonts, causing subtle line-wrap diffs. | `device` |
| **GPU / Pixel Fidelity** | `Paparazzi` (`layoutlib` Skia) vs `Roborazzi` (RNG Skia) vs real Adreno/Mali GPU shaders differ in anti-aliasing, blur/RenderEffect, elevation shadows, and SurfaceView/TextureView composition. | `device` / `emulator` |
| **Robolectric Shadow Gaps** | Newly introduced Android API levels, Jetpack Biometric/Media3 internals, or OEM-specific framework extensions may throw `Unimplemented` / `NullPointerException`. | `emulator` / `device` |
| **APK-Only vs Source-Available** | Full registry + personas + Room seeding work cleanly when built from source (`debug` / `test` variant). Standalone release APKs (minified, no `RenderRegistry`) are severely limited. | `emulator` / `device` |
| **Build Variants & Flavors** | Product flavors or `release` builds with R8 shrinking strip `@RenderScreen` catalogs and fake DI bindings unless an explicit `render` / `debug` variant is compiled. | `emulator` / `device` (for release-build smoke tests) |

---

## 8. Generic Extraction Path (Offline-First Multi-Screen Compose App)

This section shows how any **generic offline-first, Room-backed, multi-screen Jetpack Compose Android app** adopts the render bridge **without modifying production behavior or shipping test code in release builds**. Example names (`FieldNotebook`, `NoteListScreen`, `NoteEditorScreen`, `SyncQueueScreen`) are invented neutral placeholders.

### 8.1 Step-by-Step Adoption

1. **Step 1 — Add Bridge Dependencies (Debug/Test Variants Only):**
   - In `app/build.gradle.kts`, add `debugImplementation(libs.agenticEmu.renderBridge)` and `kspDebug(libs.agenticEmu.renderProcessor)` (or `testImplementation` for pure unit-test execution).
   - Release builds receive zero dependency bytes and zero generated catalog classes.
2. **Step 2 — Expose Pure Screen Composables (Production-Clean Separation):**
   - Ensure each screen separates stateful DI/ViewModel wiring from a stateless/state-driven `@Composable` (e.g., `NoteListContent(uiState: NoteListUiState, onAction: (NoteListAction) -> Unit)`), or accepts a standard ViewModel interface backed by repositories. Production `NavHost` remains untouched.
3. **Step 3 — Register Screens in `src/debug/`:**
   - Create `src/debug/kotlin/.../render/AppRenderCatalog.kt` registering `note_list` (`NoteListScreen`), `note_editor` (`NoteEditorScreen`), and `sync_queue` (`SyncQueueScreen`) with `args_schema` and `supported_personas`.
4. **Step 4 — Add Personas & Deterministic Room/Fake Fixtures:**
   - Place synthetic JSON/SQLite fixtures under `src/debug/assets/render-fixtures/` (`empty_state.json`, `typical.json`, `dense_edge.json`, `large_text_rtl_dark.json`).
   - Provide a debug-only `RenderModule` that swaps wall-clock `Clock`, `WorkManager` sync triggers, and network clients for deterministic `RenderClock` + in-memory `Room` DB + mock HTTP bridge.
5. **Step 5 — Wire CI & Agent Loop:**
   - Add a CI step running `agentic-emu render-verify --catalog app/build/generated/render-catalog.json` on headless Linux containers (no KVM required), asserting tree invariants and capturing screenshots only on failures.
6. **Step 6 — Verify Release Isolation:**
   - Add a Gradle check ensuring `releaseRuntimeClasspath` contains no `agenticEmu` artifacts and `META-INF/services/...RenderCatalog` is absent from the release APK/AAB.

### 8.2 Effort Estimate & Risks (Targets)

| Step | Target Effort (Small/Medium App, 5–15 Screens) | Primary Risk & Mitigation |
| :--- | :--- | :--- |
| 1. Gradle debug/KSP wiring | 0.5 day | Robolectric/AGP version skew -> pin tested BOM versions in bridge plugin |
| 2. Decouple screen state / DI | 1–3 days (depends on existing architecture) | Screens tightly coupled to `Context`/singletons/Hilt -> inject repositories/clock via interfaces |
| 3. Register screens (`@RenderScreen`) | 0.5–1 day | Missing `testTag` / `contentDescription` on icon buttons -> add semantics during registration |
| 4. Persona fixtures & in-memory Room | 1–2 days | Room schema migrations or encrypted SQLite `.so` (e.g., SQLCipher) -> use unencrypted `SupportSQLiteOpenHelper` in `render` debug provider; escalate cipher tests to `emulator` |
| 5. CI / agent loop integration | 0.5 day | Flaky infinite shimmer/loading animations -> disable or advance deterministic test clock |
| 6. Release stripping verification | 0.25 day | Accidental `implementation` instead of `debugImplementation` -> automated APK dependency lint check |

---

## 9. Phased Implementation Plan & Acceptance Tests

| Phase | Deliverable Scope | Acceptance Tests (Definition of Done) |
| :--- | :--- | :--- |
| **Phase 0: Minimal Walking Slice** | `bridge-protocol` + `bridge-worker-robo` + `bridge-host-cli`. Boot 1 hardcoded Compose screen, 1 `typical` persona, extract full canonical `get_ui_tree`, capture 1 PNG/WebP via RNG. | 1. Cold worker start -> tree + screenshot completes in `< 3 s` (target) on headless Linux without `/dev/kvm`.<br>2. Password field emits `"[REDACTED]"` in tree JSON.<br>3. Screenshot pixel dimensions match root node `bounds` 1:1. |
| **Phase 1: Screen Registry & Env** | `RenderCatalog` + `@RenderScreen` KSP generator + `launch(screen_id, args)` + `set_env` (`theme`, `font_scale`, `locale`, `viewport`). | 1. `capabilities` lists registered screens from `render-catalog.json` without booting JVM.<br>2. Invalid `args` returns structured `REGISTRY_ARGS_MISMATCH`.<br>3. Switching `font_scale: 1.5` & `locale: "ar-EG"` updates bounds and layout direction (`RTL`).<br>4. Release APK build check confirms zero bridge classes packaged. |
| **Phase 2: Personas & Room Reset** | Fixture JSON loader, `RenderClock`, in-memory Room helper, `snapshot` / `reset`, deny-by-default outbound network mock. | 1. Launching `empty_state` vs `dense_edge` yields deterministic node counts across 5 repeated runs.<br>2. Mutating DB via UI then calling `reset` restores initial fixture state.<br>3. External HTTP call without mock rule fails deterministically with `NETWORK_EGRESS_BLOCKED`. |
| **Phase 3: Actions & Diffs** | `act` (`tap`, `type`, `clear`, `scroll`, `back`), stable `ref` hashing, structural `get_ui_tree(mode: "diff")`, server-side `assert`. | 1. Multi-step form flow (`tap` -> `type` -> `tap` submit) mutates state and emits `diff` smaller than `full` tree.<br>2. Failing `assert` returns structured error + failure-crop screenshot.<br>3. Clicking a `WebView` node returns `ACTION_NOT_SUPPORTED_IN_RENDER` with `emulator` escalation hint. |
| **Phase 4: Stateless `layoutlib` Lane + Hardening** | Optional `bridge-worker-layout` (`Paparazzi`) for stateless `@Preview` fallback, worker pool recycling, memory cap enforcement. | 1. Stateless `@Preview` renders in `layoutlib` lane while `capabilities` honestly reports `act` unsupported.<br>2. Worker RSS remains within `1.5 GB` budget across 50 sequential screen renders (session recycling verified). |

---

## 10. Open Questions Needing Owner Input

1. **Control-Plane Language & IPC:** Will `agentic-emu` core be written in **Go**, **Rust**, or **TypeScript/Node**? This dictates the exact host-side process supervisor and length-prefixed JSON-RPC / Unix socket client talking to the JVM worker.
2. **Minimum & Target Android SDK Support for `render`:** Which `compileSdk` / `targetSdk` levels (e.g., API 34–35) must `render-pack` pre-cache by default to keep download size within the `<= 180 MB` budget (`ARCHITECTURE.md` §8)?
3. **Roborazzi RNG Licensing & Binary Matrix:** Are there any platform constraints (Linux `x86_64` / `arm64`, macOS `arm64`, Windows `x86_64`) for bundling Robolectric Native Graphics host binaries inside `render-pack`?
4. **APK-Only Mode Priority:** Should Phase 0–3 target **source-available Gradle debug/test builds only**, deferring experimental `dex`/APK-only `render` support until after `emulator` mode lands?
5. **KSP vs Explicit Registration Default:** Should the team standardize on `@RenderScreen` (KSP) or pure explicit `RenderCatalog` interfaces first to avoid adding KSP build overhead to partner projects?
