// SAMPLE DATA ONLY. Nothing here came from a device, emulator, preview
// engine, or test run. Every screen that shows this data is labelled
// SAMPLE, and the limits below stay visible on the main surface.
// Browser fallback only: inside Tauri, core `app_state` replaces this
// on Home/Devices/Results/dev-details (see core-state.js).

export const MODES = [
  {
    name: "Preview",
    state: "✓ Ready (sample)",
    stateClass: "ok",
    limit: "Fast preview — not real Android.",
  },
  {
    name: "Full Android",
    state: "△ Cannot run here (sample)",
    stateClass: "warn",
    limit: "Needs hardware virtualization, which is not turned on (sample).",
  },
  {
    name: "My phone",
    state: "○ Not connected (sample)",
    stateClass: "muted",
    limit: "Connect by USB for a real phone. No VM snapshots on a real device.",
  },
];

export const RECENT = [
  { name: "BASE.apk", summary: "1 failed (sample)", route: "results" },
  { name: "TinyB demo", summary: "all passed (sample)", route: "results" },
];

export const SESSION = {
  step: 3,
  totalSteps: 5,
  steps: [
    { label: "Opened app", state: "done" },
    { label: "Typed the expense", state: "done" },
    { label: "Saving the expense…", state: "current" },
    { label: "Check the new balance", state: "todo" },
    { label: "Close the app", state: "todo" },
  ],
};

// Multiple sample tests. Status drives grouping: failed expanded,
// passed collapsed, not-run collapsed (DESIGN-SYSTEM.md).
export const TESTS = [
  {
    id: "expense-amount",
    name: "Expense saves with correct amount",
    status: "failed",
    detail:
      "Expected balance ৳84,731. Got ৳85,231 — the expense did not save. " +
      "Failure screenshot (sample): Save button not reached.",
  },
  { id: "app-opens", name: "App opens", status: "passed", detail: "Home screen shown (sample)." },
  { id: "bangla-text", name: "Bangla text shows correctly", status: "passed", detail: "বাজারে ৫০০ টাকা খরচ rendered (sample)." },
  { id: "balance-adds", name: "Balance adds up", status: "passed", detail: "Cash + bKash = total (sample)." },
  { id: "add-income", name: "Income saves with correct amount", status: "passed", detail: "Balance increased by the income (sample)." },
  { id: "edit-expense", name: "Expense can be edited", status: "passed", detail: "Edited amount replaced the old one (sample)." },
  { id: "delete-expense", name: "Expense can be deleted", status: "passed", detail: "Deleted expense left the list (sample)." },
  { id: "empty-state", name: "Empty month shows a plain message", status: "passed", detail: "No blank screen (sample)." },
  { id: "search-entry", name: "Search finds an entry", status: "passed", detail: "Matching entry listed first (sample)." },
  { id: "date-filter", name: "Date filter narrows the list", status: "passed", detail: "Only the chosen month shown (sample)." },
  { id: "large-amount", name: "Large amount keeps its commas", status: "passed", detail: "৳1,00,000 shown in full (sample)." },
  { id: "offline-save", name: "Saving works with no network", status: "passed", detail: "Saved locally, synced later (sample)." },
  { id: "rotation", name: "Turning the phone keeps typed text", status: "passed", detail: "Draft survived rotation (sample)." },
  { id: "dark-mode", name: "Dark mode text stays readable", status: "passed", detail: "Contrast held (sample)." },
  { id: "back-button", name: "Back button returns to the list", status: "passed", detail: "No lost entry (sample)." },
  {
    id: "camera-scan",
    name: "Camera scan reads a receipt",
    status: "not-run",
    detail: "Not run: no camera in Preview (sample).",
  },
  {
    id: "fingerprint",
    name: "Fingerprint unlock",
    status: "not-run",
    detail: "Not run: needs a real phone (sample).",
  },
];

export const DEVICES = [
  {
    name: "Preview (this computer)",
    state: "✓ Ready (sample)",
    stateClass: "ok",
    limit: "Not real Android; no camera, no fingerprint.",
  },
  {
    name: "Full Android (emulator)",
    state: "△ Cannot run here (sample)",
    stateClass: "warn",
    limit: "Needs hardware virtualization turned on.",
  },
  {
    name: "My phone (USB)",
    state: "○ Not connected (sample)",
    stateClass: "muted",
    limit: "Real device; no VM snapshots.",
  },
];

// Developer details only — shown collapsed in the status bar, never by
// default, and a failure never expands them automatically.
export const DEV_SAMPLE = {
  mcp: [
    "transport: stdio (sample — not connected)",
    "tools/list: 11 tools (sample)",
    "last call: none (sample)",
  ].join("\n"),
  tree: [
    'window "BASE" (sample)',
    '  text "৳85,231"',
    '  button "Save" [not reached]',
  ].join("\n"),
  logs: "[sample] no session log — nothing ran",
  tokens: "Sample only: compact tree ≈ 120 tokens vs full hierarchy ≈ 900 (illustrative, not measured here).",
};
