// A new Delta version of a table a cell read marks it Stale (PB-085, deps.js), against the real engine
// for the graph and the runs. notebook_table_versions is answered here: right after a cell runs it
// says the version the cell saw; a later answer with a higher version marks that cell, and the cells
// that use it, Stale; Run stale cells asks for the versions again before it decides what to run.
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
let versionCalls = [];
let unreachable = false;
const page = () => app.page;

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

test("a cell whose table gets a new version is Stale, with the cells that use it", { skip }, async () => {
  await page().evaluate(({ cells, lh }) => {
    loadIntoState({ name: "Stale versions", cells, lakehouse: lh });
    state.showDeps = true;
    go("notebook");
  }, { cells: CELLS, lh: LH });
  await page().waitForFunction(() => state.notebook.deps?.graph?.cells?.length === 3, null, { timeout: 15000 });
  await page().evaluate(() => runAll());
  await page().waitForFunction(() => state.kernel !== "busy" && state.notebook.cells.every((c) => c.ran?.source)
    && state.notebook.cells[0].ran.versions, null, { timeout: 60000 });
  assert.deepStrictEqual(versionCalls[0].tables, ["dbo.orders"], "only the tables the cell reads are asked for");
  assert.deepStrictEqual(versionCalls[0].lakehouse_ref, LH);
  await waitForStale(["", "", ""]);

  version = 5;  // something else wrote the table
  await page().evaluate(() => depsCheckVersions(state.notebook, true));
  await waitForStale(["Stale: dbo.orders has a new version", "Stale: cell 1 is out of date", ""]);
  assert.deepStrictEqual(app.errors, []);
});

test("Run stale cells reads the versions again, then runs the stale cells and clears the tags", { skip }, async () => {
  const before = versionCalls.length;
  await page().evaluate(() => { state.ribbonTab = "run"; renderNotebook(); });
  await page().waitForFunction(() => /^Run stale cells \(2\)/.test(document.querySelector("button[data-deps-run]")?.textContent || ""));
  await page().getByRole("button", { name: /^Run stale cells/ }).click();
  await page().waitForFunction(() => state.kernel !== "busy" && state.notebook.cells[0].ran?.versions?.["dbo.orders"] === 5,
    null, { timeout: 60000 });
  assert.ok(versionCalls.length > before, "versions were asked for before the run");
  await waitForStale(["", "", ""]);
  assert.deepStrictEqual(app.errors, []);
});

test("an unreachable OneLake marks nothing stale and shows no error", { skip }, async () => {
  unreachable = true;
  version = 9;
  await page().evaluate(() => depsCheckVersions(state.notebook, true));
  await waitForStale(["", "", ""]);
  assert.deepStrictEqual(app.errors, []);
});
