// Core-state seam: maps amulator-core `app_state` JSON (Tauri command)
// to the row shapes main.js renders. Pure functions, no DOM, so Node
// tests can exercise them (tests/test_core_state.mjs).
// Honesty: connected core data replaces SAMPLE on Home/Devices/Results
// and in developer details. Session/settings stay sample (no driver).
// Outside Tauri there is no core: callers keep labelled sample data.

export const MODE_LABELS = {
  render: { name: "Preview", limit: "Fast preview — not real Android." },
  emulator: {
    name: "Full Android",
    limit: "Needs hardware virtualization; no silent slow fallback.",
  },
  device: {
    name: "My phone",
    limit: "Connect by USB for a real phone. No VM snapshots on a real device.",
  },
};

export function modeRows(report) {
  return Object.keys(MODE_LABELS).map((key) => {
    const mode = report?.modes?.[key] ?? {};
    const available = mode.available === true;
    return {
      name: MODE_LABELS[key].name,
      state: available
        ? "✓ Ready"
        : `△ Not ready${mode.blocker ? ` (${mode.blocker})` : ""}`,
      stateClass: available ? "ok" : "warn",
      limit: mode.hint || MODE_LABELS[key].limit,
    };
  });
}

export function deviceRows(report) {
  const rows = modeRows(report);
  rows[0] = { ...rows[0], name: "Preview (this computer)" };
  rows[1] = { ...rows[1], name: "Full Android (emulator)" };
  rows[2] = { ...rows[2], name: "My phone (USB)" };
  const serials = report?.modes?.device?.details?.authorized_serials;
  if (Array.isArray(serials) && serials.length) {
    rows[2] = { ...rows[2], state: `✓ Connected (${serials.length})` };
  }
  return rows;
}

/** Normalise core results; unknown status becomes not-run, never passed. */
export function normalizeResults(results) {
  if (!Array.isArray(results)) return [];
  return results.map((r, i) => ({
    id: String(r?.id ?? `result-${i + 1}`),
    name: String(r?.name ?? "Unnamed test"),
    status: ["failed", "passed"].includes(r?.status) ? r.status : "not-run",
    detail: String(r?.detail ?? ""),
  }));
}

export function devText(state) {
  const mcp = state?.mcp ?? {};
  return {
    mcp: [
      `transport: ${mcp.transport ?? "stdio"} (headless binary, separate from GUI)`,
      `protocol: ${mcp.protocol_version ?? "unknown"}`,
      `tools/list: ${mcp.tool_count ?? 0} tools — ${(mcp.tools ?? []).join(", ")}`,
      `stub: ${mcp.stub ? "yes — tools return structured stub errors" : "no"}`,
      `selected_mode: ${state?.capability?.selected_mode ?? "unknown"}`,
    ].join("\n"),
    tree: "No semantic tree — no session is running (no driver yet).",
    logs: JSON.stringify(state?.capability ?? {}, null, 2),
    tokens: "No token counts — nothing has run. Token counts appear here after a real session.",
  };
}

export function statusText(state, route) {
  const mode = state?.capability?.selected_mode ?? "none";
  const counts = state?.result_counts;
  if (route === "results" && counts) {
    return `${mode} · ${counts.passed} passed · ${counts.failed} failed · core`;
  }
  return `${mode} · core connected · no session driver yet`;
}

/** Tauri invoke if present, else null. Never fabricates a result. */
export async function fetchAppState(win = globalThis.window) {
  const invoke = win?.__TAURI__?.core?.invoke;
  if (typeof invoke !== "function") return null;
  const state = await invoke("app_state");
  if (!state || state.source !== "core" || !state.capability) {
    throw new Error("core returned an unexpected app_state shape");
  }
  return state;
}
