# Robolectric attempt — 2026-12-15 (honest blockers, re-verified)

Goal: move M1 from "JVM process + framing" to real Robolectric rendering
(BASE fixture screen). **Not achieved. No Robolectric code ran.** What was
actually checked this sprint, with results:

| Check | Result |
| --- | --- |
| JDK / Android SDK | Temurin 17.0.21.1+2 + SDK 34 present (`~/workspace/toolchains/`, prior sprint) |
| Robolectric/Roborazzi jars on VM | **None.** No `~/.gradle` cache, no `~/.m2`, no robolectric jar under toolchains |
| BASE version pins | Robolectric **4.16.1**, Roborazzi **1.59.0** (`base-live/gradle/libs.versions.toml`) — use these, do not float |
| Maven Central egress via curl+proxy | **Works:** `curl -sI …/org/robolectric/robolectric/4.16.1/robolectric-4.16.1.pom` → `200 Connection Established` then `HTTP/1.1 200 OK` |
| JVM/Gradle egress | Still blocked as before: proxy is env-based for curl; JVM tools don't inherit it, and injecting proxy credentials into build files/args would put secrets in files/process lists — not done |
| RAM | 7.8 GiB total, **~0.25–0.6 GiB available** during sprint (other agents resident). Gradle daemon + AGP/Kotlin + Robolectric sandbox (350–700 MB heap/sandbox, worker budget ≤1.5 GB RSS) does not fit; launching it risks OOM of the shared VM |
| `/dev/kvm` | Absent (emulator mode impossible here; render mode doesn't need it) |

## What shipped instead (fixture lane)

- `fixtures/base/` — BASE dashboard tree transcribed from the v017
  Roborazzi screenshot (45 nodes, provenance + hashes in its README).
- Python contract: `test_tag` preserved in canonical tree + selector;
  `fixture_session()` act-by-selector (tab tap switches selection, type
  into chat input, structured selector errors) — `tests/test_base_fixture.py`.
- JVM worker: `load_fixture` / `render_screen` (verbatim fixture doc) /
  `act` (selector resolution, `executed:false`, `live_android:false`)
  over the real framing — `drive_proof.py` PASS.

None of this is Android execution. Handshake still reports
`robolectric_available:false`.

## Unblock paths for the real M1–M3 (pick one, owner/infra)

1. **RAM window + env-reading Gradle init script:** run when ≥4 GiB is
   free; an init script reads proxy host/port/credentials from
   environment variables at runtime (nothing secret written to repo
   files), then Gradle resolves Robolectric 4.16.1 + android-all.
   Measure cold-download bytes against the ≤180 MB render-pack budget.
2. **Curl-seeded cache:** pre-download the dependency closure with curl
   (egress proven above) into a content-addressed cache, build offline.
   Closure size unknown until resolved — that measurement is itself an
   M6 deliverable.
3. **CI/other machine** with direct egress + ≥4 GiB free RAM; bring back
   the render bundle + golden tree, compare against `fixtures/base/`
   (refs/tags/bounds will differ — fixture is approximate by design).
