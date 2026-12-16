# Render Spike Decision & Proof Plan (`AG-AM-01`)

**Date:** 2026-12-16  
**Scope:** Non-design technical decision for Amulator `render` mode (`worker/jvm-proof/` + `src/render_bridge/` + `crates/core/src/render/`).  
**Status:** Framing/fixture proof **PASS** (`robolectric_available: false`); real Robolectric execution **BLOCKED** on this VM (exact evidence in §3). Supersedes open decision items in `docs/RENDER-SPIKE-PLAN.md`.

---

## 1. Inspection Summary (What Exists Today)

| Surface | Path(s) | Verified State |
| --- | --- | --- |
| JVM framing + fixture proof | `worker/jvm-proof/{WorkerProof.java,drive_proof.py,README.md,ROBOLECTRIC-ATTEMPT.md}` | Supervised Java 17 process (`-Xmx256m`) speaking 4-byte BE length + UTF-8 JSON (`stdout` = frames only, `stderr` = logs). Implements `handshake`, `load_fixture`, `render_screen`, `act` (regex selector resolve, `executed: false`), `shutdown`. **No Robolectric, no Android, regex JSON parser only.** |
| Python bridge contract | `src/render_bridge/{protocol,intake,tree,selector,session,fixture,screenshot,spike}.py` | Reference stdlib contract (78 tests pass): 16 MiB frame codec + 13 `WORKER_METHODS`, zip/APK/AAB magic + traversal + bare-APK rejection (`RENDER_APK_ONLY_OPAQUE`), canonical tree normalization (`n_<6hex>` refs, pruning, `[REDACTED]` passwords, 200-char truncation), selector resolution, `diff_trees`, checkpoint `snapshot`/`reset` semantics, 1:1 PNG stub. |
| Rust render fixture MVP | `crates/core/src/render/{mod,session,observe,tree,selector,png,deflate}.rs`, `fixtures/render-app/render-fixture.json`, `fixtures/base/dashboard.tree.json` | 7 of 11 MCP tools (`install`, `launch`, `tree`, `act`, `screenshot`, `logs`, `assert`) running in-process over declarative JSON fixtures (`not_real_android: true`, `robolectric: false`). Bare APK/AAB rejected (`CAPABILITY_UNSUPPORTED`); `network`/`env`/`snapshot`/`reset` unimplemented. |

---

## 2. Decision: Robolectric / JVM Proof Route

**Decision:** Adopt **Option A — Supervised External JVM Sidecar running Robolectric `4.16.1` + Compose UI Test + Roborazzi `1.59.0` (RNG `@GraphicsMode(NATIVE)`), fed by a source-available debug/test Render Bundle (`load_bundle`), while keeping canonical tree normalization, selector resolution, and diffing inside Rust `crates/core`.**

### Rationale vs Alternatives
1. **Robolectric + RNG over Paparazzi (`layoutlib`) as primary:** Amulator requires an interactive loop (`launch` → `tree` → `act` → `tree(diff)` → `assert` → `reset`). Paparazzi is single-shot stateless composable rendering with no `Activity` lifecycle, `NavController`, Room/SQLite execution, or multi-step `act` mutation. Paparazzi remains a strictly secondary fallback (`engine: "layoutlib"`) for stateless previews if Robolectric shadow gaps block a screen, with `capabilities` reporting `interactive_actions: false`.
2. **External JVM sidecar over in-process JNI:** Matches ADR-001 process isolation (`ARCHITECTURE.md` §6): untrusted app bytecode never executes inside `amulator-mcp` or the Tauri shell; `-Xmx` and RSS caps are OS-enforced; `clean_boot` reset and leaked static/Hilt/SQLite state are cured cleanly via process kill-tree (`G4`) + respawn; app `println` is trapped on `stderr` so `stdout` stays pure for length-prefixed RPC frames.
3. **Source/test render bundle (`load_bundle`) over bare APK/DEX (`dex2jar` / `ApkLoader`):** Robolectric runs JVM bytecode on a unit-test classpath with merged manifest and compiled resources. Bare APKs ship Dalvik `classes.dex` (often R8-minified, binary `resources.arsc`, no test registry); DEX-to-JAR conversion is lossy and non-deterministic. `intake.py` and `crates/core/src/render/mod.rs` therefore continue rejecting bare APKs/AABs honestly (`RENDER_APK_ONLY_OPAQUE` / `CAPABILITY_UNSUPPORTED`) for escalation to `emulator`/`device`.
4. **Rust core owns canonicalization (`tree` / `selector` / `diff`):** The JVM worker emits raw Compose `SemanticsOwner` + `Activity` decor-view nodes; Rust core performs pruning, password redaction, `n_<6hex>` ref assignment, and `TreeDiff` computation so `render`, `emulator`, and `device` share one tested contract.
5. **Pinned toolchain matrix:** Temurin JDK `17.0.21.1+2`, Android SDK `34` (`platforms;android-34` rev 3, `build-tools;34.0.0`), Robolectric `4.16.1`, Roborazzi `1.59.0` (matching verified pins in `fixtures/base/README.md`). Do not float versions during the spike.
6. **Dependency resolution unblock route:** Resolve dependencies on a machine/CI runner with direct Maven/Google egress and `>= 4 GiB` available RAM (or seed an offline Maven repo via `curl` + runtime env-injected Gradle proxy init script, never committing credentials), then package the measured closure for offline worker runs.

---

## 3. Minimal Proof Run & Exact Blocker Evidence (Verified 2026-12-16)

### What Ran and Passed on This VM
- **JVM worker framing + fixture proof** (`source ~/workspace/toolchains/env.sh && python3 worker/jvm-proof/drive_proof.py`):
  - `PASS handshake java=17.0.21.1 robolectric=false cold_spawn_to_handshake=0.11s shutdown_rc=0`
- **JVM worker RSS + latency probe** (`WorkerProof` with `-Xmx256m`, `handshake` → `load_fixture` `fixtures/base/dashboard.tree.json` → `render_screen` → `act` → `shutdown`):
  - `hs_s=0.096`, `VmRSS: 43848 kB` (~`42.8 MiB`), `VmHWM: 43848 kB`, `rc=0`.
- **Workspace suites:** `python3 -m unittest discover -s tests -q` → **78 passed** (`0.984s`); `cargo test --workspace -q` → **15 passed** (`crates/core`: 10, `crates/cli`: 1, `crates/mcp`: 4).

### Exact Blockers Preventing Real Robolectric Execution Here
1. **No Robolectric / Roborazzi / Gradle / Maven artifacts on VM:** `which gradle mvn` returned nothing; `~/.m2` and `~/.cache/agentic-emu` do not exist; `~/.gradle` contains only `gradle.properties` (no dependency cache).
2. **JVM HTTPS proxy tunneling failure (`sdkmanager` proof):** `HTTP_PROXY`/`HTTPS_PROXY` are set for `curl`, and `curl -sI https://repo1.maven.org/maven2/org/robolectric/robolectric/4.16.1/robolectric-4.16.1.pom` succeeded (`HTTP/1.1 200 Connection Established`, `HTTP/1.1 200 OK`). However, JVM `HttpURLConnection` fails against the authenticated egress proxy — verified live via `sdkmanager --list --verbose`:
   - `Exception in thread "main" java.util.NoSuchElementException at java.base/java.util.StringTokenizer.nextToken(StringTokenizer.java:347) at java.base/sun.net.www.protocol.http.HttpURLConnection.doTunneling0(HttpURLConnection.java:2277)`
   Gradle/Maven JVMs hit this same barrier unless credentials are supplied via runtime-only env init script (no secrets on disk) or dependencies are pre-cached via `curl`.
3. **Available RAM deficit (`787 MiB` available):** `free -m` at check time showed `Mem: 7997 total, 7209 used, 159 free, 787 available` (swap `728 MiB` free of `1023 MiB`). Running Gradle daemon + Kotlin/AGP compiler + Robolectric `SandboxClassLoader` (350–700 MiB heap/sandbox, <= 1.5 GiB worker RSS) risks OOM/swap thrash on this shared host.
4. **Hardware virtualization absent:** `/dev/kvm` does not exist (`emulator` mode impossible here; `render` mode does not require KVM).

---

## 4. Proof Plan (Milestones P0–P5)

| Step | Scope | Acceptance / Go-No-Go Gate |
| --- | --- | --- |
| **P0 (Done)** | Framing (`protocol.py`), Python contract (`render_bridge`), Rust fixture MVP (`crates/core/src/render/`), `WorkerProof` fixture lane. | 78 Python + 15 Cargo tests green; `drive_proof.py` `0.11s` handshake, `42.8 MiB` RSS, `robolectric=false`. |
| **P1 (Unblock & Cache Closure)** | On `>= 4 GiB` free-RAM host (or `curl`-seeded offline repo), resolve pinned Gradle closure: Robolectric `4.16.1`, `android-all-instrumented` (API 34), Compose UI Test, Roborazzi `1.59.0`. | Cold download bytes and unpacked repo bytes measured against `<= 180 MiB` / `<= 450 MiB` budget; offline build succeeds with network disabled. |
| **P2 (Real JVM Worker Boot)** | Replace regex parser in new `worker/jvm-render/` with JSON parser + Robolectric `SandboxClassLoader` bootstrap + `handshake` reporting real JDK/Robolectric/SDK versions and `graphics_mode`. | Cold start→handshake timed; app `println` stays on `stderr`; `stdout` = valid frames only; Rust supervisor kill-tree (`G4`) leaves zero orphan `java` processes. |
| **P3 (Render Bundle & Tree)** | Minimal Compose + View fixture app in `fixtures/render-app/` emitting `render-bundle` (`bundle.json` + classpath + merged manifest/resources + `render-catalog.json`); worker walks `SemanticsOwner` + `ViewRootImpl`. | 5 consecutive renders emit identical canonical Rust-normalized tree; password node emits `[REDACTED]`; cold/warm render latency measured (targets `<3s` / `<500ms`). |
| **P4 (`act`, `diff`, RNG PNG, `reset`)** | `act` (`tap`, `type`, `clear`, `scroll`) mutates Compose/View state; Roborazzi/RNG captures 1:1 PNG; `snapshot`/`reset` restores Room/fake/route state or recycles worker (`clean_boot`). | `act` diff smaller than full tree; password echo redacted; PNG width×height equals root bounds 1:1 with matching SHA-256; `clean_boot` increments PID/generation. |
| **P5 (Soak & Honesty Gate)** | 50 sequential renders + negative tests (native `.so`, `WebView`, external socket egress, shadow gap). | Peak `VmHWM` `<= 1.5 GiB` with no unbounded leak; negative cases return `RENDER_NATIVE_SO_UNSUPPORTED`, `ACTION_NOT_SUPPORTED_IN_RENDER`, `RENDER_SHADOW_GAP` cleanly. |

**No-Go Rule:** If P2–P4 fail within a 5-day unblocked timebox, stop extending Robolectric silently and ask the owner to choose between (a) `layoutlib`/Paparazzi stateless-only fallback (`act` marked unsupported) or (b) dropping `render` mode and focusing exclusively on `emulator`/`device`.

---

## 5. Honest Limits (`render` Mode Is Not Real Android)

- **Host JVM + shadows, not Android OS:** Executes Java/Kotlin bytecode against Robolectric framework shadows — **no** ART runtime, **no** Linux kernel, **no** Bionic libc, **no** multi-process Binder IPC.
- **Native `.so` / NDK unsupported:** Bionic ARM/x86 `.so` libraries (SQLCipher NDK, custom codecs, Rust/C++ JNI, ML runtimes) cannot run (`RENDER_NATIVE_SO_UNSUPPORTED`); must escalate to `emulator`/`device`.
- **No real Chromium `WebView`:** `ShadowWebView` does not execute Blink/V8; OAuth web flows and DOM interactions fail (`ACTION_NOT_SUPPORTED_IN_RENDER`).
- **No system UI, IME, or hardware HALs:** Soft keyboard animations, system permission/share sheets, camera, BLE, biometrics, Play Services, and Widevine DRM do not execute authentically.
- **Screenshot & font divergence:** RNG Skia software rendering approximates layout/draw (`mode_fidelity` downgraded if legacy canvas is used), not Adreno/Mali GPU shaders; host/bundled fonts and emoji can differ from OEM devices.
- **No bare APK/AAB execution:** Bare APK/AAB inputs are inspect-only and fail fast (`RENDER_APK_ONLY_OPAQUE` / `CAPABILITY_UNSUPPORTED`); `render` requires a source-built debug/test render bundle.
- **Snapshots are checkpoints, not heap dumps:** `snapshot`/`reset` checkpoints fixture/DB/route/env state (`snapshot_scope: "jvm_memory"`), not arbitrary JVM heap; `clean_boot` recycles the worker process.

---

## 6. RAM & Size Budget (Measured vs `ARCHITECTURE.md` §8 Targets)

| Component | Target Download | Target Unpacked | Target RAM | Measured Today (2026-12-16 / `TAURI-SPIKE.md`) |
| --- | --- | --- | --- | --- |
| **Core CLI + MCP (`amulator-mcp`)** | `<= 35 MiB` | `<= 90 MiB` | `<= 120 MiB` | `643,728 B` Linux binary; `10.5 MiB` idle RSS (GUI unmeasured) |
| **JVM Framing Proof (`WorkerProof`, `-Xmx256m`)** | — | — | — | `43,848 KiB` (`42.8 MiB`) `VmRSS`/`VmHWM`; `0.096–0.11s` handshake |
| **JDK 17 (`Temurin 17.0.21.1+2`)** | `0 MiB` if host preinstalled | — | — | `185 MiB` tarball (`downloads/temurin17.tar.gz`), `319 MiB` unpacked |
| **Android SDK 34 (`cmdline` + `platform-tools` + `34`)** | — | — | — | `446 MiB` total (`android.jar` = `25.1 MiB` / `26,361,808 B`) |
| **Full `render` Mode Pack (Robolectric + `android-all` + RNG)** | `<= 180 MiB` (`~80 MiB` jars w/ host JRE) | `<= 450 MiB` | `512 MiB – 1.5 GiB` (`350–700 MiB` heap) | **Not measured** (blocked on Gradle/Maven closure download) |

**Budget Rules:**
- **Pool cap:** `min(2, floor(free_ram_mb / 1024))`. If available RAM is `< 1 GiB` (like `787 MiB` on this VM), refuse spawning a real Robolectric worker rather than OOMing.
- **Packaging gate:** Because Temurin JDK 17 alone is `185 MiB` compressed (`319 MiB` unpacked), `render-pack` will exceed the `<= 180 MiB` compressed download target if it bundles a full JDK. P1/P5 must measure the minimal `jlink` JRE + `android-all` + RNG closure to decide between probing host JDK 17+ vs lazy per-SDK artifact downloads into `~/.cache/agentic-emu/render/`.

---

## 7. Exact Next Steps File List

### Existing Files to Extend
- `src/render_bridge/protocol.py` — lock `handshake` fields (`robolectric_version`, `sdk_levels`, `graphics_mode`, `render_pack_ready`) and `load_bundle` params.
- `crates/core/src/probe.rs` & `src/capability_probe/probe.py` — probe `~/.cache/agentic-emu/render/` and Robolectric pack integrity instead of reporting `"robolectric_pack": "not_probed"`.
- `crates/core/src/render/mod.rs` & `crates/core/src/render/session.rs` — add `load_bundle` routing to the JVM worker supervisor while keeping JSON fixtures strictly labelled `is_sample_data: true`.
- `tests/test_render_contract.py` & `crates/mcp/tests/render_mvp.rs` — add supervisor framing, `kill-tree` orphan check, and `load_bundle` vs bare-APK honesty tests.
- `CONTEXT.md` — update status and map as P1–P5 milestones land.

### New Files to Create (Upon Unblock)
- `crates/core/src/render/worker.rs` — Rust sidecar supervisor (argv-only `java` spawn, 4-byte BE length-prefixed JSON-RPC client, bounded `stderr` ring buffer, per-call timeout, Unix/Windows kill-tree).
- `fixtures/render-app/settings.gradle.kts`, `fixtures/render-app/build.gradle.kts`, `fixtures/render-app/gradle/libs.versions.toml`, `fixtures/render-app/src/{main,debug}/...` — minimal Compose + classic `View` fixture app exporting a `render-bundle` (`bundle.json` + `render-catalog.json`).
- `worker/jvm-render/build.gradle.kts` & `worker/jvm-render/src/main/java/...` — production-grade successor to `worker/jvm-proof/WorkerProof.java` (real JSON parser, Robolectric `4.16.1` `SandboxClassLoader`, Compose `SemanticsOwner` + View walker, `act`, Roborazzi `1.59.0` RNG capture, Room/checkpoint reset).
