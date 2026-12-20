// "Depends on…" (PB-085, deps.js), against the real engine: with Dependencies on, a code cell's strip
// has a Depends on… button listing the code cells above it. Saving a pick writes the cell's
// meta.depends_on, marks the notebook changed, and the graph shows "Declared to depend on 1"; when
// cell 1 runs again, cell 2 goes stale though nothing in its code uses cell 1. Unticking clears it.
// The first cell has no button (nothing above it). axe finds nothing serious in the dialog.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");
// axe covers dialogs (#1673, ui.test.cjs): the cases below run axe while these are open.
// axe covers dialogs: deps.js:depsPicker

const skip = !playwright && "Playwright is not installed";
const ENGINE = ["start_cell", "poll_cell", "kernel_variables", "kernel_complete", "interrupt_cell", "notebook_dependencies"];

// Cell 1 stands for a load another notebook does; cell 2 uses nothing from it in its code.
const CELLS = [
  { type: "code", cell_id: "d1", source: "loaded = 1", meta: {} },
  { type: "markdown", cell_id: "dm", source: "## Then", meta: {} },
  { type: "code", cell_id: "d2", source: "report = 2", meta: {} },
];

let app;
const page = () => app.page;
const strip = (i) => page().locator(".cell").nth(i).locator(".deps-strip");

async function staleTags() {
  return page().evaluate(() => [...document.querySelectorAll(".cell.code")].map((el) => el.querySelector(".deps-stale")?.textContent || ""));
}

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE });
  await page().evaluate((cells) => {
    loadIntoState({ name: "Depends on", cells });
    state.showDeps = true;
    state.ribbonTab = "run";
    go("notebook");
  }, CELLS);
  await page().waitForFunction(() => state.notebook.deps?.graph?.cells?.length === 2, null, { timeout: 15000 });
});

after(async () => { if (app) await app.close(); });

test("only a cell with code cells above it offers Depends on…", { skip }, async () => {
  assert.strictEqual(await strip(0).getByRole("button", { name: "Depends on…" }).count(), 0);
  assert.strictEqual(await strip(2).getByRole("button", { name: "Depends on…" }).count(), 1);
});

test("the picker lists the code cells above, and Cancel changes nothing", { skip }, async () => {
  await strip(2).getByRole("button", { name: "Depends on…" }).click();
  const dialog = page().locator("#dialog-root .dialog");
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Cell 3 depends on/);
  const boxes = dialog.getByRole("checkbox");
  assert.strictEqual(await boxes.count(), 1);
  assert.match(await dialog.innerText(), /Cell 1 · loaded = 1/);
  await boxes.first().check();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await dialog.waitFor({ state: "detached" });
  assert.strictEqual(await page().evaluate(() => state.notebook.cells[2].meta.depends_on), undefined);
});

test("the dialog has no serious axe findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await strip(2).getByRole("button", { name: "Depends on…" }).click();
  const dialog = page().locator("#dialog-root .dialog");
  await dialog.waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#dialog-root .dialog"), []);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await dialog.waitFor({ state: "detached" });
});

test("a saved pick is declared, and the cell goes stale when the picked cell runs again", { skip }, async () => {
  await page().evaluate(() => { state.notebook.dirty = false; });
  await strip(2).getByRole("button", { name: "Depends on…" }).click();
  const dialog = page().locator("#dialog-root .dialog");
  await dialog.waitFor();
  await dialog.getByRole("checkbox").first().check();
  await dialog.getByRole("button", { name: "Save" }).click();
  await dialog.waitFor({ state: "detached" });
  assert.deepStrictEqual(await page().evaluate(() => state.notebook.cells[2].meta.depends_on), ["d1"]);
  assert.strictEqual(await page().evaluate(() => state.notebook.dirty), true);
  await page().waitForFunction(() => document.querySelectorAll(".cell")[2].querySelector(".deps-strip")?.textContent.includes("Declared to depend on 1"),
    null, { timeout: 15000 });

  await page().evaluate(() => runAll());
  await page().waitForFunction(() => state.kernel !== "busy" && state.notebook.cells.filter((c) => c.type === "code").every((c) => c.ran?.source),
    null, { timeout: 60000 });
  assert.deepStrictEqual(await staleTags(), ["", ""]);
  await page().evaluate(() => runCell(state.notebook.cells[0]));
  await page().waitForFunction(() => document.querySelectorAll(".cell.code")[1]?.querySelector(".deps-stale")?.textContent === "Stale: cell 1 ran again",
    null, { timeout: 30000 });
});

test("unticking every cell clears the declaration", { skip }, async () => {
  await strip(2).getByRole("button", { name: "Depends on…" }).click();
  const dialog = page().locator("#dialog-root .dialog");
  await dialog.waitFor();
  assert.strictEqual(await dialog.getByRole("checkbox").first().isChecked(), true);
  await dialog.getByRole("checkbox").first().uncheck();
  await dialog.getByRole("button", { name: "Save" }).click();
  await dialog.waitFor({ state: "detached" });
  assert.strictEqual(await page().evaluate(() => "depends_on" in state.notebook.cells[2].meta), false);
  await page().waitForFunction(() => !document.querySelectorAll(".cell")[2].querySelector(".deps-strip")?.textContent.includes("Declared"),
    null, { timeout: 15000 });
  assert.deepStrictEqual(app.errors, []);
});
