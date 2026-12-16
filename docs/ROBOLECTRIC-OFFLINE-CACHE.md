# Robolectric 4.16.1 Offline Cache Plan (`AG-AM-03`)

**Status:** Plan only — **not yet executed.** No Robolectric, Roborazzi, Compose UI Test, or Gradle dependency closure exists on this VM (`robolectric_available: false`, `robolectric_pack: "not_probed"`).  
**Scope:** DevOps/packaging plan for Milestone **P1** (`docs/RENDER-SPIKE.md` §4) — `curl`-seeded offline Maven cache for Robolectric `4.16.1` + API 34 closure, exact artifact manifest generation, size/RAM gates, SHA-256 verification, zero spend.  
**Honesty rule:** `render` mode executes Android bytecode on a host JVM with framework shadows — **not real Android** (no ART, no Bionic/NDK `.so`, no Chromium `WebView`, no multi-process Binder). No live Android capability is claimed by this plan.

---

## 1. Verified Problem Statement & Constraints

Verified on this Linux VM (`docs/RENDER-SPIKE.md` §3, `worker/jvm-proof/ROBOLECTRIC-ATTEMPT.md`):

1. **JVM HTTPS proxy tunneling fails:** `curl` succeeds against Maven Central through env `HTTP_PROXY`/`HTTPS_PROXY` (`curl -sI https://repo1.maven.org/maven2/org/robolectric/robolectric/4.16.1/robolectric-4.16.1.pom` → `200 Connection Established`, `HTTP/1.1 200 OK`), whereas JVM `HttpURLConnection` (`sdkmanager`, Gradle, Maven, and Robolectric's runtime resolver) fails with `NoSuchElementException` at `HttpURLConnection.doTunneling0`.
2. **Missing build tools & caches:** Neither `gradle` nor `mvn` is installed; `~/.m2` and `~/.cache/agentic-emu` do not exist; `~/.gradle` holds only `gradle.properties`.
3. **Host RAM deficit:** `free -m` measured `7997 MiB` total with `569 MiB`–`787 MiB` available (shared multi-agent VM). Running Gradle/AGP + Robolectric `SandboxClassLoader` here risks OOM/swap thrash.
4. **No spend:** Zero paid registries, zero paid CI minutes, zero commercial artifacts, zero secret persistence on disk or CLI args. Only public Maven Central (`https://repo1.maven.org/maven2`) and Google Maven (`https://dl.google.com/dl/android/maven2`) are used.

---

## 2. Pinned Toolchain & Coordinate Roots (Do Not Float)

Aligned with `docs/RENDER-SPIKE.md` §2 and `fixtures/base/README.md`:

| Component | Pin | Source / Host Status |
| --- | --- | --- |
| **JDK** | Eclipse Temurin `17.0.21.1+2` | Installed at `~/workspace/toolchains/jdk17` (`185 MiB` tarball, `319 MiB` unpacked) |
| **Android SDK** | API `34` (`platforms;android-34` rev 3, `build-tools;34.0.0`) | Installed at `~/workspace/toolchains/android-sdk` (`446 MiB` total; `android.jar` `25.1 MiB`) |
| **Robolectric** | `org.robolectric:robolectric:4.16.1` | Not cached yet (seed root) |
| **Roborazzi (RNG capture)** | `io.github.takahirom.roborazzi:roborazzi:1.59.0` (+ `roborazzi-compose:1.59.0` for Compose fixture) | Not cached yet (seed root) |
| **Android runtime jar (API 34)** | `org.robolectric:android-all-instrumented:<exact-34-version>` | Derived from `4.16.1` `DefaultSdkProvider` / POM table — **never guessed from memory** |
| **RNG native runtime** | `org.robolectric:nativeruntime-dist-compat:<exact>` (and OS/arch classifier jars) | Derived from `robolectric-4.16.1` transitive POMs, filtered to host OS/arch |

> **Hard rule:** Exact transitive versions, classifiers, and `android-all-instrumented` API 34 coordinates must come from the §4 deterministic resolution step, never hand-typed from memory.

---

## 3. Cache Layout & Dual Offline Bypass

Both **build-time resolution** (Gradle) and **worker runtime resolution** (Robolectric `SandboxClassLoader` loading `android-all-instrumented` + `nativeruntime`) must work with zero JVM network access.

```text
~/.cache/agentic-emu/render/                 # Read-only to worker JVMs; outside git repo
  manifest.lock.json                         # Pinned coordinates, URLs, byte sizes, SHA-256s
  m2/                                        # Standard Maven2 repo layout (<groupPath>/<artifact>/<ver>/...)
    org/robolectric/robolectric/4.16.1/...
    org/robolectric/android-all-instrumented/...
    io/github/takahirom/roborazzi/...
    androidx/compose/...
  roborazzi-rng/                             # Optional extracted host-only native check area (if needed)
  .tmp/                                      # Staging area for atomic curl downloads (cleaned on exit)
```

### How Both JVMs Consume the Cache Offline
1. **Gradle build (`fixtures/render-app/`, `worker/jvm-render/`):**
   - Invoke with `--offline` and a local init script (`--init-script`) that sets `repositories { maven { url = uri(env["AMULATOR_M2_CACHE"]) } }` **only** (removing `mavenCentral()` and `google()`).
   - No `HttpURLConnection` egress happens; `gradle/verification-metadata.xml` enforces SHA-256 on every resolved module.
2. **Robolectric JVM worker (`worker/jvm-render/`):**
   - Spawn with `-Drobolectric.offline=true` and `-Drobolectric.dependency.dir=<cache>/m2-flat` (or pointing Robolectric's `DependencyResolver` to `<cache>/m2` via `robolectric.dependency.repo.url=file://<cache>/m2/` and `robolectric.dependency.repo.id=local-cache`).
   - Verify during P2 that `SandboxClassLoader` never attempts an outbound HTTP/HTTPS connection (enforced by worker network-egress deny policy per `docs/RENDER-SPIKE-PLAN.md` §8).

---

## 4. Exact Artifact List Method (Deterministic Closure, No Guessing)

A hand-written jar list will miss POM parents, BOM imports, `.module` (Gradle Module Metadata) variant artifacts, and OS-specific RNG natives. Use **one of two deterministic extraction methods** to emit `manifest.lock.json` before packaging:

### Method A — Authoritative Gradle Resolution Export (Preferred on `>= 4 GiB` RAM Host / CI)
1. On a host or CI runner passing the §7 RAM gate (`>= 4 GiB` available RAM) with direct egress (or runtime-only env proxy init script, never secrets on disk), resolve a minimal seed project pinning `robolectric:4.16.1`, `roborazzi:1.59.0`, `roborazzi-compose:1.59.0`, Compose UI Test, and `compileSdk 34`.
2. Run `./gradlew --write-verification-metadata sha256 resolveRenderClosure` using a tiny Gradle task that:
   - Forces resolution of `testRuntimeClasspath` plus Robolectric's API-34 `SdkConfig` runtime dependency (`android-all-instrumented` + `nativeruntime`).
   - Walks every `ResolvedArtifactResult` and its `.pom` / `.module` ancestry.
   - Records `{ coordinate, classifier, ext, repo_origin, rel_path, bytes, sha256 }` into `manifest.lock.json`.
3. Test offline immediately: copy `m2/` + `manifest.lock.json` to an offline directory, run `./gradlew --offline` with `maven { url = uri(...) }` only, and confirm zero network calls.

### Method B — Low-RAM `curl` + Python Stdlib POM/Module Walker (Proxy-Only Hosts)
When no `>= 4 GiB` host has direct JVM egress (e.g., proxy-only VM where `curl` works and JVM `HttpURLConnection` fails), split **discovery/seeding** from **execution**:
1. A Python 3 stdlib script (`< 64 MiB` RSS — safe even on this `569 MiB`-available VM) invokes `curl` via `argv[]` (inheriting env `HTTPS_PROXY` without reading or logging proxy credentials).
2. Starting from the §2 root coordinates, it fetches `.pom` and `.module` metadata in breadth-first order across `repo1.maven.org` and `dl.google.com/dl/android/maven2`:
   - Parses `<parent>`, `<properties>`, `<dependencyManagement>` (`scope=import` BOMs), `<dependencies>` (`compile`/`runtime` scopes only; skips `test`/`provided`/`optional`), and `<exclusions>`.
   - Parses `.module` JSON (`variants[].files[]`) to capture exact `.jar`/`.aar` filenames, OS/arch native classifiers, and published `sha256` digests.
   - Extracts Robolectric `4.16.1`'s exact API-34 `android-all-instrumented` coordinate directly from `robolectric-4.16.1` / `pluginapi` / `DefaultSdkProvider` metadata rather than hardcoding it.
3. Emits `manifest.lock.json` (sorted, deduplicated by Maven coordinate) and stops before downloading payloads if dry-run `--plan` is passed, reporting exact predicted download and unpacked bytes.

---

## 5. `curl` Seeding & Checksum Verification Pipeline

Once `manifest.lock.json` exists, any machine with `curl` access seeds `~/.cache/agentic-emu/render/m2/` deterministically:

1. **Fetch command rules:** `curl --fail --silent --show-error --location --retry 3 --retry-delay 2 --max-time 120` (no `-k` / `--insecure`, no credentials on command line or files).
2. **Download-time integrity:**
   - Write each payload (`.jar`, `.aar`, `.pom`, `.module`) to `<cache>/.tmp/<sha256>.part`.
   - Fetch `<url>.sha256` (or `<url>.sha1` if Maven Central lacks `.sha256` for an older transitive artifact) and compare against `manifest.lock.json`'s pinned `sha256`.
   - Reject HTTP error bodies disguised as artifacts (check non-HTML magic bytes: ZIP `PK\x03\x04` for `.jar`/`.aar`, XML/JSON prefix for `.pom`/`.module`) and verify byte length matches `manifest.lock.json`.
   - Move atomically via `os.replace()` into `<cache>/m2/<rel_path>`.
3. **Probe & runtime verification (`crates/core/src/probe.rs` & `src/capability_probe/probe.py`):**
   - Replace `"robolectric_pack": "not_probed"` with a manifest check against `~/.cache/agentic-emu/render/manifest.lock.json`.
   - Default probe checks file presence + exact byte length; full SHA-256 verification runs after seeding, on `--verify-cache`, and whenever manifest version changes.
   - Missing or hash-mismatched artifacts fail fast with structured error (`CAPABILITY_UNSUPPORTED` / `RENDER_CACHE_CORRUPT`), **never** falling back to unverified network fetches.
4. **Repo hygiene:** `.gitignore` already ignores `*.jar`, `*.aar`, `*.so`, `.gradle/`, and `dist/`. Commit **only** the text lockfile/verification metadata (`manifest.lock.json` / `gradle/verification-metadata.xml`), never cached jars or tarballs.

---

## 6. Size Budget & `size_ram_gate.py` Enforcement

Targets from `docs/ARCHITECTURE.md` §8 and measurements from `docs/RENDER-SPIKE.md` §6:

| Component | Budget Download | Budget Unpacked | Measured / Status |
| --- | --- | --- | --- |
| **Core CLI + MCP (`amulator-mcp`)** | `<= 35 MiB` | `<= 90 MiB` | Linux binary `643,728 B`, `10.5 MiB` idle RSS (GUI unmeasured) |
| **Temurin JDK 17 (`17.0.21.1+2`)** | `0 MiB` (host JDK) | `319 MiB` (on VM) | `185 MiB` tarball (`temurin17.tar.gz`) — **exceeds render-pack alone** |
| **Android SDK 34 (`cmdline`+`platform-tools`+`34`)** | `—` | `446 MiB` (on VM) | `android.jar` = `25.1 MiB` (`26,361,808 B`) |
| **`render` mode pack (Robolectric + API 34 + RNG)** | **`<= 180 MiB`** (`~80 MiB` jars w/ host JRE) | **`<= 450 MiB`** | **Not measured** (pending P1 closure run) |

### Budget Protection Rules (No Silent Overruns)
1. **Do NOT bundle full JDK 17 inside `render-pack`:** Temurin 17 alone (`185 MiB` compressed / `319 MiB` unpacked) breaks the `<= 180 MiB` download cap before adding a single Robolectric jar. Require host JDK 17+ (`JAVA_HOME` probe) for P1–P5; only evaluate a stripped `jlink` JRE later if measured `<=(180 MiB - closure_archive_mib)`.
2. **Single SDK level in default closure:** Pre-cache **API 34 only** in the default `render` pack (`android-all-instrumented` for API 34). Additional API levels remain lazy per-SDK downloads into `~/.cache/agentic-emu/render/`.
3. **Host-filtered RNG natives:** Filter `nativeruntime` native artifacts in `manifest.lock.json` by target `(os, arch)` (e.g. Linux `x86_64` only on Linux `x86_64` runners) rather than shipping Windows/macOS/Linux natives together.
4. **Automated gate (`scripts/size_ram_gate.py`):**
   - Measure compressed pack tarball (`render-pack-*.tar.zst` or `.tar.gz`) with `--max-download-mib 180` and unpacked `~/.cache/agentic-emu/render/` directory with `--max-unpacked-mib 450`.
   - Over-budget exits `1` (owner decision required — **never** relabel or split silently to pass).

---

## 7. RAM Gate (Pre-Flight Enforcement)

Measured baseline on this VM (`free -m`): `7997 MiB` total, `569 MiB`–`787 MiB` available; `WorkerProof` (`-Xmx256m`) took `43,848 KiB` (`42.8 MiB`) `VmRSS`/`VmHWM`. Real Gradle/Kotlin/AGP + Robolectric `SandboxClassLoader` needs far more headroom:

| Phase | Required `MemAvailable` | Memory Cap / Flag | Behavior When Below Gate |
| --- | --- | --- | --- |
| **1. `curl` seed & SHA-256 verify** | `>= 128 MiB` | Python stdlib + `curl` (`< 64 MiB` RSS) | Safe on current VM (`569 MiB` avail); abort if `< 128 MiB` |
| **2. Offline Gradle build / Method A lock** | **`>= 4096 MiB` (`4 GiB`)** | `--no-daemon -Dorg.gradle.jvmargs="-Xmx1024m -XX:MaxMetaspaceSize=384m"` | **Refuse launch** (`exit 2`, `INSUFFICIENT_RAM`); run on CI or freed host |
| **3. `render` JVM worker (`render` session)** | **`>= 1024 MiB` (`1 GiB`)** per worker | `-Xmx512m` (cap `-Xmx700m`), pool `min(2, floor(free_ram_mb / 1024))`, `VmHWM <= 1536 MiB` | **Refuse spawn** with structured `CAPABILITY_UNSUPPORTED` / low-RAM hint; never OOM |

- On Linux, read `MemAvailable:` from `/proc/meminfo` (not `MemFree:`, which ignores reclaimable cache).
- On macOS/Windows, probe available memory via OS APIs; if unmeasurable on a platform, report `RAM NOT MEASURED` and require `--allow-unmeasured-ram` only in explicit dev diagnostics (never silent pass in CI, matching `scripts/size_ram_gate.py`).

---

## 8. P1 Execution Sequence & Acceptance Checklist

1. **Generate `manifest.lock.json`** using Method A (CI / `>= 4 GiB` host) or Method B (`curl` + Python POM/module walker on this VM).
2. **Seed cache via `curl`** into `~/.cache/agentic-emu/render/m2/` with SHA-256 + magic-byte verification.
3. **Run size gate** (`python3 scripts/size_ram_gate.py --max-download-mib 180 --max-unpacked-mib 450 <pack-archive> ~/.cache/agentic-emu/render/m2`).
4. **Run offline build proof** (when `MemAvailable >= 4096 MiB`, or in manual CI job): Gradle `--offline` + `-Drobolectric.offline=true`, verifying zero outbound network attempts.
5. **Record measured numbers** (artifact count, exact `android-all-instrumented` API 34 coordinate, compressed MiB, unpacked MiB, peak Gradle/worker `VmHWM`) in `docs/RENDER-SPIKE.md` before marking P1 done.
