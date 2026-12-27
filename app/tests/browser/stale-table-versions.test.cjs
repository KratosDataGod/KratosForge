// A new Delta version of a table a cell read marks it Stale (PB-085, deps.js), against the real engine
// for the graph and the runs. notebook_table_versions is answered here: right after a cell runs it
// says the version the cell saw; a later answer with a higher version marks that cell, and the cells
// that use it, Stale. Edits ask again at most every 15 seconds; Run stale cells and coming back to
// the window always ask; nothing is asked before a cell has kept versions; a failed answer keeps the
// versions already known.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const ENGINE = ["start_cell", "poll_cell", "kernel_variables", "kernel_complete", "interrupt_cell", "notebook_dependencies"];
const LH = { workspace_id: "ws-test", lakehouse_id: "lh-test", name: "TestLakehouse" };

// Cell 1 reads dbo.orders (read from the code; the branch never runs, so no lakehouse is opened);
// cell 2 uses its variable; cell 3 stands alone.
const CELLS = [
  { type: "code", cell_id: "t1", source: "orders = None\nif False:\n    orders = spark.read.table(\"orders\")", meta: {} },
  { type: "code", cell_id: "t2", source: "n = orders", meta: {} },
  { type: "code", cell_id: "t3", source: "other = 1", meta: {} },
];

let app;
let version = 4;
let unreachable = false;
const versionCalls = [];
const page = () => app.page;
const asked = () => versionCalls.length;

async function stale() {
  return page().evaluate(() => [...document.querySelectorAll(".cell")].map((el) => el.querySelector(".deps-stale")?.textContent || ""));
}

async function waitForStale(want) {
  await page().waitForFunction((want) => {
    const tags = [...document.querySelectorAll(".cell")].map((el) => el.querySelector(".deps-stale")?.textContent || "");
    return tags.length === want.length && tags.every((t, i) => t === want[i]);
  }, want, { timeout: 15000 }).catch(() => null);
  assert.deepStrictEqual(await stale(), want);
}

const settle = () => page().waitForTimeout(600);  // past the 400 ms edit debounce and the answer

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: {
    notebook_table_versions: (p) => {
      versionCalls.push(p);
      if (unreachable) throw new Error("ConnectionError: OneLake can't be reached");
      return { versions: Object.fromEntries(p.tables.map((t) => [t, version])), problems: {} };
    },
  } });
});

after(async () => { if (app) await app.close(); });

test("nothing is asked before a cell has run and kept the versions it saw", { skip }, async () => {
  await page().evaluate(({ cells, lh }) => {
    loadIntoState({ name: "Stale versions", cells, lakehouse: lh });
    state.showDeps = true;
    state.ribbonTab = "run";
    go("notebook");
  }, { cells: CELLS, lh: LH });
  await page().waitForFunction(() => state.notebook.deps?.graph?.cells?.length === 3, null, { timeout: 15000 });
  await page().evaluate(() => depsCheckVersions(state.notebook, true));
  await page().evaluate(() => window.dispatchEvent(new Event("focus")));
  await settle();
  assert.strictEqual(asked(), 0);
});

test("a cell whose table gets a new version is Stale, with the cells that use it", { skip }, async () => {
  await page().evaluate(() => runAll());
  await page().waitForFunction(() => state.kernel !== "busy" && state.notebook.cells.every((c) => c.ran?.source)
    && state.notebook.cells[0].ran.versions, null, { timeout: 60000 });
  assert.deepStrictEqual(versionCalls[0].tables, ["dbo.orders"], "only the tables the cell reads are asked for");
  assert.deepStrictEqual(versionCalls[0].lakehouse_ref, LH);
  await waitForStale(["", "", ""]);

  version = 5;  // something else wrote the table
  await page().evaluate(() => window.dispatchEvent(new Event("focus")));  // coming back to the window always asks
  await waitForStale(["Stale: dbo.orders has a new version", "Stale: cell 1 is out of date", ""]);
  await page().waitForFunction(() => /^Run stale cells \(2\)/.test(document.querySelector("button[data-deps-run]")?.textContent || ""));
  assert.deepStrictEqual(app.errors, []);
});

test("Run stale cells reads the versions again, then runs the stale cells and clears the tags", { skip }, async () => {
  const from = asked();
  await page().getByRole("button", { name: /^Run stale cells/ }).click();
  await page().waitForFunction(() => state.kernel !== "busy" && state.notebook.cells[0].ran?.versions?.["dbo.orders"] === 5,
    null, { timeout: 60000 });
  assert.ok(asked() > from, "versions were asked for before the run");
  await waitForStale(["", "", ""]);
  assert.deepStrictEqual(app.errors, []);
});

test("an edit asks again at most every 15 seconds; Run stale cells always asks", { skip }, async () => {
  await page().evaluate(() => depsCheckVersions(state.notebook, true));  // the 15 s start now
  await settle();
  const from = asked();
  version = 6;  // moved on, but only a check that asks can see it
  await page().evaluate(() => { state.notebook.cells[2].source = "other = 2"; depsChanged(true); });
  await settle();
  await page().evaluate(() => { state.notebook.cells[2].source = "other = 3"; depsChanged(true); });
  await settle();
  assert.strictEqual(asked(), from, "edits inside 15 seconds don't ask OneLake again");
  assert.strictEqual((await stale())[0], "", "so the new version isn't seen yet");
  // Run stale cells asks at once, finds cell 1's table moved, and runs cells 1 to 3.
  const runsFrom = app.calls.filter((c) => c.method === "start_cell").length;
  await page().getByRole("button", { name: /^Run stale cells/ }).click();
  await page().waitForFunction(() => state.kernel !== "busy" && state.notebook.cells[0].ran?.versions?.["dbo.orders"] === 6
    && state.notebook.cells[2].ran?.source === "other = 3", null, { timeout: 60000 });
  assert.ok(asked() > from);
  assert.strictEqual(app.calls.filter((c) => c.method === "start_cell").length - runsFrom, 3, "cells 1 and 2 (table) and 3 (edited) ran");
  await waitForStale(["", "", ""]);
  // Past the 15 s, an edit asks again.
  await settle();
  const later = asked();
  await page().evaluate(() => { state.notebook.depVersions.at -= 16000; depsChanged(true); });
  await settle();
  assert.strictEqual(asked(), later + 1);
  assert.deepStrictEqual(app.errors, []);
});

test("an unreachable OneLake keeps the versions already known and shows no error", { skip }, async () => {
  version = 7;
  await page().evaluate(() => depsCheckVersions(state.notebook, true));
  await waitForStale(["Stale: dbo.orders has a new version", "Stale: cell 1 is out of date", ""]);
  unreachable = true;
  await page().evaluate(() => depsCheckVersions(state.notebook, true));
  await settle();
  await waitForStale(["Stale: dbo.orders has a new version", "Stale: cell 1 is out of date", ""]);
  assert.strictEqual(await page().evaluate(() => state.notebook.depVersions.versions["dbo.orders"]), 7);
  assert.deepStrictEqual(app.errors, []);
});
