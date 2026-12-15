// Node tests for app/core-state.js pure mapping (no DOM, no Tauri).
// Run: node --test tests/test_core_state.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  modeRows, deviceRows, normalizeResults, devText, fetchAppState,
} from "../app/core-state.js";

const report = {
  selected_mode: "none",
  reason: "No mode viable",
  modes: {
    render: { available: false, blocker: "CAPABILITY_UNSUPPORTED", hint: "Install JRE 17+" },
    emulator: { available: false, blocker: "NO_HARDWARE_VIRT", hint: "Enable virt" },
    device: { available: true, blocker: null, hint: null,
              details: { authorized_serials: ["abc"] } },
  },
};

test("mode rows keep limits and blockers visible", () => {
  const rows = modeRows(report);
  assert.equal(rows.length, 3);
  assert.match(rows[0].state, /CAPABILITY_UNSUPPORTED/);
  assert.equal(rows[0].limit, "Install JRE 17+");
  assert.equal(rows[2].state, "✓ Ready");
  assert.match(modeRows({}).at(0).limit, /not real Android/);
});

test("device rows show connected count, no snapshots limit kept", () => {
  const rows = deviceRows(report);
  assert.match(rows[2].state, /Connected \(1\)/);
  assert.match(rows[2].name, /USB/);
});

test("unknown result status never becomes passed", () => {
  const r = normalizeResults([
    { id: "a", name: "A", status: "passed" },
    { id: "b", name: "B", status: "bogus" },
    { name: "C" },
    null,
  ]);
  assert.deepEqual(r.map((x) => x.status),
    ["passed", "not-run", "not-run", "not-run"]);
  assert.deepEqual(normalizeResults(undefined), []);
});

test("dev text states MCP stub honestly", () => {
  const dev = devText({
    capability: report,
    mcp: { transport: "stdio", protocol_version: "2025-03-26", stub: true,
           tool_count: 11, tools: ["install", "tree"] },
  });
  assert.match(dev.mcp, /stub: yes/);
  assert.match(dev.tree, /no session/);
  assert.match(dev.tokens, /nothing has run/);
});

test("fetchAppState: no Tauri -> null, bad shape -> throw", async () => {
  assert.equal(await fetchAppState({}), null);
  const win = { __TAURI__: { core: { invoke: async () => ({ source: "x" }) } } };
  await assert.rejects(() => fetchAppState(win), /unexpected/);
  const ok = { __TAURI__: { core: { invoke: async (cmd) => {
    assert.equal(cmd, "app_state");
    return { source: "core", capability: report };
  } } } };
  assert.equal((await fetchAppState(ok)).capability.selected_mode, "none");
});
