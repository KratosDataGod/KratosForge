// The notebook's actions and next step (nbnext.js), the paths the other notebook tests leave out: why
// each action can't run (no notebook, a run going, a notebook set to run in Fabric, no cell selected),
// Run all, Save, Publish and Run in Fabric when they can, Go to the failed cell, a run that stopped
// early, and the next-step line closing and leaving when nothing is left to suggest.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CELLS = [{ type: "code", cell_id: "c1", source: "a = 1", meta: {} }, { type: "code", cell_id: "c2", source: "1/0", meta: {} }];
const SPIED = ["runAll", "saveNotebook", "publishNotebook", "runInFabric"];

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { save_notebook: () => ({ saved: true }) } });
  await page().evaluate(() => { state.settings = { ...(state.settings || {}), show_preview: { value: true } }; });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(([cells, spied]) => {
    loadIntoState({ name: "Next", cells: structuredClone(cells) });
    for (const c of state.notebook.cells) delete c.status;  // a notebook of the same name may come back as it was left
    delete state.notebook.compute;
    state.kernel = "idle";
    state.selected = null;
    go("notebook");
    window.__done = [];
    window.__real = window.__real || {};
    for (const n of spied) {
      window.__real[n] ||= window[n];
      window[n] = (...a) => { window.__done.push([n, ...a.map((x) => x?.cell_id || x?.name || x)]); };
    }
  }, [CELLS, SPIED]);
  app.errors.length = 0;
});

const done = () => page().evaluate(() => window.__done);
const why = (id, ctx) => page().evaluate(([i, c]) => {
  const s = actionState(i, { ...actionContext(), ...c, nb: c.nb === null ? null : state.notebook });
  return s.available ? true : s.reason;
}, [id, ctx]);

test("each action says why it can't run: no notebook, a run going, Fabric-only, no cell selected", { skip }, async () => {
  for (const id of ["notebook.run_all", "notebook.validate", "notebook.save", "notebook.publish", "notebook.run_in_fabric"]) {
    assert.strictEqual(await why(id, { nb: null }), "Open a notebook first.", id);
  }
  assert.strictEqual(await why("notebook.run_all", { busy: true }), "A run is already going.");
  assert.strictEqual(await why("notebook.run_cell", { busy: true }), "A run is already going.");
  // With no cells there is nothing to select (with cells, the first one counts as selected).
  await page().evaluate(() => { window.__kept = state.notebook.cells; state.notebook.cells = []; });
  assert.strictEqual(await why("notebook.run_cell", {}), "Select a cell first.");
  await page().evaluate(() => { state.notebook.cells = window.__kept; });
  assert.strictEqual(await why("notebook.go_failed", {}), "No cell failed.");
  await page().evaluate(() => { state.notebook.compute = "fabric"; });
  assert.match(await why("notebook.run_cell", {}), /^Fabric runs the whole notebook\. Use Run all/);
  assert.match(await why("notebook.restart_run_all", {}), /^Fabric runs the whole notebook\./);
  assert.strictEqual(await why("notebook.run_all", {}), true);
  assert.deepStrictEqual(app.errors, []);
});

test("Run all, Save, Publish to Fabric workspace and Run in Fabric each run their step", { skip }, async () => {
  for (const id of ["notebook.run_all", "notebook.save", "notebook.publish", "notebook.run_in_fabric"]) {
    await page().evaluate((i) => runAction(i), id);
  }
  assert.deepStrictEqual(await done(), [["runAll"], ["saveNotebook"], ["publishNotebook"], ["runInFabric"]]);
  assert.deepStrictEqual(app.errors, []);
});

test("a failed cell leads the next step, and Go to the failed cell selects it", { skip }, async () => {
  await page().evaluate(() => {
    const nb = state.notebook;
    nb.cells[1].status = "error";
    nb.lastRun = { whole: true, ran: 1, of: 2, seconds: 0.5 };
    refreshNbNextLine(nb);
  });
  const line = page().locator(".nb-next");
  await line.waitFor();
  assert.strictEqual(await line.locator("b").innerText(), "Ran 1 of 2 cells on this PC; the run stopped.");
  assert.strictEqual(await line.locator('[data-recommendation="notebook.failed"]').innerText(), "Cell 2 failed.");
  // A run that stopped early never offers Publish.
  assert.strictEqual(await line.locator('[data-recommendation="notebook.ran_clean"]').count(), 0);
  await line.getByRole("button", { name: "Go to the failed cell" }).click();
  assert.strictEqual(await page().evaluate(() => state.selected === state.notebook.cells[1].id), true);
  assert.deepStrictEqual(app.errors, []);
});

test("Close hides the line until the next run; a redraw with nothing to show removes it", { skip }, async () => {
  await page().evaluate(() => {
    const nb = state.notebook;
    nb.lastRun = { whole: true, ran: 2, of: 2, seconds: 2 };
    refreshNbNextLine(nb);
  });
  const line = page().locator(".nb-next");
  await line.waitFor();
  assert.strictEqual(await line.locator('[data-recommendation="notebook.ran_clean"]').innerText(), "Every cell ran.");
  await line.getByRole("button", { name: "Close" }).click();
  await line.waitFor({ state: "detached" });
  // Drawing again keeps it closed for that same run.
  await page().evaluate(() => refreshNbNextLine(state.notebook));
  assert.strictEqual(await line.count(), 0);
  // A new run shows it again; then the run is forgotten and a redraw takes the line away.
  await page().evaluate(() => { state.notebook.lastRun = { whole: true, ran: 2, of: 2, seconds: 1 }; refreshNbNextLine(state.notebook); });
  await line.waitFor();
  await page().evaluate(() => { state.notebook.lastRun = null; refreshNbNextLine(state.notebook); });
  await line.waitFor({ state: "detached" });
  // On another page nothing is drawn.
  await page().evaluate(() => { go("home"); state.notebook.lastRun = { whole: true, ran: 2, of: 2, seconds: 1 }; refreshNbNextLine(state.notebook); });
  assert.strictEqual(await line.count(), 0);
  assert.deepStrictEqual(app.errors, []);
});
