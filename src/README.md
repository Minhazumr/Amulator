# src/ — source code (none yet)

**Status: empty by design.** This scaffold contains no implementation.
Do not describe anything below as existing; it is the planned layout
from `../docs/ARCHITECTURE.md`, to be created feature by feature.

## Planned feature packages

| Package | Responsibility (planned) |
| --- | --- |
| `control-plane/` | Session state machine, action router, structured errors |
| `capability-probe/` | Host/target detection (KVM/WHPX/HVF, ADB, JRE) and the capability manifest |
| `semantic-tree/` | Canonical UI-tree schema, pruning, diff engine |
| `drivers/render/` | Robolectric/JVM driver |
| `drivers/emulator/` | QEMU/crosvm driver + on-device companion bridge client |
| `drivers/device/` | ADB driver |
| `mcp-server/` | MCP tools: `capabilities`, `install_apk`, `launch`, `get_ui_tree`, `act`, `screenshot`, `logs`, `network_mock`, `set_env`, `snapshot`, `reset`, `assert` |
| `network-mock/` | Localhost mock proxy and environment controller |
| `snapshot/` | Snapshot/reset per mode (JVM state, VM overlay, `pm clear`) |

The human UI lives in `../ui/` and talks to the same control-plane
API; it is not part of the core engine.

## Rules when code lands here

- One feature package per directory, each with its own short README
  or `CONTEXT.md` entry when it grows.
- 400-line cap per file; small single-purpose modules.
- Uniform internal `Driver` interface across the three modes;
  mode-specific limits surface as structured capability errors.
- Tests in `../tests/` are the proof for every package.
- No secrets, signing keys, system images, or APKs in this tree
  (see `../.gitignore` and `../.aiignore`).
