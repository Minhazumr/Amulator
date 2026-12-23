# Amulator — Agent API & MCP Specification

**Status:** Spec v0.1 Draft (design specification only; no server, driver, or runtime implementation exists yet)  
**Machine-Readable Schema:** [`tools.schema.json`](./tools.schema.json) (JSON Schema Draft 2020-12)  
**Related Context:** [`../CONCEPT.md`](../CONCEPT.md), [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md)

This document defines the Amulator MCP tool contract across four execution modes: `render` (Robolectric JVM fallback), `emulator` (QEMU/crosvm + AOSP image), `device` (physical device over ADB), and `atl` (Android Translation Layer app process under Xvfb — real app, no VM/system image, no UI tree; see `../docs/ATL-MODE.md`).

---

## 1. Versioning & Compatibility

- **Spec Version:** `0.1` (`0.1.0-draft`), aligned with `$id: https://amulator.dev/spec/v0.1/tools.schema.json`.
- **MCP Protocol:** Targets Model Context Protocol JSON-RPC 2.0 (`protocolVersion: "2025-03-26"` or negotiated compatible MCP revision).
- **Evolution Rules:**
  - **Tool surface freeze:** Exactly **11 tools** (`install`, `launch`, `tree`, `act`, `screenshot`, `logs`, `network`, `env`, `snapshot`, `reset`, `assert`). New behaviors are added via fields/enums, not ad-hoc tools.
  - **0.x changes:** Additive optional input fields and additive output fields are backward-compatible. Removing fields, tightening validation, or changing enum semantics requires bumping the minor version (`0.2`).

---

## 2. Transport & Security Bindings

Amulator exposes the same 11 tools over two local MCP transports:

1. **`stdio` (Default for Local Agents):**
   - Spawned as a child process of the MCP client (`agentic-emu mcp --mode auto|render|emulator|device|atl`).
   - Newline-delimited JSON-RPC 2.0 on `stdin`/`stdout`; diagnostic logs go strictly to `stderr`.
   - Principal identity derives from local OS process ownership.
2. **Authenticated `localhost` HTTP / Streamable MCP or Unix Socket:**
   - Bound strictly to `127.0.0.1:<port>` (Streamable HTTP + SSE) or a `0600` Unix domain socket. Never binds to `0.0.0.0` or LAN interfaces by default.
   - Requires `Authorization: Bearer <per-session-or-daemon-token>` on every request; missing/invalid tokens fail at HTTP `401` before JSON-RPC dispatch.
   - `Host` / `Origin` headers are validated against `localhost` / `127.0.0.1` to block DNS-rebinding attacks from browsers.

---

## 3. Session Lifecycle & Capability Discovery (No 12th Tool)

The tool surface intentionally has **no** separate `capabilities`, `start_session`, or `stop_session` tool. Session creation, capability discovery, capability refresh, and teardown work through the MCP handshake plus `install`, `launch`, `reset`, and structured errors:

1. **MCP Handshake Probe (`initialize`):**
   - During MCP `initialize`, the client provides `clientInfo` (`name`, `version`), which populates `ActorIdentity` in audit logs.
   - The server runs a non-destructive host/target probe (KVM/WHPX/HVF, cached AOSP images, JRE/Robolectric pack, `adb devices -l`) and returns the initial `CapabilityReport` inside the `initialize` result's `capabilities.experimental["amulator/capabilities"]` (and server `_meta.capability_report`).
   - No target process or VM is booted during `initialize`.
2. **Implicit Session Creation (`install` or `launch` without `session_id`):**
   - Calling `install` or `launch` without `session_id` allocates a new `ses_<id>`, selects or validates `mode` (`auto` -> `emulator` if virt+image ready, else `device` if authorized ADB attached, else `render`), initializes the driver, and returns `session_id` + a fresh `capability_report`.
   - To start a session with an already-installed system/test package, call `launch` directly without `session_id`.
3. **Refreshing Capabilities (`refresh_capabilities: true`):**
   - Pass `refresh_capabilities: true` to `install` or `launch` (with or without `session_id`) to force a live re-probe (e.g., after plugging in a USB device or enabling KVM) and receive an updated `CapabilityReport`.
4. **Error-Time Capability Disclosure:**
   - Any failure caused by mode limits, missing virtualization, or disconnected devices returns a `StructuredError` with `capability_gap` populated and, where relevant, the latest `capability_report`.
5. **Session Teardown:**
   - **Explicit:** Call `reset` with `target: "session"`.
   - **Implicit:** On `stdio` EOF / client disconnect (unless daemonized with `--keep-alive`), or after configurable idle TTL expiration (default 15 minutes), the server destroys ephemeral QCOW2 overlays / JVM workers / `adb reverse` tunnels.

---

## 4. Capability Report (`CapabilityReport`)

Every `install`, `launch`, and capability-related error carries a `CapabilityReport` (defined in `#/$defs/CapabilityReport`):

```json
{
  "selected_mode": "render",
  "reason": "Hardware virtualization unavailable (/dev/kvm missing in container); no authorized ADB device attached",
  "probed_at": "2026-12-14T16:00:00Z",
  "modes": {
    "render": {
      "available": true,
      "features": ["ui_tree", "tree_diff", "semantic_act", "screenshot", "logs", "network_mock", "time_mock", "locale_mock", "location_mock", "fast_reset", "app_data_reset"],
      "blocker": null,
      "hint": null,
      "details": { "jvm": "21.0.5", "robolectric_pack": "ready" }
    },
    "emulator": {
      "available": false,
      "features": [],
      "blocker": "NO_HARDWARE_VIRT",
      "hint": "Enable KVM (/dev/kvm) or attach an authorized USB/TCP device",
      "details": { "kvm_rw": false, "slow_tcg_allowed": false }
    },
    "device": {
      "available": false,
      "features": [],
      "blocker": "NO_ADB_DEVICE",
      "hint": "Connect an Android device with USB debugging enabled and accept the RSA prompt"
    }
  },
  "unsupported_in_selected_mode": [
    "vm_snapshot",
    "native_ndk_binaries",
    "webview_chromium_parity",
    "binder_ipc_multiprocess",
    "hardware_sensors"
  ]
}
```

### Mode Capability Matrix

| Feature (`CapabilityFeature`) | `render` | `emulator` | `device` |
| :--- | :--- | :--- | :--- |
| `ui_tree`, `tree_diff`, `semantic_act` | Yes (JVM/Shadow) | Yes (Helper APK) | Yes (Helper APK) |
| `screenshot` | Yes (software layout approx) | Yes (framebuffer) | Yes (`screencap`) |
| `logs` | Yes (`jvm_shadow_log`) | Yes (`logcat`) | Yes (`logcat`) |
| `network_mock` / `https_mitm` | Yes (HTTP shadow) / Limited | Yes (virtio proxy + ephemeral CA) | Partial (`adb reverse`; HTTPS needs user/debug CA) |
| `time_mock` | Yes (framework shadow) | Yes (QEMU/crosvm RTC) | **No** without root (`CAPABILITY_UNSUPPORTED`) |
| `locale_mock`, `location_mock` | Yes (framework shadow) | Yes (props + virtual GPS) | Partial (mock location app permission; locale restricted) |
| `vm_snapshot` | Yes (`jvm_memory` checkpoint) | Yes (`vm_disk_ram` QCOW2+RAM) | **No** (`CAPABILITY_UNSUPPORTED`) |
| `fast_reset` | Yes | Yes (snapshot load) | **No** |
| `app_data_reset` | Yes | Yes | Yes (`pm clear`) |
| `native_ndk_binaries`, `webview_chromium_parity`, `binder_ipc_multiprocess` | **No** | Yes | Yes |
| `hardware_sensors` | **No** | Virtualized subset | Yes |

> **Honesty Rule:** `render` mode is not real Android; `emulator` never silently falls back to slow software TCG unless explicitly configured at server startup; `device` mode never fakes VM snapshots.

---

## 5. Exact 11-Tool Surface

Every tool response includes `audit_id`, `session_id`, and `mode`. Mutating tools also include `idempotency_replayed`.

### 5.1 `install` (Mutating)

- **Purpose:** Create or reuse a session, validate and install an APK, optionally refresh capabilities, and return `CapabilityReport`.
- **Inputs (`#/$defs/InstallInput`):**
  - `apk_path` *(required, string)*: Host path to `.apk`. Canonicalized and verified (`PK\x03\x04` ZIP/APK header + manifest parse); traversal fails with `PATH_TRAVERSAL_BLOCKED`.
  - `session_id` *(optional, `SessionId`)*: Existing session; omit to bootstrap a new session.
  - `mode` *(optional, `"auto"|"render"|"emulator"|"device"|"atl"`, default `"auto"`)*: Ignored if `session_id` already exists (mismatch returns `INVALID_ARGUMENT`).
  - `device_serial` *(optional, string)*: Pin ADB serial in `device` mode.
  - `refresh_capabilities` *(optional, boolean, default `false`)*.
  - `grant_permissions` *(optional, boolean, default `true`)*.
  - `replace_existing` *(optional, boolean, default `true`)*.
  - `allow_downgrade` *(optional, boolean, default `false`)*.
  - `idempotency_key` *(optional, `IdempotencyKey`)*.
- **Outputs (`#/$defs/InstallOutput`):** `audit_id`, `session_id`, `mode`, `idempotency_replayed`, `package_name`, `version_code`, `version_name`, `apk_sha256`, `abi_selected`, `granted_permissions`, `capability_report`.
- **Example (spec illustration):**
  ```json
  // Request arguments
  {
    "mode": "auto",
    "apk_path": "./builds/app-debug.apk",
    "grant_permissions": true,
    "idempotency_key": "inst-app-debug-v1"
  }
  ```
  ```json
  // Result
  {
    "audit_id": "aud_01JF0A9K2M3P",
    "session_id": "ses_01JF0A9K1XYZ",
    "mode": "emulator",
    "idempotency_replayed": false,
    "package_name": "com.example.shop",
    "version_code": 42,
    "version_name": "1.4.2",
    "apk_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "abi_selected": "x86_64",
    "granted_permissions": ["android.permission.ACCESS_FINE_LOCATION"],
    "capability_report": { "selected_mode": "emulator", "reason": "KVM and x86_64 AOSP image available", "probed_at": "2026-12-14T16:01:00Z", "modes": { "render": { "available": true, "features": ["ui_tree"], "blocker": null, "hint": null }, "emulator": { "available": true, "features": ["ui_tree", "vm_snapshot", "native_ndk_binaries"], "blocker": null, "hint": null }, "device": { "available": false, "features": [], "blocker": "NO_ADB_DEVICE", "hint": "No ADB device detected" } }, "unsupported_in_selected_mode": ["hardware_sensors"] }
  }
  ```

### 5.2 `launch` (Mutating)

- **Purpose:** Launch an installed package/activity (creating a session if `session_id` is omitted), wait for idle, and return `CapabilityReport` plus optional `initial_tree`.
- **Inputs (`#/$defs/LaunchInput`):**
  - `package_name` *(required, string)*.
  - `session_id`, `mode`, `device_serial`, `refresh_capabilities`, `idempotency_key` *(same session semantics as `install`)*.
  - `activity` *(optional, string)*: Explicit activity class; defaults to `MAIN`/`LAUNCHER`.
  - `intent_action` *(optional, string)*, `intent_data` *(optional, string)*, `intent_extras` *(optional, map of string|number|boolean)*.
  - `clear_app_data` *(optional, boolean, default `false`)*.
  - `stop_existing` *(optional, boolean, default `true`)*.
  - `wait_for_idle_ms` *(optional, int `0..60000`, default `5000`)*.
  - `include_tree` *(optional, boolean, default `true`)*.
- **Outputs (`#/$defs/LaunchOutput`):** `audit_id`, `session_id`, `mode`, `idempotency_replayed`, `package_name`, `activity`, `pid`, `launch_duration_ms`, `capability_report`, `initial_tree`.
- **Example:**
  ```json
  { "session_id": "ses_01JF0A9K1XYZ", "package_name": "com.example.shop", "include_tree": true, "idempotency_key": "launch-main-1" }
  ```

### 5.3 `tree` (Read-Only)

- **Purpose:** Return the normalized, token-pruned semantic UI tree (`format: "full"`) or incremental diff (`format: "diff"`) since `since_rev`.
- **Revision & Diff Rules:**
  - Every observed tree state assigns a monotonic `rev_id` (`>= 1`) scoped to the session.
  - Default `format` is `"diff"` when `since_rev` is provided, otherwise `"full"`.
  - If `since_rev` was evicted from the server's ring buffer (`REVISION_EVICTED`) or the foreground package/activity changed (`ROOT_CHANGED`), the server automatically returns `format_returned: "full"` with `fallback_reason` set rather than failing.
  - Invisible and decorative layout wrapper nodes are pruned by default (`include_invisible: false`, `include_decorative: false`); `pruned_node_count` reports how many nodes were omitted.
  - Password nodes (`state.password: true`) always return `text: "[REDACTED]"`.
- **Inputs (`#/$defs/TreeInput`):** `session_id` *(required)*, `format`, `since_rev`, `max_depth` *(default `20`)*, `max_nodes` *(default `250`)*, `include_invisible` *(default `false`)*, `include_decorative` *(default `false`)*, `root_selector`.
- **Outputs (`#/$defs/TreeOutput`):** `audit_id`, `session_id`, `mode`, `tree_source`, `rev_id`, `base_rev_id`, `format_returned`, `fallback_reason`, `root_package`, `root_activity`, `captured_at`, `pruned_node_count`, `truncated`, `root`, `diff`.
- **Example (diff request & response):**
  ```json
  // Request
  { "session_id": "ses_01JF0A9K1XYZ", "format": "diff", "since_rev": 3 }
  ```
  ```json
  // Result
  {
    "audit_id": "aud_01JF0AA10002",
    "session_id": "ses_01JF0A9K1XYZ",
    "mode": "emulator",
    "tree_source": "accessibility_uiautomator",
    "rev_id": 4,
    "base_rev_id": 3,
    "format_returned": "diff",
    "fallback_reason": null,
    "root_package": "com.example.shop",
    "root_activity": ".LoginActivity",
    "captured_at": "2026-12-14T16:01:12Z",
    "pruned_node_count": 19,
    "truncated": false,
    "root": null,
    "diff": {
      "screen_changed": false,
      "added": [],
      "removed": [],
      "changed": [
        {
          "ref": "n_btn_submit",
          "changed_fields": ["state.enabled"],
          "node": {
            "ref": "n_btn_submit",
            "role": "button",
            "resource_id": "com.example.shop:id/login_btn",
            "text": "Sign in",
            "content_desc": null,
            "hint": null,
            "class_name": "android.widget.Button",
            "bounds": { "left": 64, "top": 980, "right": 1016, "bottom": 1112 },
            "state": { "visible": true, "enabled": true, "clickable": true, "editable": false, "scrollable": false, "checked": false, "selected": false, "focused": false, "password": false }
          }
        }
      ],
      "unchanged_count": 14
    }
  }
  ```

### 5.4 `act` (Mutating)

- **Purpose:** Execute an interaction using a semantic `Selector` (or explicit `coords` fallback for opaque canvas/game views), returning a post-action `TreeDiff`.
- **Semantic Selector Resolution:**
  - `Selector` supports: `node_ref`, `resource_id`, `text` (+ `text_match`: `exact|contains|regex`), `content_desc` (+ `content_desc_match`), `role`, `class_name`, `within` (nested ancestor selector), `index` (0-based), `must_be_visible` (default `true`), `must_be_enabled` (default `false`).
  - Multiple matches without `index` fail with `AMBIGUOUS_SELECTOR` (details include match count and sample refs).
  - Zero matches after `timeout_ms` fail with `ELEMENT_NOT_FOUND`.
  - Disabled/non-editable/obscured target fails with `ELEMENT_NOT_ACTIONABLE`.
  - When typing into a node with `state.password: true`, `redacted_echo: true` and audit logs record `"[REDACTED]"`.
- **Inputs (`#/$defs/ActInput`):** `session_id` *(required)*, `action` *(required: `tap|long_press|double_tap|type|clear|swipe|scroll|back|home|keyevent|wait_idle`)*, `selector`, `coords`, `text` *(required for `type`)*, `clear_before_type` *(default `false`)*, `direction` *(required for `swipe`/`scroll`)*, `distance_ratio` *(default `0.6`)*, `duration_ms`, `key_code` *(required for `keyevent`)*, `timeout_ms` *(default `5000`)*, `wait_idle_ms` *(default `1000`)*, `return_diff` *(default `true`)*, `idempotency_key`.
- **Outputs (`#/$defs/ActOutput`):** `audit_id`, `session_id`, `mode`, `idempotency_replayed`, `input_source`, `action`, `target_ref`, `target_bounds`, `redacted_echo`, `before_rev_id`, `after_rev_id`, `diff`.
- **Example:**
  ```json
  { "session_id": "ses_01JF0A9K1XYZ", "action": "type", "selector": { "resource_id": "email_input", "role": "input" }, "text": "qa@example.com", "clear_before_type": true, "idempotency_key": "act-email-1" }
  ```

### 5.5 `screenshot` (Read-Only)

- **Purpose:** Capture an on-demand visual screenshot (never continuous video), optionally scaled or cropped to a selector/bounds.
- **Inputs (`#/$defs/ScreenshotInput`):** `session_id` *(required)*, `format` (`"webp"` default or `"png"`), `quality` (`1..100`, default `80`), `scale` (`0.1..1.0`, default `1.0`), `crop_bounds`, `crop_selector`, `max_bytes` (default `2097152`).
- **Outputs (`#/$defs/ScreenshotOutput`):** `audit_id`, `session_id`, `mode`, `mode_fidelity` (`software_layout_approx` in `render`, `virtual_framebuffer` in `emulator`, `device_screencap` in `device`), `rev_id`, `screenshot` (`ScreenshotArtifact`).
- **Example:**
  ```json
  { "session_id": "ses_01JF0A9K1XYZ", "format": "webp", "quality": 75, "crop_selector": { "resource_id": "checkout_card" } }
  ```

### 5.6 `logs` (Read-Only)

- **Purpose:** Poll structured logs (`logcat` or `jvm_shadow_log`) using an opaque monotonic cursor and server-side filters.
- **Cursor Semantics:** Omit `cursor` to read from buffer start (or pass `tail: N` to get the last `N` entries). Pass `next_cursor` on subsequent calls to read only newly appended entries. If the ring buffer wraps past `cursor`, `dropped_count > 0` reports skipped lines.
- **Inputs (`#/$defs/LogsInput`):** `session_id` *(required)*, `cursor`, `tail`, `limit` *(default `100`)*, `level_min` *(default `"info"`)*, `tags`, `package_name`, `query`, `since_ts`.
- **Outputs (`#/$defs/LogsOutput`):** `audit_id`, `session_id`, `mode`, `log_source`, `entries`, `next_cursor`, `has_more`, `dropped_count`, `redactions_applied`.
- **Example:**
  ```json
  { "session_id": "ses_01JF0A9K1XYZ", "level_min": "warn", "tags": ["OkHttp", "ShopAuth"], "limit": 50 }
  ```

### 5.7 `network` (Mutating for rule ops; Read-Only for `list_rules` / `get_recorded`)

- **Purpose:** Configure session-scoped HTTP/HTTPS interception mock/fault rules or inspect recorded requests.
- **Mock Rule Semantics:** Rules are evaluated in ascending `priority` order (`0` highest; default `100`). First matching enabled rule wins; `times` bounds match count. Unmatched requests follow `egress_policy` (`deny_unmatched` returns `502` synthetic block; `allow_passthrough` forwards to upstream).
- **Mode Fidelity:** `render` intercepts JVM HTTP clients/shadows; `emulator` routes `virtio-net` through host proxy with an ephemeral per-install CA; `device` uses `adb reverse` on configured local ports (arbitrary HTTPS MITM on unrooted release apps fails or is not intercepted unless app trusts test CA).
- **Inputs (`#/$defs/NetworkInput`):** `session_id` *(required)*, `operation` *(required: `set_rules|add_rules|remove_rules|clear_rules|list_rules|get_recorded`)*, `rules` *(required for `set_rules`/`add_rules`)*, `rule_ids` *(required for `remove_rules`)*, `egress_policy`, `recorded_cursor`, `recorded_limit` *(default `50`)*, `idempotency_key`.
- **Outputs (`#/$defs/NetworkOutput`):** `audit_id`, `session_id`, `mode`, `idempotency_replayed`, `interception_scope`, `operation`, `egress_policy`, `rules`, `recorded_requests`, `next_recorded_cursor`.
- **Example:**
  ```json
  {
    "session_id": "ses_01JF0A9K1XYZ",
    "operation": "set_rules",
    "egress_policy": "deny_unmatched",
    "idempotency_key": "net-login-stub",
    "rules": [
      {
        "rule_id": "login-ok",
        "priority": 10,
        "match": { "methods": ["POST"], "host": "api.example.com", "path_pattern": "/v1/login", "path_match_type": "exact" },
        "behavior": { "kind": "mock", "status": 200, "headers": { "content-type": "application/json" }, "body": "{\"token\":\"stub\"}" }
      }
    ]
  }
  ```

### 5.8 `env` (Mutating)

- **Purpose:** Override clock/time, timezone, locale, or geolocation deterministically, or clear active overrides.
- **Mode Semantics:**
  - `render`: All four (`time`, `timezone`, `locale`, `location`) via framework shadows.
  - `emulator`: `time` via QEMU/crosvm RTC, `timezone`/`locale` via system properties/broadcast, `location` via virtual GPS HAL.
  - `device`: `location` via ADB mock location provider (if permitted); `time` / system `timezone` / system `locale` fail fast with `CAPABILITY_UNSUPPORTED` on unrooted devices.
- **Inputs (`#/$defs/EnvInput`):** `session_id` *(required)*, `time` (`{ iso8601, freeze }`), `timezone` (IANA), `locale` (BCP-47), `location` (`{ latitude, longitude, altitude_m, accuracy_m, speed_mps }`), `clear` (`["time"|"timezone"|"locale"|"location"|"all"]`), `idempotency_key`.
- **Outputs (`#/$defs/EnvOutput`):** `audit_id`, `session_id`, `mode`, `idempotency_replayed`, `active_overrides`, `mechanisms`.
- **Example:**
  ```json
  { "session_id": "ses_01JF0A9K1XYZ", "time": { "iso8601": "2026-12-14T09:00:00Z", "freeze": true }, "timezone": "UTC", "location": { "latitude": 37.422, "longitude": -122.084 }, "idempotency_key": "env-sf-morning" }
  ```

### 5.9 `snapshot` (Mutating)

- **Purpose:** Save a named state checkpoint for fast deterministic rollback.
- **Per-Mode Semantics:**
  - `render`: Captures JVM application/shadow memory and sandboxed storage state (`snapshot_scope: "jvm_memory"`).
  - `emulator`: Captures QCOW2 overlay + hypervisor RAM/disk state (`snapshot_scope: "vm_disk_ram"`).
  - `device`: **Unsupported** — fails fast with `CAPABILITY_UNSUPPORTED` (`capability_gap: "vm_snapshot"`).
- **Inputs (`#/$defs/SnapshotInput`):** `session_id` *(required)*, `name` *(required, `^[a-zA-Z0-9._-]{1,64}$`)*, `description`, `overwrite` *(default `false`)*, `idempotency_key`.
- **Outputs (`#/$defs/SnapshotOutput`):** `audit_id`, `session_id`, `mode`, `idempotency_replayed`, `snapshot_scope`, `name`, `created_at`, `size_bytes`.
- **Example:**
  ```json
  { "session_id": "ses_01JF0A9K1XYZ", "name": "logged_in", "overwrite": true, "idempotency_key": "snap-logged-in" }
  ```

### 5.10 `reset` (Mutating)

- **Purpose:** Restore state to a checkpoint or clean baseline, or tear down the session.
- **Per-Mode Semantics:**

| `target` | `render` | `emulator` | `device` |
| :--- | :--- | :--- | :--- |
| `"snapshot"` | Restore JVM checkpoint (`jvm_memory`) | Load hypervisor snapshot (`vm_snapshot`) | `CAPABILITY_UNSUPPORTED` (`vm_snapshot`) |
| `"clean_boot"` | Fresh JVM worker (`jvm_memory`) | Reload base `clean_boot` snapshot (`vm_snapshot`) | `CAPABILITY_UNSUPPORTED` (`fast_reset`) |
| `"app_data"` | Wipe app prefs/files/DB (`app_data`) | `am force-stop` + `pm clear` (`app_data`) | `am force-stop` + `pm clear` + permission re-grant (`app_data`) |
| `"session"` | Dispose worker & session (`session`) | Stop VM, delete ephemeral QCOW2 (`session`) | Remove `adb reverse` / helper forward (`session`) |

- **Inputs (`#/$defs/ResetInput`):** `session_id` *(required)*, `target` *(required)*, `snapshot_name` *(required when `target: "snapshot"`)*, `package_name`, `preserve_permissions` *(default `true`)*, `idempotency_key`.
- **Outputs (`#/$defs/ResetOutput`):** `audit_id`, `session_id`, `mode`, `idempotency_replayed`, `reset_scope`, `target`, `snapshot_name`, `session_closed`, `duration_ms`, `rev_id`.
- **Example:**
  ```json
  { "session_id": "ses_01JF0A9K1XYZ", "target": "snapshot", "snapshot_name": "logged_in", "idempotency_key": "rst-logged-in-1" }
  ```

### 5.11 `assert` (Read-Only Evaluation)

- **Purpose:** Evaluate declarative predicates server-side with polling until `timeout_ms`, capturing a `failure_screenshot` on failure (unless disabled) so agents avoid multi-step observation loops.
- **Predicate Kinds (`AssertionSpec.kind`):**
  - UI: `tree_exists`, `tree_not_exists`, `text_equals`, `text_contains`, `node_state`, `node_count` (`eq|gte|lte`), `activity_is`, `package_is`
  - Logs: `log_contains`, `log_not_contains`
  - Network: `network_called`, `network_not_called`
- **Failure Return Contract:** Returns `AssertOutput` (`passed: false`, per-predicate `results`, and `failure_screenshot` if `capture_screenshot_on_failure: true`) as a structured tool result (`isError: false`). `ASSERTION_FAILED` in `ErrorCode` is reserved for strict wrapper/batch runners that escalate failed assertions to `ErrorEnvelope`.
- **Inputs (`#/$defs/AssertInput`):** `session_id` *(required)*, `match` (`"all"` default | `"any"`), `assertions` *(required, 1..32)*, `timeout_ms` *(default `3000`)*, `poll_interval_ms` *(default `200`)*, `capture_screenshot_on_failure` *(default `true`)*.
- **Outputs (`#/$defs/AssertOutput`):** `audit_id`, `session_id`, `mode`, `passed`, `match`, `results`, `duration_ms`, `rev_id`, `failure_screenshot`.
- **Example:**
  ```json
  {
    "session_id": "ses_01JF0A9K1XYZ",
    "timeout_ms": 4000,
    "assertions": [
      { "id": "welcome", "kind": "text_contains", "selector": { "resource_id": "header_title" }, "expected_text": "Welcome" },
      { "id": "login_call", "kind": "network_called", "network_match": { "methods": ["POST"], "path_pattern": "/v1/login" }, "min_calls": 1 }
    ]
  }
  ```

---

## 6. Structured Errors (`StructuredError` & `ErrorEnvelope`)

When a tool fails, the MCP `tools/call` response sets `isError: true` and returns an `ErrorEnvelope` (`{ "ok": false, "error": StructuredError }`).

### Error Code Taxonomy

| Code | Category | Retryable | Typical `capability_gap` / Meaning |
| :--- | :--- | :--- | :--- |
| `INVALID_ARGUMENT` | `validation` | `false` | Schema or cross-field constraint violation |
| `IDEMPOTENCY_CONFLICT` | `validation` | `false` | Same `idempotency_key` reused with different tool or arguments |
| `SESSION_NOT_FOUND` | `session` | `false` | Unknown `session_id` |
| `SESSION_EXPIRED` | `session` | `false` | Session closed or idle TTL elapsed |
| `SESSION_BUSY` | `session` | `true` | Concurrent mutating operation in flight on session |
| `CAPABILITY_UNSUPPORTED` | `capability` | `false` | Action/field unsupported in active mode (e.g. `vm_snapshot` on `device`) |
| `NO_HARDWARE_VIRT` | `capability` | `false` | `emulator` requested without KVM/WHPX/HVF |
| `NO_ADB_DEVICE` | `capability` | `true` | `device` requested with no connected ADB target |
| `DEVICE_UNAUTHORIZED` | `capability` | `true` | ADB RSA debugging prompt unaccepted |
| `DEVICE_OFFLINE` | `target` | `true` | ADB target disconnected or offline |
| `RAM_GATE_BLOCKED` | `capability` | `true` | Emulator offline and host MemAvailable below the phone-mode RAM gate; not booted (`details.mem_available_mib`/`gate_mib`) |
| `ABI_MISMATCH` | `target` | `false` | APK native `.so` ABIs incompatible with target image |
| `APK_INVALID` | `validation` | `false` | Corrupt archive, bad magic bytes, or missing manifest |
| `INSTALL_FAILED` | `target` | `false` | Package manager rejected APK (signature, downgrade, space) |
| `LAUNCH_FAILED` | `target` | `true` | Activity missing or failed to start |
| `APP_CRASHED` | `target` | `true` | Process died during launch or action |
| `ELEMENT_NOT_FOUND` | `selector` | `true` | Selector matched 0 nodes within `timeout_ms` |
| `AMBIGUOUS_SELECTOR` | `selector` | `false` | Selector matched >1 nodes without `index` |
| `ELEMENT_NOT_ACTIONABLE` | `selector` | `true` | Node disabled, zero-area, or not editable/clickable |
| `SNAPSHOT_NOT_FOUND` | `target` | `false` | Named snapshot does not exist in session |
| `SNAPSHOT_EXISTS` | `validation` | `false` | Snapshot name exists and `overwrite: false` |
| `ASSERTION_FAILED` | `target` | `false` | Strict assertion escalation code |
| `TIMEOUT` | `timeout` | `true` | Backend/wait deadline exceeded |
| `PATH_TRAVERSAL_BLOCKED` | `security` | `false` | Path escaped allowed workspace/artifact root |
| `SECURITY_POLICY_DENIED` | `security` | `false` | Blocked privileged/destructive command |
| `INTERNAL_ERROR` | `internal` | `true` | Unexpected control-plane or driver failure |

---

## 7. Idempotency Semantics

| Tool | Mutating? | Accepts `idempotency_key`? | Notes |
| :--- | :--- | :--- | :--- |
| `install` | Yes | Yes | Replays cached `InstallOutput` on retry |
| `launch` | Yes | Yes | Replays cached `LaunchOutput` on retry |
| `act` | Yes | Yes | Prevents double-tap / duplicate text entry on retry |
| `network` | Conditional | Yes | Enforced on `set_rules`/`add_rules`/`remove_rules`/`clear_rules`; safe no-op on `list_rules`/`get_recorded` |
| `env` | Yes | Yes | Replays cached `EnvOutput` |
| `snapshot` | Yes | Yes | Prevents `SNAPSHOT_EXISTS` on network retry |
| `reset` | Yes | Yes | Replays cached `ResetOutput` (even after `target: "session"`) |
| `tree`, `screenshot`, `logs`, `assert` | No | No | Read-only observations; naturally safe to retry |

- **Replay Window:** Keys are cached per `session_id` (and across session creation for `install`/`launch`) for **15 minutes** or **256 entries** per session (whichever is smaller), including across `reset(target: "session")` for the `reset` key itself.
- **Conflict Detection:** The server computes `args_sha256` over canonicalized JSON arguments (excluding `idempotency_key` itself). Reusing a key with a different tool or different `args_sha256` fails with `IDEMPOTENCY_CONFLICT` without executing side effects.
- **Replay Indicator:** Replayed responses return `idempotency_replayed: true` and a fresh `audit_id` for the replay call while preserving the original outcome.
- **Failed Calls:** Validation errors (`INVALID_ARGUMENT`, `PATH_TRAVERSAL_BLOCKED`) do not consume the key; target failures are cached only if side effects may have occurred, or cleared if atomically aborted.

---

## 8. Audit & Redaction

Every tool call (success or error) appends an immutable `AuditRecord` (`#/$defs/AuditRecord`) to an append-only JSONL audit log before returning:

- **Fields:** `seq` (monotonic `>= 1`), `audit_id`, `timestamp` (UTC RFC 3339), `session_id`, `actor` (`agent_id`, `client_name`, `client_version`, `transport`), `tool`, `mode`, `idempotency_key`, `idempotency_replayed`, `args_sha256`, `args_redacted`, `redactions_applied`, `outcome`, `error_code`, `duration_ms`.
- **Mandatory Redaction Rules:**
  - `tree`: Any node with `state.password: true` replaces `text` with `"[REDACTED]"`.
  - `act`: If target node has `state.password: true` (or selector hints password/pin/otp), `args_redacted.text` is `"[REDACTED]"` and `ActOutput.redacted_echo` is `true`.
  - `logs` & `network` (`recorded_requests`): `Authorization`, `Proxy-Authorization`, `Cookie`, `Set-Cookie`, `X-API-Key`, and bearer/JWT patterns are replaced with `"[REDACTED]"` and counted in `redactions_applied`.
- **Filesystem & Target Isolation:**
  - `install` rejects symlinks escaping allowed directories (`PATH_TRAVERSAL_BLOCKED`).
  - `device` mode refuses `fastboot`, partition flashing, lockscreen bypass, or auto-accepting USB debugging RSA prompts (`SECURITY_POLICY_DENIED`).
  - `emulator` HTTPS interception uses an ephemeral per-installation local CA, never installed into the host OS trust store.
