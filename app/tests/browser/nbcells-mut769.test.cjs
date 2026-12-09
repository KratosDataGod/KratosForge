// Organising cells (nbcells.js): a heading underlined with a single "=" is level 1 and folds up to
// the next level 1 heading; a section's chevron says whether it is open (aria-expanded) at its 14 px
// size; a folded heading that hides nothing has no "hidden" bar; Expand and Collapse all sections keep the
// cells' titles; Rename title starts from the current title; a duplicated empty Markdown cell shows
// as text, not an editor; picking a heading that already shows in the outline leaves the notebook
// saved; and dragging a cell marks only the half of the cell under the pointer (the upper half when
// exactly on the middle), while a table dragged from the Explorer marks no cell and still drops.
// Saving is mocked; what the person sees and what the notebook holds is checked.
// Mutation batch 769 (docs/quality/mutation/batch-769.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CELLS = [
  { type: "markdown", cell_id: "pa", source: "Part A\n=", meta: { heading_collapsed: true, title: "Intro title" } },
  { type: "code", cell_id: "c1", source: "a = 1", meta: {} },
  { type: "markdown", cell_id: "sub", source: "## Sub", meta: {} },
  { type: "code", cell_id: "c2", source: "b = 2", meta: {} },
  { type: "markdown", cell_id: "pb", source: "# Part B", meta: {} },
  { type: "code", cell_id: "c3", source: "c = 3", meta: { title: "Revenue" } },
  { type: "markdown", cell_id: "empty", source: "# Nothing under it", meta: { heading_collapsed: true } },
  { type: "markdown", cell_id: "last", source: "# Last", meta: {} },
  { type: "markdown", cell_id: "blank", source: "", meta: {} },
];

let app;
const page = () => app.page;
const idOf = (cellId) => page().evaluate((cid) => state.notebook.cells.find((c) => c.cell_id === cid).id, cellId);
const cell = async (cid) => page().locator(`[data-cell="${await idOf(cid)}"]`);

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { save_notebook: () => ({ saved: true }) } });
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate((cells) => {
    closeDialog(); closeDialog(); closeMenu?.();
    loadIntoState({ name: "Organise", cells: structuredClone(cells) });
    state.ribbonTab = "view";
    state.showExplorer = true; state.explorerTab = "outline";
    go("notebook");
  }, CELLS);
  await page().locator(".cell").first().waitFor();
  app.errors.length = 0;
});

test("a single = underline is a level 1 heading; chevrons say whether a section is open; an empty fold has no bar", { skip }, async () => {
  const pa = await cell("pa");
  await pa.getByText("3 cells hidden. Click to show.").waitFor();
  assert.strictEqual(await page().locator(".cell").count(), 6, "Part A hides c1, Sub and c2");
  assert.strictEqual(await pa.locator(".section-toggle").getAttribute("aria-expanded"), "false");
  assert.strictEqual(await (await cell("pb")).locator(".section-toggle").getAttribute("aria-expanded"), "true");
  assert.strictEqual(await pa.locator(".section-toggle svg").getAttribute("width"), "14");
  assert.strictEqual(await (await cell("empty")).locator(".section-hidden").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("Expand all and Collapse all sections keep the cells' titles", { skip }, async () => {
  await page().getByRole("button", { name: "Expand all sections" }).click();
  await page().getByRole("button", { name: "Collapse all sections" }).click();
  await page().locator(".cell").first().getByText("Click to show.").waitFor();
  assert.strictEqual(await (await cell("pa")).locator(".cell-title").innerText(), "Intro title");
  assert.strictEqual(await page().evaluate(() => state.notebook.cells.find((c) => c.cell_id === "pa").meta.title), "Intro title");
  assert.deepStrictEqual(app.errors, []);
});

test("Rename title starts from the cell's title", { skip }, async () => {
  const c3 = await cell("c3");
  await c3.locator(".gutter").click({ position: { x: 10, y: 40 } });
  await c3.getByRole("button", { name: "More cell actions" }).click();
  await page().getByRole("menuitem", { name: "Rename title" }).click();
  const input = page().locator(".dialog input");
  await input.waitFor();
  assert.strictEqual(await input.inputValue(), "Revenue");
  await page().evaluate(() => closeDialog());
  assert.deepStrictEqual(app.errors, []);
});

test("a duplicated empty Markdown cell shows as text, not an editor", { skip }, async () => {
  const blank = await cell("blank");
  await blank.locator(".gutter").click({ position: { x: 10, y: 40 } });
  await blank.getByRole("button", { name: "More cell actions" }).click();
  await page().getByRole("menuitem", { name: "Duplicate cell" }).click();
  await page().waitForFunction(() => state.notebook.cells.length === 10);
  const copyId = await page().evaluate(() => state.notebook.cells[9].id);
  const copy = page().locator(`[data-cell="${copyId}"]`);
  await copy.locator(".md-view").waitFor();
  assert.strictEqual(await copy.locator(".md-edit, .cm-editor").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("picking a heading that already shows in the outline leaves the notebook saved", { skip }, async () => {
  const name = page().locator(".crumbs .current, button.current").first();
  await name.waitFor();
  assert.strictEqual(await name.innerText(), "Organise");
  await page().locator(".nb-outline").getByRole("button", { name: "Part B" }).click();
  await page().waitForFunction(async () => state.selected === state.notebook.cells.find((c) => c.cell_id === "pb").id);
  await page().evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  assert.strictEqual(await name.innerText(), "Organise");
  assert.deepStrictEqual(app.errors, []);
});

// Drags are sent as the browser would: a dragover with what is dragged and where the pointer is.
const dragOver = (cellId, where, type = CELL_TYPE, data = "1") => page().evaluate(({ cellId, where, type, data }) => {
  const el = document.querySelector(`[data-cell="${state.notebook.cells.find((c) => c.cell_id === cellId).id}"]`);
  const box = el.getBoundingClientRect();
  const y = where === "top" ? box.top + 4 : where === "bottom" ? box.bottom - 4 : box.top + box.height / 2;
  const dt = new DataTransfer();
  dt.setData(type, data);
  const ev = new DragEvent("dragover", { bubbles: true, cancelable: true, clientX: box.left + 10, clientY: y, dataTransfer: dt });
  el.querySelector(".gutter").dispatchEvent(ev);
  return { y, seen: ev.clientY, marks: [...el.classList].filter((c) => c.startsWith("drop-")) };
}, { cellId, where, type, data });
const CELL_TYPE = "application/x-kratosforge-cell";
const ITEM_TYPE = "application/x-kratosforge-data-item";
const marked = () => page().evaluate(() => [...document.querySelectorAll(".drop-above, .drop-below")]
  .map((el) => [state.notebook.cells.find((c) => String(c.id) === el.dataset.cell)?.cell_id, el.className.match(/drop-\w+/g).join(" ")]));

test("a dragged cell marks only the half of the cell under the pointer, and the upper half on the middle line", { skip }, async () => {
  assert.deepStrictEqual((await dragOver("c3", "top")).marks, ["drop-above"]);
  assert.deepStrictEqual((await dragOver("c3", "bottom")).marks, ["drop-below"]);
  // Moving to another cell clears the mark on the one before.
  await dragOver("pb", "top");
  assert.deepStrictEqual(await marked(), [["pb", "drop-above"]]);
  // Exactly on the middle line counts as the upper half; give the cell a whole-pixel middle first.
  await page().evaluate(() => {
    const el = document.querySelector(`[data-cell="${state.notebook.cells.find((c) => c.cell_id === "c3").id}"]`);
    el.style.height = "100px"; el.style.overflow = "hidden";
    const top = el.getBoundingClientRect().top;
    if (!Number.isInteger(top)) el.style.marginTop = `${Math.ceil(top) - top}px`;
  });
  const mid = await dragOver("c3", "middle");
  assert.ok(Number.isInteger(mid.y) && mid.seen === mid.y, `the pointer is on the middle line (${mid.y}, ${mid.seen})`);
  assert.deepStrictEqual(mid.marks, ["drop-above"]);
  assert.deepStrictEqual(app.errors, []);
});

test("a table dragged from the Explorer marks no cell, and dropping it on a cell adds its load code", { skip }, async () => {
  const item = JSON.stringify({ kind: "table", schema: "dbo", table: "sales" });
  assert.deepStrictEqual((await dragOver("c3", "top", ITEM_TYPE, item)).marks, []);
  assert.deepStrictEqual(await marked(), []);
  await page().evaluate((item) => {
    const el = document.querySelector(`[data-cell="${state.notebook.cells.find((c) => c.cell_id === "c3").id}"]`);
    const box = el.getBoundingClientRect();
    const dt = new DataTransfer();
    dt.setData("application/x-kratosforge-data-item", item);
    el.querySelector(".gutter").dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, clientX: box.left + 10, clientY: box.top + 4, dataTransfer: dt }));
  }, item);
  await page().waitForFunction(() => state.notebook.cells.some((c) => c.source.includes('read_table("dbo.sales")')));
  assert.strictEqual(await page().evaluate(() => state.notebook.cells.length), 10);
  assert.deepStrictEqual(app.errors, []);
});
