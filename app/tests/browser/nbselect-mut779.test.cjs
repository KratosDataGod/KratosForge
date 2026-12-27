// Several selected cells (nbselect.js) beyond nbselect-coverage.test.cjs: Run selected follows the kernel
// going busy and idle, clicking into the current cell's editor ends the selection, deleting the last
// cells moves to the cell before them, Delete typed in the find box isn't the selection's, Shift+Down on
// a ribbon button isn't the selection's, and the selection's keys are listed only on the notebook page.
// Mutation batch 779 (docs/quality/mutation/batch-779.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CELLS = [
  { type: "code", cell_id: "c1", source: "a = 1", meta: {} },
  { type: "code", cell_id: "c2", source: "b = 2", meta: {} },
  { type: "code", cell_id: "c3", source: "c = 3", meta: {} },
  { type: "code", cell_id: "c4", source: "d = 4", meta: {} },
];

let app;
const page = () => app.page;
const cell = (i) => page().locator(".cell").nth(i);
const bar = () => page().locator(".nb-sel-bar");
const gutter = (i, modifiers) => cell(i).locator(".gutter").click({ position: { x: 10, y: 40 }, modifiers });
const sources = () => page().evaluate(() => state.notebook.cells.map((c) => c.source));

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { save_notebook: () => ({ saved: true }) } });
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate((cells) => {
    if (nbFind.open) closeFind();
    nbSel.ids.clear(); nbSel.anchor = null; nbSel.lastD = 0;
    loadIntoState({ name: "Picks", cells: structuredClone(cells) });
    state.kernel = "idle";
    state.ribbonTab = "run";
    go("notebook");
    const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
  }, CELLS);
  await cell(3).waitFor();
  await gutter(0);
  await page().keyboard.press("Escape");
  app.errors.length = 0;
});

test("Run selected is greyed out while the kernel is busy and back when it is idle", { skip }, async () => {
  await gutter(1, ["Shift"]);
  const run = bar().getByRole("button", { name: "Run selected" });
  await run.waitFor();
  assert.strictEqual(await run.isDisabled(), false);
  await page().evaluate(() => setKernel("busy"));
  assert.strictEqual(await run.isDisabled(), true);
  await page().evaluate(() => setKernel("idle"));
  assert.strictEqual(await run.isDisabled(), false);
});

test("clicking into the current cell's editor ends the selection", { skip }, async () => {
  await gutter(2, ["Shift"]);
  await bar().getByText("3 cells selected").waitFor();
  await cell(2).locator(".cm-content").click();
  await bar().waitFor({ state: "detached" });
  assert.strictEqual(await page().locator(".cell.multi").count(), 0);
});

test("deleting the last cells moves to the cell just before them", { skip }, async () => {
  await gutter(2);
  await page().keyboard.press("Escape");
  await gutter(3, ["Shift"]);
  await bar().getByText("2 cells selected").waitFor();
  await bar().getByRole("button", { name: "Delete" }).click();
  await page().waitForFunction(() => state.notebook.cells.length === 2);
  assert.strictEqual(await page().evaluate(() => state.notebook.cells.findIndex((c) => c.id === state.selected)), 1);
});

test("Delete typed in the find box is the box's, not the selected cells'", { skip }, async () => {
  // The find bar sits over the selection bar (both stick to the top), so its text is read, not seen.
  const twoSelected = () => page().waitForFunction(() => document.querySelector(".nb-sel-bar")?.textContent.startsWith("2 cells selected"));
  await page().evaluate(() => openFind(false));
  const box = page().getByLabel("Find in notebook");
  await box.fill("ab");
  await gutter(0);
  await gutter(1, ["Shift"]);
  await twoSelected();
  await box.click();
  await box.press("Home");
  await box.press("Delete");
  assert.strictEqual(await box.inputValue(), "b");
  assert.deepStrictEqual(await sources(), CELLS.map((c) => c.source), "no cell was deleted");
});

test("the several-cells keys are listed in Keyboard shortcuts on the notebook page only", { skip }, async () => {
  const listed = () => page().evaluate(() => {
    shortcutsDialog();
    const text = document.querySelector(".shortcuts-list").textContent;
    closeDialog();
    return text.includes("Add a cell to the selection or take it out");
  });
  assert.strictEqual(await listed(), true);
  await page().evaluate(() => go("home"));
  await page().waitForFunction(() => state.view === "home");
  assert.strictEqual(await listed(), false);
});

test("Shift+Down with the focus on a ribbon button doesn't grow the selection", { skip }, async () => {
  // Focus and key in one step, so a redraw can't take the focus back to the cell in between.
  const where = await page().evaluate(() => {
    const button = document.querySelector(".ribbon button");
    button.focus();
    button.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", shiftKey: true, bubbles: true, cancelable: true }));
    return document.activeElement === button;
  });
  assert.strictEqual(where, true);
  assert.strictEqual(await page().evaluate(() => nbSel.ids.size), 0);
  assert.strictEqual(await bar().count(), 0);
});
