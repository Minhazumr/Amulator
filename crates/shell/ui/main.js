// Spike shell wiring: one command (capability_report) into amulator-core.
// Plain JS for the spike; ADR-001 TypeScript build is a follow-up.
// Outside Tauri (browser preview) it says so instead of faking results.
"use strict";
const LABELS = { render: "Preview (not real Android)",
  emulator: "Full Android (virtual device)", device: "Connected device" };
const $ = (id) => document.getElementById(id);

$("probe").addEventListener("click", async () => {
  const invoke = window.__TAURI__?.core?.invoke;
  if (!invoke) {
    $("probe-status").textContent =
      "Browser preview only — the core check runs inside the Amulator app.";
    return;
  }
  $("probe-status").textContent = "Checking…";
  try {
    const report = await invoke("capability_report");
    $("probe-status").textContent = report.reason;
    $("status-mode").textContent = "Mode: " + report.selected_mode;
    $("modes").replaceChildren(...Object.entries(report.modes).map(([name, m]) => {
      const li = document.createElement("li");
      const state = document.createElement("span");
      state.className = m.available ? "ok" : "no";
      state.textContent = m.available ? "Ready" : "Not ready";
      li.append(LABELS[name] || name, " — ", state);
      if (m.hint) {
        const hint = document.createElement("span");
        hint.className = "hint"; hint.textContent = m.hint; li.append(hint);
      }
      return li;
    }));
    $("dev-json").textContent = JSON.stringify(report, null, 2);
  } catch (err) {
    $("probe-status").textContent = "Check failed: " + err;
  }
});
