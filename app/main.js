// Amulator static frontend — no build step, plain ES modules.
// Tauri-ready: served as frontendDist, native window frame owned by the
// shell. This file owns NO session/driver logic (ADR-001). Inside Tauri
// it renders real amulator-core state (capability/MCP/results) via the
// `app_state` command; in a browser it renders labelled sample data.
// Session/settings stay sample until a driver exists. Sample data is
// never presented as live, and core data never keeps a SAMPLE label.

import { MODES, RECENT, SESSION, TESTS, DEVICES, DEV_SAMPLE } from "./sample-data.js";
import {
  modeRows, deviceRows, normalizeResults, devText, statusText, fetchAppState,
} from "./core-state.js";

let coreState = null; // null = browser/sample; object = connected core
let currentTests = TESTS;
let resultsLabel = "sample";

const ROUTES = ["home", "session", "results", "devices", "settings"];
const STATUS_TEXT = {
  home: "Preview · Ready · Sample",
  session: "Preview · Step 3 of 5 · Sample",
  results: "Preview · 1 failed · Sample",
  devices: "No device connected · Sample",
  settings: "Settings · Sample",
};

// macOS gets the native-feel token set; Windows/Linux keep Fluent tokens.
// Detection only restyles content — window controls stay native.
const platform = navigator.userAgentData?.platform ?? navigator.platform ?? "";
if (/mac/i.test(platform)) document.documentElement.dataset.platform = "mac";

const inTauri = "__TAURI_INTERNALS__" in window;

const $ = (id) => document.getElementById(id);
const notice = $("notice");

function showNotice(text) {
  notice.textContent = text; // textContent only: file names are untrusted
  notice.hidden = false;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/* ---------- Routing (hash-based, keyboard friendly) ---------- */

function currentRoute() {
  const route = location.hash.replace("#", "");
  return ROUTES.includes(route) ? route : "home";
}

function renderRoute() {
  const route = currentRoute();
  for (const name of ROUTES) {
    $(`view-${name}`).hidden = name !== route;
  }
  for (const item of document.querySelectorAll(".nav-item")) {
    if (item.dataset.route === route) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  $("status-text").textContent = coreState
    ? statusText(coreState, route)
    : STATUS_TEXT[route];
  document.title = `Amulator — ${route} (sample)`;
}

for (const item of document.querySelectorAll(".nav-item")) {
  item.addEventListener("click", () => {
    location.hash = item.dataset.route;
  });
}
window.addEventListener("hashchange", () => {
  renderRoute();
  $("main").focus({ preventScroll: true });
});

/* ---------- Home / Devices tables ---------- */

function renderModeRows(tbody, rows) {
  tbody.replaceChildren(
    ...rows.map((row) => {
      const tr = document.createElement("tr");
      const name = document.createElement("td");
      name.append(el("strong", null, row.name));
      tr.append(name, el("td", row.stateClass, row.state), el("td", null, row.limit));
      return tr;
    }),
  );
}

renderModeRows($("modes-body"), MODES);
renderModeRows($("devices-body"), DEVICES);

$("recent-list").replaceChildren(
  ...RECENT.map((item) => {
    const li = document.createElement("li");
    const link = el("a", null, item.name);
    link.href = `#${item.route}`;
    li.append(link, el("span", "muted", `— ${item.summary}`));
    return li;
  }),
);

/* ---------- Honest actions: no backend, no fake success ---------- */

$("app-file").addEventListener("change", (event) => {
  const file = event.target.files?.[0];
  if (!file) return;
  showNotice(
    `Selected “${file.name}”. Nothing was checked: this static frontend ` +
      `has no preview engine, emulator, or phone connected${inTauri ? " yet" : ""}. ` +
      "The screens below remain sample data.",
  );
});

$("check-computer").addEventListener("click", async () => {
  if (!inTauri) {
    showNotice(
      "Cannot check this computer from the static frontend. " +
        "Capability probing lives in the core (not connected here); " +
        "the mode table above is sample data.",
    );
    return;
  }
  try {
    applyCoreState(await fetchAppState());
    showNotice(`Checked by the Amulator core: ${coreState.capability.reason}`);
  } catch (err) {
    showNotice(`Core check failed (${err}). Showing previous data; nothing was faked.`);
  }
});

$("rerun-failed").addEventListener("click", () => {
  showNotice(coreState
    ? "No test runner is implemented in the core yet, so nothing was re-run."
    : "No test runner is connected, so nothing was re-run. These results are sample data.");
});

/* ---------- Session (sample state, local only) ---------- */

const stepIcons = { done: "✓", current: "…", todo: "○" };
$("session-steps").replaceChildren(
  ...SESSION.steps.map((step) => {
    const li = el("li", step.state === "done" ? "ok" : step.state === "todo" ? "muted" : null);
    li.append(el("span", null, stepIcons[step.state]), document.createTextNode(step.label));
    if (step.state === "current") li.setAttribute("aria-current", "step");
    return li;
  }),
);
$("session-progress-fill").style.width = `${(SESSION.step / SESSION.totalSteps) * 100}%`;

let paused = false;
$("pause-session").addEventListener("click", (event) => {
  paused = !paused;
  event.currentTarget.textContent = paused ? "Resume" : "Pause";
  event.currentTarget.setAttribute("aria-pressed", String(paused));
  showNotice(paused
    ? "Sample session paused on screen only — no app is running."
    : "Sample session resumed on screen only — no app is running.");
});
$("stop-session").addEventListener("click", () => {
  showNotice("Sample session stopped on screen only — nothing was running. See Results (sample).");
  location.hash = "results";
});

/* ---------- Results: multiple tests, grouped by status ---------- */

const GROUPS = [
  { status: "failed", icon: "✕", label: "failed", open: true },
  { status: "passed", icon: "✓", label: "passed", open: false },
  { status: "not-run", icon: "△", label: "not run", open: false },
];

function testNode(test) {
  const details = el("details", `test test-${test.status}`);
  if (test.status === "failed") details.open = true;
  const summary = el("summary", test.status === "failed" ? "err" : null,
    `${test.status === "failed" ? "✕" : test.status === "passed" ? "✓" : "△"} ${test.name}`);
  details.append(summary, el("div", "test-body", test.detail));
  return details;
}

function renderResults(filter = "") {
  const query = filter.trim().toLowerCase();
  const visible = currentTests.filter((t) => !query || t.name.toLowerCase().includes(query));
  const counts = Object.fromEntries(
    GROUPS.map((g) => [g.status, currentTests.filter((t) => t.status === g.status).length]),
  );
  $("results-summary").textContent = currentTests.length === 0
    ? "No results yet — no test runner is implemented, so nothing has run."
    : `${counts.passed} passed · ${counts.failed} failed · ${counts["not-run"]} not run (${resultsLabel})`;
  $("results-title").textContent =
    counts.failed > 0 ? `✕ ${counts.failed} test failed` : "Results";
  $("results-title").className = counts.failed > 0 ? "err" : "";

  const note = $("results-filter-note");
  note.hidden = !query;
  if (query) note.textContent = `Showing ${visible.length} of ${currentTests.length} ${resultsLabel} tests matching “${filter}”.`;

  $("results-groups").replaceChildren(
    ...GROUPS.map((group) => {
      const tests = visible.filter((t) => t.status === group.status);
      if (tests.length === 0) return document.createDocumentFragment();
      const details = el("details", "test-group");
      details.open = group.open || Boolean(query);
      details.append(
        el("summary", group.status === "failed" ? "err" : null,
          `${group.icon} ${tests.length} ${group.label} (${resultsLabel})`),
        ...tests.map(testNode),
      );
      return details;
    }),
  );
  // Deliberately nothing here touches #dev-details: a failure must
  // never auto-expand developer details (DESIGN-SYSTEM.md).
}

renderResults();

/* ---------- Search filters the sample test list ---------- */

$("search-form").addEventListener("submit", (event) => event.preventDefault());
$("search-input").addEventListener("input", (event) => {
  const value = event.target.value;
  if (value.trim() && currentRoute() !== "results") location.hash = "results";
  renderResults(value);
});

/* ---------- Developer details (collapsed; never auto-expanded) ---------- */

$("dev-mcp").textContent = DEV_SAMPLE.mcp;
$("dev-tree").textContent = DEV_SAMPLE.tree;
$("dev-logs").textContent = DEV_SAMPLE.logs;
$("dev-tokens").textContent = DEV_SAMPLE.tokens;

/* ---------- Core wiring (Tauri only; browser keeps sample) ---------- */

function applyCoreState(state) {
  if (!state) return;
  coreState = state;
  const report = state.capability;
  renderModeRows($("modes-body"), modeRows(report));
  renderModeRows($("devices-body"), deviceRows(report));
  $("modes-state-head").textContent = "State";
  $("devices-state-head").textContent = "State";
  $("home-info").textContent =
    `Connected to the Amulator core. ${report.reason} ` +
    "Preview is not real Android; no session driver or test runner yet, " +
    "so Running and Settings remain sample.";
  $("devices-info").textContent =
    "Live capability check from the core. A real device has no VM snapshots.";
  $("devices-badge").hidden = true;
  currentTests = normalizeResults(state.results);
  resultsLabel = "core";
  $("results-badge").hidden = true;
  $("results-info").textContent = currentTests.length === 0
    ? "Live core state: no results yet. A failure here never opens developer details by itself."
    : "Results from the Amulator core. A failure here never opens developer details by itself.";
  renderResults($("search-input").value);
  const dev = devText(state);
  $("dev-info").textContent =
    "Live core state. MCP runs as a separate headless binary; its tools are stubs until drivers land.";
  for (const [id, label] of [["dev-mcp-head", "MCP"], ["dev-tree-head", "Semantic tree"],
      ["dev-logs-head", "Capability report"], ["dev-tokens-head", "Tokens"]]) {
    $(id).textContent = label;
  }
  $("dev-mcp").textContent = dev.mcp;
  $("dev-tree").textContent = dev.tree;
  $("dev-logs").textContent = dev.logs;
  $("dev-tokens").textContent = dev.tokens;
  // Deliberately nothing here opens #dev-details.
  renderRoute();
}

renderRoute();
if (inTauri) {
  fetchAppState()
    .then(applyCoreState)
    .catch((err) => showNotice(
      `Could not read core state (${err}). Screens remain labelled sample data.`));
}
