# Agentic Emulator Architecture

**Status:** Architectural Specification (v0.1)  
**Source Inputs:** [CONCEPT.md](../CONCEPT.md), [ui/CRITIQUE.md](../ui/CRITIQUE.md)

Agentic Emulator is an Android testing runtime built **for AI agents first**, with a minimal secondary UI for humans. Instead of streaming raw video frames to multimodal models on every step, it exposes a structured MCP / RPC control plane centered on **semantic UI trees, state diffs, deterministic assertions, and on-demand screenshots**.

---

## 1. Design Principles

1. **Token Economy First:** Default observations return compact semantic UI trees and incremental diffs (`added` / `removed` / `changed` nodes). Screenshots are captured only on explicit request or assertion failure.
2. **Unified Agent Contract Across Backends:** Agents interact with one consistent tool surface (`install_apk`, `launch`, `get_ui_tree`, `act`, `screenshot`, `logs`, `network_mock`, `set_env`, `snapshot`, `reset`, `assert`) regardless of the active execution mode.
3. **Honest Capability Reporting:** Every session begins with a probed capability manifest. Unsupported actions (e.g., VM snapshots on a physical USB phone, or hardware SurfaceFlinger video in `render` mode) fail fast with structured error codes rather than silent degradation.
4. **Modular Size & Low-End Accessibility:** Keep the core agent daemon and `render` fallback small enough for low-spec laptops and CI runners; fetch heavy Android system images and hypervisor payloads only when `emulator` mode is selected.
5. **Minimal Human UI:** Humans are secondary observers/operators. The companion UI uses a Material You shell by default with a toggleable Dark Developer panel for inspecting live semantic trees, MCP traffic, token counters, and logs (with Windows Fluent tokens planned as a theme variant).

---

## 2. High-Level System Architecture

```text
+-----------------------------------------------------------------------+
|                       AI Agent / Test Runner                          |
|                 (MCP Client / CLI / HTTP-JSON SDK)                    |
+-----------------------------------+-----------------------------------+
                                    | MCP / JSON-RPC (stdio or localhost)
                                    v
+-----------------------------------------------------------------------+
|                      Agentic Control Plane                            |
|  +------------------+  +------------------+  +---------------------+  |
|  | Capability Probe |  | Session & State  |  | Semantic Tree &     |  |
|  | & Mode Selector  |  | Machine (Reset)  |  | Diff Engine         |  |
|  +------------------+  +------------------+  +---------------------+  |
|  +------------------+  +------------------+  +---------------------+  |
|  | Action Router    |  | Assertion &      |  | Env & Network Mock  |  |
|  | (Semantic->Coord)|  | Structured Error |  | Controller (Proxy)  |  |
|  +------------------+  +------------------+  +---------------------+  |
+----+-----------------------+-----------------------+------------------+
     |                       |                       |
     v                       v                       v
+------------+        +--------------+        +--------------+
| Driver:    |        | Driver:      |        | Driver:      |
| render     |        | emulator     |        | device       |
| (JVM /     |        | (QEMU/crosvm |        | (ADB over    |
| Robolectric|        | + AOSP Image)|        | USB / TCP)   |
+------------+        +--------------+        +--------------+
                             ^
                             | Telemetry / Control (Read-Only + Override)
                      +------+------+
                      | Minimal UI  |
                      | (Material   |
                      | You + Dev)  |
                      +-------------+
```

---

## 3. Execution Modes (`render`, `emulator`, `device`)

The runtime operates in one of three explicit modes selected automatically by host capability detection or pinned by the caller (`--mode render|emulator|device`).

### 3.1 `render` Mode (Robolectric Fallback)
- **Backing Engine:** In-process or worker-isolated JVM running Android framework shadows via Robolectric plus an offscreen software rasterizer/layout pass when a visual snapshot is requested.
- **When Used:** Hosts without hardware virtualization (nested containers, restricted CI runners, low-RAM laptops) or fast unit/agent-loop iterations where sub-second boot and reset are prioritized over full OS fidelity.
- **Capabilities:**
  - Rapid APK/classloading startup (milliseconds to low seconds).
  - Full Android View / Compose semantic node extraction via JVM inspection.
  - Deterministic clock, locale, and location overrides via framework shadows.
  - In-memory state reset between test runs.
- **Trade-offs:** Runs on host JVM (ART/Bionic/Binder/native `.so` HALs are not executed natively).

### 3.2 `emulator` Mode (Virtualization + Reused AOSP Image)
- **Backing Engine:** Reused upstream Android system image booted under **crosvm** (Linux/ChromeOS KVM) or **QEMU** (Linux KVM, Windows WHPX, macOS HVF) with an injected lightweight on-device agent bridge (`accessibility` + `instrumentation` / `uiautomator` + ADB).
- **When Used:** Hosts with verified hardware virtualization (`/dev/kvm`, `WHPX`, `HVF`) requiring real ART execution, native JNI/NDK libraries, multi-process Binder IPC, WebView, and OS-level lifecycle behavior.
- **Capabilities:**
  - True Android user-space and kernel execution.
  - Fast copy-on-write disk/RAM snapshots (`snapshot` / `reset`) via hypervisor snapshot primitives.
  - Virtualized network routing through the host mock proxy, virtual GPS/time injection, and headless GPU/SwiftShader rendering.
- **Trade-offs:** Larger disk footprint (system image + hypervisor) and higher RAM requirement (typically 2–4 GB per instance).

### 3.3 `device` Mode (Real Device over ADB)
- **Backing Engine:** Physical Android device connected via USB or authenticated ADB over TCP/TLS, paired with the same lightweight on-device accessibility/semantic helper APK.
- **When Used:** Hardware-specific validation (real camera, sensors, vendor GPU drivers, thermal/battery characteristics, Play Services/DRM) or when a developer already has a phone tethered.
- **Capabilities:**
  - Real hardware and vendor ROM behavior.
  - Semantic tree extraction, semantic tap/type/swipe, logcat streaming, and on-demand screenshots via `screencap`.
  - Reverse port forwarding (`adb reverse`) for local network mocking on test endpoints.
- **Trade-offs:** No hypervisor-level VM snapshots; reset is limited to `pm clear` / app-data restore rather than full OS rollback. System clock and privileged mocks are restricted without root.

### 3.4 Mode Comparison Matrix

| Feature | `render` | `emulator` | `device` |
| :--- | :--- | :--- | :--- |
| **Hardware Virt Required** | No | Yes (KVM / WHPX / HVF) | No (USB/ADB device) |
| **Boot / Ready Latency** | < 2 s | 5–20 s (cold) / < 2 s (snapshot) | Immediate (if unlocked) |
| **Semantic UI Tree & Diffs** | Full (JVM hierarchy) | Full (Accessibility/UIAutomator) | Full (Accessibility/UIAutomator) |
| **On-Demand Screenshot** | Software layout render | Framebuffer / SwiftShader / GPU | `screencap` over ADB |
| **Snapshot / Reset** | JVM memory state reset | Full VM disk + RAM snapshot | App data clear (`pm clear`) only |
| **Network Mock** | HTTP client/shadow intercept | Host proxy + virtio-net route | `adb reverse` + app/proxy config |
| **Time / Location Mock** | Framework shadows | QEMU/crosvm RTC + mock GPS | Mock location app (if permitted); no system clock set without root |
| **Native NDK / WebView / Binder** | No / Mocked | Yes | Yes |

---

## 4. Core Components

### 4.1 Agent API & MCP Server
Exposes tools over MCP (stdio for local agent clients; authenticated localhost HTTP/SSE or Unix domain socket for multi-step runners):
- **Lifecycle:** `capabilities`, `start_session`, `install_apk`, `launch`, `snapshot`, `reset`, `stop_session`
- **Observation (Token-Friendly):** `get_ui_tree` (supports `mode: "full" | "diff"`, depth/visibility pruning, and stable synthetic node IDs), `screenshot` (on-demand PNG/WebP with optional bounding-box crop), `logs` (structured `logcat` / JVM filter by tag, severity, and cursor)
- **Interaction:** `act` (`tap`, `long_press`, `type`, `clear`, `swipe`, `back`, `keyevent`) targeting semantic selectors (`id`, `text`, `content_desc`, `role`, `node_ref`) rather than brittle raw coordinates
- **Environment & Assertions:** `network_mock` (route rules, latency, status, fixture body), `set_env` (time, timezone, locale, geolocation), `assert` (declarative predicates evaluated server-side to avoid round-trip token waste)
- **Structured Errors:** Every failure returns `{ code, category, retryable, mode, capability_gap, message, hint }` so agents can recover deterministically.

### 4.2 Semantic Tree & Diff Engine
- Normalizes platform-specific trees (Robolectric `ShadowView` / Compose `SemanticsNode` and Android `AccessibilityNodeInfo`) into a compact canonical schema (`ref`, `role`, `text`, `desc`, `resource_id`, `bounds`, `state` flags such as `clickable`/`editable`/`checked`/`focused`, and `children`).
- Filters invisible, zero-area, or decorative wrapper nodes by default to minimize token count.
- Computes structural diffs against the prior observation revision (`rev_id`), returning only mutated subtrees unless a full snapshot is requested or screen root changed.

### 4.3 Runtime Drivers (`render`, `emulator`, `device`)
- Uniform internal `Driver` interface implemented separately by each backend.
- **On-device Companion Agent (`emulator` & `device`):** A small, signed helper APK installed on demand that exposes a local gRPC/JSON socket (forwarded via `adb forward` / vsock) for fast semantic tree serialization, action dispatch, and filtered log streaming without spawning repeated `adb shell uiautomator dump` subprocesses.

### 4.4 Snapshot & Reset Manager
- **`render`:** Checkpoint/restore JVM classloader/application state or spin up a fresh isolated runner worker.
- **`emulator`:** Orchestrates QCOW2 overlays and hypervisor memory snapshots (`savevm`/`loadvm` or `crosvm snapshot`) keyed by named checkpoints (e.g., `clean_boot`, `logged_in`).
- **`device`:** Tracks installed test packages and runs deterministic cleanup (`am force-stop`, `pm clear`, permission re-grant) while explicitly marking OS-level state as non-snapshotted.

### 4.5 Network Mock & Environment Controller
- Runs a local HTTP/HTTPS interception proxy bound to localhost/virtual bridge.
- Supports rule matching (method, host, path regex) returning static fixtures, fault injections (timeouts, 5xx), or pass-through recording.
- Controls time/location through the active driver's supported mechanism and reports unsupported operations (e.g., system clock change on unrooted `device`) in the capability manifest.

### 4.6 Minimal Human UI
- Served as a local web/desktop shell decoupled from the core agent engine via the same control-plane API.
- **Default Shell (Material You):** Clean session status, active mode badge, capability summary, live device preview (paused/on-demand unless watched), and simple run/reset controls.
- **Developer Toggle (Dark Developer Panel):** Exposes live semantic tree inspector, diff history, MCP tool call trace, token budget meter, and filtered logs.

---

## 5. Capability Detection & Honest Reporting

Before creating a session (and via an explicit `capabilities` probe), the engine executes non-destructive host and target checks:

1. **Host Virtualization Probe:**
   - **Linux:** Check `/dev/kvm` existence and read/write permissions, CPU flags (`vmx`/`svm`), and `crosvm` / `qemu-system-*` binary availability.
   - **Windows:** Query Windows Hypervisor Platform (`WHPX`) availability and QEMU executable health.
   - **macOS:** Query `Hypervisor.framework` (`kern.hv_support`) and architecture (`arm64` vs `x86_64`) for `HVF`.
   - **Nested Virtualization / Container Check:** Detect containerized or cloud VMs lacking virt exposure; never silently fall back to slow QEMU software emulation (TCG) unless explicitly overridden via `--allow-slow-tcg`.
2. **System Image & Asset Probe:** Verify presence and SHA-256 integrity of cached AOSP images matching host ABI (`x86_64` or `arm64-v8a`).
3. **Render Runtime Probe:** Verify compatible JRE/JDK and Robolectric artifact cache.
4. **Device Probe:** Query `adb devices -l`, inspect authorization state (`device` vs `unauthorized` vs `offline`), Android API level, ABI, and root/debuggable status.

### Example `CapabilityReport`

```json
{
  "selected_mode": "render",
  "reason": "Hardware virtualization unavailable (/dev/kvm missing in container)",
  "modes": {
    "render": { "available": true, "features": ["ui_tree", "diff", "network_mock", "time_mock", "fast_reset"] },
    "emulator": { "available": false, "blocker": "NO_HARDWARE_VIRT", "hint": "Enable KVM or attach a physical device" },
    "device": { "available": false, "blocker": "NO_ADB_DEVICE" }
  },
  "unsupported_in_selected_mode": [
    "native_ndk_binaries",
    "webview_chromium_parity",
    "binder_ipc_multiprocess"
  ]
}
```

---

## 6. Security Model

Agentic Emulator treats **APKs under test**, **AI agent inputs**, and **intercepted network traffic** as untrusted.

1. **Control Plane Isolation:**
   - MCP over `stdio` inherits process ownership; local HTTP/WebSocket control endpoints bind strictly to `127.0.0.1` (or `0600` Unix sockets) and require a per-session bearer token. No unauthenticated LAN exposure by default.
2. **APK & Workspace Sandboxing:**
   - Strict path canonicalization and extension/magic-byte verification for `install_apk` and artifact export to prevent host path traversal.
   - `render` mode executes untrusted app code in a dedicated subprocess JVM with restricted filesystem working directories and configurable network egress policy (deny-by-default external egress when mocking).
   - `emulator` mode relies on VM memory/disk isolation (`crosvm` / `QEMU`) with ephemeral QCOW2 overlays so tests cannot mutate base system images.
3. **Network Mock & TLS Hygiene:**
   - Mock proxy interception is scoped to the test session/emulator virtual network or explicit `adb reverse` ports—never installed into the host OS trust store.
   - Ephemeral per-installation root CA generated locally for emulator HTTPS inspection; never shipped as a static private key in releases.
4. **ADB & Device Safety:**
   - Refuses to auto-accept USB debugging prompts or bypass lock screens.
   - Prevents destructive device commands (`fastboot`, partition flashes, global settings wipe outside the target package) from the Agent API.
5. **Log & Tree Redaction:**
   - Password/masked input fields (`isPassword` / `TYPE_TEXT_VARIATION_PASSWORD`) redact text values in `get_ui_tree` and action echo responses by default (`"[REDACTED]"`).

---

## 7. Packaging & Distribution

Packaging separates the **thin core** from **optional heavy runtimes** so users on constrained bandwidth or disk only pull what their mode needs:

| Artifact / Tier | Contents | Target Users |
| :--- | :--- | :--- |
| **Core CLI + MCP (`agentic-emu`)** | Control plane, capability probe, semantic diff engine, ADB client wrapper, mock proxy, minimal UI assets | All users; supports `device` mode immediately (with system/bundled `adb`) |
| **Render Add-on (`render-pack`)** | JRE runtime (if absent) + Robolectric core + headless framework jars | CI runners, low-spec laptops, no-virtualization environments |
| **Emulator Add-on (`emu-pack`)** | `crosvm`/`QEMU` binaries + headless AOSP system image (ABI-matched, stripped of bloatware) | Full-fidelity local & CI testing with KVM/WHPX/HVF |
| **Container Images** | `agentic-emu:render` (lightweight) and `agentic-emu:kvm` (expects `/dev/kvm` mount) | CI/CD pipelines and future hosted cloud runners |

- **Distribution Channels:** GitHub Releases (signed tarballs/installers for Linux, Windows, macOS), package managers (`npm`/`pip`/OS packages for the CLI wrapper), and OCI images.
- **Commercial / Sustainability Path:** Core CLI, drivers, MCP server, and minimal UI remain open source (with community donations). A future paid cloud tier can reuse the exact same `agentic-emu:kvm` runner protocol behind a multi-tenant scheduler.

---

## 8. Size Budget

Keeping footprint predictable is a primary product constraint, especially for low-end laptops and metered connections:

| Component | Target Compressed Download | Target Unpacked Disk | Runtime RAM Budget |
| :--- | :--- | :--- | :--- |
| **Core CLI + MCP + Minimal UI** | <= 35 MB | <= 90 MB | <= 120 MB |
| **ADB Platform Tools (if bundled)** | <= 15 MB | <= 40 MB | <= 30 MB |
| **`render` Mode Runtime (Robolectric + headless JRE/jars)** | <= 180 MB (0 MB if JRE preinstalled; ~80 MB jars) | <= 450 MB | 512 MB – 1.5 GB |
| **`emulator` Mode Hypervisor + Stripped AOSP Image** | <= 650 MB (compressed sparse image) | <= 2.2 GB | 2.0 GB – 3.5 GB |
| **Minimal Headless Session Overhead (Agent Helper APK)** | <= 3 MB | <= 8 MB | <= 40 MB (in guest) |

**Budget Enforcement Rules:**
- Base installation (`core` + `device` support) stays under **150 MB** unpacked.
- System images strip unused vendor APKs, Play Store bloat, and sample media; images are fetched lazily on first `emulator` invocation and shared read-only across sessions via copy-on-write overlays.
- Screenshots default to lossless/high-efficiency WebP or downscaled PNG only on demand, never buffered as raw video streams.

---

## 9. Honest Limits

Agentic Emulator prioritizes transparency over marketing claims. The following limits are inherent to the design and surfaced explicitly to both agents and humans:

1. **`render` Mode Is Not Real Android:**
   - Robolectric executes Android Java/Kotlin framework bytecode on the host JVM with shadow implementations. Native C/C++ NDK `.so` libraries, hardware codecs, camera HALs, real WebView Chromium rendering, Binder IPC across separate OS processes, and vendor ROM quirks **do not run accurately** in `render` mode.
   - Screenshots generated in `render` mode reflect software layout/draw approximation, not pixel-exact GPU output.
2. **Virtualization Cannot Be Faked Cheaply:**
   - Without KVM/WHPX/HVF, QEMU software emulation (TCG) is too slow for interactive agent loops. On locked-down VMs or non-virtualized hosts, the honest choice is `render` mode or an external `device`, not pretending full emulation works smoothly.
3. **Cross-Architecture Translation Limits:**
   - Running `arm64-v8a` APKs that lack `x86_64` native libraries on an `x86_64` host requires binary translation (or ARM host/device); if no translator is present in the AOSP image, installation fails honestly with `ABI_MISMATCH`.
4. **Custom Canvas / Game / Opaque UIs:**
   - Token-efficient semantic trees rely on View hierarchies, Jetpack Compose semantics, or Android Accessibility nodes. Flutter without semantics, Unity/Unreal games, and raw `<canvas>`/WebGL surfaces expose sparse or empty trees; agents must fall back to `screenshot` + coordinate `act` in those views.
5. **Physical `device` Mode Constraints:**
   - Real devices cannot perform instant RAM/disk VM snapshots. `reset` clears app storage (`pm clear`), not OS-wide state, background accounts, or external server state.
   - System clock manipulation and arbitrary packet interception without user-installed CA trust are blocked on unrooted production devices.
6. **DRM, SafetyNet / Play Integrity, and Play Services:**
   - Reused open AOSP images without Play certification will fail Play Integrity / Widevine L1 checks and apps requiring proprietary Google Mobile Services unless run on an appropriately provisioned real `device`.
