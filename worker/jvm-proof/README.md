# JVM worker proof (M1 minus Robolectric) — 2026-12-15

Honest scope: proves a supervised JVM process speaking the exact
`src/render_bridge/protocol.py` framing (handshake, structured errors,
clean shutdown, stdout = frames only), plus a fixture lane
(2026-12-15): `load_fixture`/`render_screen` serve the transcribed
BASE dashboard tree (`fixtures/base/`) verbatim and `act` resolves a
test_tag/text selector against it with `executed:false`.
**No Robolectric, no Android, no app rendering.** Handshake reports
`robolectric_available:false`. Re-verified blockers + unblock paths:
`ROBOLECTRIC-ATTEMPT.md`.

Run: `source ~/workspace/toolchains/env.sh && python3 worker/jvm-proof/drive_proof.py`
Result 2026-12-15: `PASS handshake java=17.0.21.1 robolectric=false
cold_spawn_to_handshake=0.12s shutdown_rc=0` (incl. fixture
load/render/act asserts).

## Toolchain installed (this VM, no sudo, outside repo)

`~/workspace/toolchains/` (`env.sh` sets `JAVA_HOME`/`ANDROID_HOME`/`PATH`):

| Item | Version | Size |
| --- | --- | --- |
| Eclipse Temurin JDK | 17.0.21.1+2 (javac same) | 319 MB unpacked, 185 MB tarball |
| Android cmdline-tools | 12.0 (build 11076708, JDK17-compatible pin) | 147 MB |
| platform-tools (adb) | 37.0.3, adb 1.0.41 | 22 MB |
| platforms;android-34 | rev 3 (ext7_r03) | in SDK total |
| build-tools;34.0.0 | 34.0.0, aapt2 2.19-10229193 | in SDK total |
| `~/workspace/toolchains` total | incl. 332 MB+ downloads cache | 1.2 GB |

Host: Ubuntu 24.04 x86_64, 4 cores, 7.8 GiB RAM (only ~0.36–0.96 GiB
available during install — other agents resident), 143 GB disk free,
`/dev/kvm` absent (emulator mode impossible here, as before).

## Exact blocker for real Robolectric (M1–M3)

1. **JVM network egress**: this VM reaches the internet through an
   authenticated egress proxy. `curl` uses it via env; JVM tools do not.
   `sdkmanager` remote install/license fetch dies in proxy tunneling
   (`NoSuchElementException` at `HttpURLConnection.doTunneling0`).
   Workaround used: direct `curl` of Google zips + manual SDK layout
   (`sdkmanager --list_installed` then verifies all three packages).
   Gradle/Maven dependency resolution (Robolectric, android-all,
   Compose test) will hit the same wall unless proxy credentials are
   injected into the build JVM config — not done here (no secrets in
   files/args). On a normal user machine this blocker does not exist.
2. **RAM**: <1 GiB available vs Gradle daemon + Kotlin/AGP + Robolectric
   sandbox (spike plan budgets 350–700 MB heap/sandbox, worker ≤1.5 GB
   RSS). A Compose fixture build here risks OOM/swap thrash of the
   shared VM; not a bounded microtask.
3. No Gradle/Maven installed; fixture app + render bundle don't exist yet.

## Next bounded steps (in order)

1. Decide proxy injection for build JVMs on this VM, or run M1–M3 on a
   machine/CI with direct egress + ≥4 GiB free RAM.
2. Pin matrix (JDK 17 ✓, Robolectric, AGP, Compose, SDK 34 ✓) and record
   exact versions; Gradle wrapper in `fixtures/render-app/`.
3. Extend this worker: real JSON, Robolectric sandbox, handshake reports
   real Robolectric/SDK versions (M1), then fixture list screen (M2).
