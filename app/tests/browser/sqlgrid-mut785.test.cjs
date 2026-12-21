// The SQL result grid (sqlgrid.js), what the other tests leave unchecked: row numbers on a later page,
// when "No rows match the filters." shows, two grids keeping their own column widths, the arrow keys
// on a width handle, the Copy as menu's groups, Copied notes for one row and for two cells, copying a
// block of columns, moving a column up in Columns..., the histogram's bars, the focused cell's mark,
// a drag that started outside the grid, a click that doesn't scroll the grid, and right-click on a
// row's number, inside the selection and outside it. The grid is drawn into a box with what it calls
// back recorded; what the person sees and what is called back is checked.
// Mutation batch 785 (docs/quality/mutation/batch-785.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const COLUMNS = [{ name: "id", type: "int" }, { name: "name", type: "varchar" }, { name: "doc", type: "varchar" }];
const ROWS = Array.from({ length: 30 }, (_, k) => [k + 1, `n${k + 1}`, `d${k + 1}`]);
const RESULT = { columns: COLUMNS, rows: ROWS, offset: 0, total: 30, all_rows: 30, sort: [] };

let app;
const page = () => app.page;
const box = () => page().locator("#t-box");
const grid = () => box().locator("table.sql-result-table");
const cell = (r, c) => grid().locator(`tbody tr[data-r="${r}"] td[data-c="${c}"]`);
const calls = () => page().evaluate(() => window.__on);
const marked = (cls) => grid().locator(`tbody td.${cls}`).evaluateAll((tds) => tds.map((td) => `${td.parentElement.dataset.r},${td.dataset.c}`));

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {} });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => { closeDialog(); closeDialog(); closeMenu(); document.getElementById("t-box")?.remove(); document.getElementById("t-box2")?.remove(); });
  app.errors.length = 0;
});

// Draws the grid for result r with grid state g (window.__g), recording on.* calls in window.__on.
const draw = (r = RESULT, g = {}, style = "") => page().evaluate(([r, g, style]) => {
  let b = document.getElementById("t-box");
  if (!b) { b = document.createElement("div"); b.id = "t-box"; b.className = "sql-grid"; document.body.prepend(b); }
  b.style.cssText = style;
  window.__g = { id: "g1", sort: [], filters: {}, filterOn: false, filterError: null, ...g };
  window.__on = [];
  const rec = (name) => (...a) => { window.__on.push([name, ...a.map((x) => (x instanceof Element ? x.tagName : x))]); return name === "close" ? false : undefined; };
  const redraw = () => b.replaceChildren(...sqlResultGrid(r, window.__g, { sort: rec("sort"), filter: rec("filter"), select: () => {},
    copy: rec("copy"), open: rec("open"), menu: rec("menu"), close: rec("close") }));
  window.__redraw = redraw;
  redraw();
}, [r, g, style]);

test("a later page numbers its rows from where it starts", { skip }, async () => {
  await draw({ ...RESULT, offset: 20 });
  const nums = await grid().locator("tbody td.i").allInnerTexts();
  assert.deepStrictEqual(nums.slice(0, 3), ["21", "22", "23"]);
});

test("'No rows match the filters.' shows only when filters leave no rows of a result that has some", { skip }, async () => {
  const note = () => box().getByText("No rows match the filters.");
  await draw();
  assert.strictEqual(await note().count(), 0, "rows on the page");
  await draw({ ...RESULT, rows: [], total: 0, all_rows: 0 });
  assert.strictEqual(await note().count(), 0, "an empty result");
  await draw({ columns: COLUMNS, rows: [], offset: 0, total: 0, sort: [] });
  assert.strictEqual(await note().count(), 0, "no count of every row");
  await draw({ ...RESULT, rows: [], total: 0, all_rows: 30 });
  assert.strictEqual(await note().count(), 1, "filtered to nothing");
});

test("two grids keep their own column widths", { skip }, async () => {
  await page().evaluate((r) => {
    for (const id of ["t-box", "t-box2"]) {
      const b = document.createElement("div"); b.id = id; b.className = "sql-grid"; document.body.prepend(b);
      const g = { sort: [], filters: {}, filterOn: false, filterError: null };
      const on = { sort() {}, filter() {}, select() {}, copy() {}, open() {}, menu() {}, close() { return false; } };
      b.replaceChildren(...sqlResultGrid(r, g, on));
    }
  }, RESULT);
  const other = page().locator("#t-box2 table.sql-result-table thead th").nth(1);
  const before = (await other.boundingBox()).width;
  const handle = box().getByRole("separator", { name: "Width of id" });
  await handle.focus();
  for (let k = 0; k < 4; k++) await page().keyboard.press("ArrowRight");
  const mine = (await box().locator("table.sql-result-table thead th").nth(1).boundingBox()).width;
  assert.ok(mine > before + 30, `the sized column is wider (${mine} against ${before})`);
  assert.strictEqual((await other.boundingBox()).width, before, "the other grid's column keeps its width");
});

test("Arrow Right and Arrow Left on a width handle widen and narrow the column by 16 pixels", { skip }, async () => {
  await draw();
  const th = grid().locator("thead th").nth(2);
  const width = async () => (await th.boundingBox()).width;
  const handle = box().getByRole("separator", { name: "Width of name" });
  await handle.focus();
  for (let k = 0; k < 3; k++) await page().keyboard.press("ArrowRight");
  const wide = await width();
  await page().keyboard.press("ArrowRight");
  assert.strictEqual(await width() - wide, 16);
  await page().keyboard.press("ArrowLeft");
  assert.strictEqual(wide - await width(), 0);
});

test("the Copy as menu starts groups at Copy as CSV and at Open value", { skip }, async () => {
  await draw();
  await page().evaluate(() => {
    const table = document.querySelector("#t-box table");
    sqlGridMenu(table.querySelector('tbody td[data-c="0"]'), table, { copy() {}, open() {}, stats() {} });
  });
  assert.deepStrictEqual(await page().locator("#menu .sql-menu-group > span:first-child").allInnerTexts(), ["Copy as CSV", "Open value"]);
  await page().evaluate(() => closeMenu());
});

test("the Copied notes say 1 row, and a selection of two cells is counted", { skip }, async () => {
  const notes = await page().evaluate(() => [
    sqlGridCopiedNote("csv", { rows: [[1]], columns: [{ name: "id" }] }),
    sqlGridCopiedNote("csv", { rows: [[1], [2]], columns: [{ name: "id" }] }),
    sqlGridSelectionNote({ a: { r: 0, c: 0 }, f: { r: 0, c: 1 } }),
    sqlGridSelectionNote({ a: { r: 0, c: 0 }, f: { r: 0, c: 0 } }),
  ]);
  assert.deepStrictEqual(notes, ["Copied 1 row as CSV", "Copied 2 rows as CSV", "1 × 2 cells selected", ""]);
});

test("copying a block takes only its columns", { skip }, async () => {
  const text = await page().evaluate((r) => sqlGridCopyText("cells", r, { a: { r: 0, c: 0 }, f: { r: 1, c: 1 } }), RESULT);
  assert.deepStrictEqual(text.split(/\r?\n/).filter(Boolean).map((l) => l.split("\t")), [["1", "n1"], ["2", "n2"]]);
});

test("Columns... moves a column up one place", { skip }, async () => {
  await draw();
  await page().evaluate((cols) => { sqlColumnsDialog(cols, () => window.__g, () => window.__redraw()); }, COLUMNS);
  const d = page().getByRole("dialog", { name: "Columns" });
  await d.getByRole("button", { name: "Move doc up" }).click();
  await page().waitForFunction(() => document.querySelector("#t-box thead th:nth-child(3)")?.textContent.startsWith("doc"));
  const heads = await grid().locator("thead th").allInnerTexts();
  assert.deepStrictEqual(heads.slice(1).map((t) => t.trim().split(/\s/)[0]), ["id", "doc", "name"]);
  await page().evaluate(() => closeDialog());
});

test("the histogram's tallest bar is full height and the others in proportion", { skip }, async () => {
  const heights = await page().evaluate((cols) => {
    const p = sqlStatsPanel(cols[0], { rows: 6, missing: 0, distinct: 6, min: 1, max: 6, histogram: [2, 4] }, { close: () => {} });
    return [...p.querySelectorAll(".hist span")].map((s) => s.style.height);
  }, COLUMNS);
  assert.deepStrictEqual(heights, ["50%", "100%"]);
});

test("only the focused cell carries the focus mark", { skip }, async () => {
  await draw();
  await grid().focus();
  await page().keyboard.press("ArrowDown");
  await page().keyboard.press("ArrowRight");
  assert.deepStrictEqual(await marked("cur"), ["1,1"]);
});

test("a drag that started outside the grid doesn't select a block", { skip }, async () => {
  // Above the app's own page, so the mouse reaches the grid.
  await draw(RESULT, {}, "position:fixed;top:120px;left:40px;z-index:100000;background:#fff");
  await grid().focus();
  const to = await cell(2, 1).boundingBox();
  await page().mouse.move(20, 100);  // outside the grid
  await page().mouse.down();
  await page().mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 4 });
  await page().mouse.up();
  assert.deepStrictEqual(await marked("sel"), ["0,0"]);
});

test("a click on a cell or a row's number, low in the grid, doesn't scroll it", { skip }, async () => {
  await draw(RESULT, {}, "height:160px;overflow:auto");
  const low = async () => {
    for (let r = 0; r < 30; r++) {
      const b = await grid().locator(`tbody tr[data-r="${r}"]`).boundingBox();
      const view = await box().boundingBox();
      if (b.y + b.height > view.y + view.height && b.y < view.y + view.height - 4) return { r, y: b.y + 2 };
    }
    throw new Error("no row half shown");
  };
  let at = await low();
  const c = await cell(at.r, 1).boundingBox();
  await page().mouse.click(c.x + c.width / 2, at.y);
  assert.deepStrictEqual(await marked("sel"), [`${at.r},1`]);
  assert.strictEqual(await box().evaluate((b) => b.scrollTop), 0, "a cell");
  at = await low();
  const n = await grid().locator(`tbody tr[data-r="${at.r}"] td.i`).boundingBox();
  await page().mouse.click(n.x + n.width / 2, at.y);
  assert.deepStrictEqual(await marked("sel"), [`${at.r},0`, `${at.r},1`, `${at.r},2`]);
  assert.strictEqual(await box().evaluate((b) => b.scrollTop), 0, "a row's number");
});

test("right-click on a row's number or a header asks for no menu", { skip }, async () => {
  await draw();
  await grid().locator('tbody tr[data-r="1"] td.i').click({ button: "right" });
  await grid().locator("thead th").nth(1).click({ button: "right", position: { x: 4, y: 4 } });
  await page().keyboard.press("Escape");
  assert.deepStrictEqual((await calls()).filter((c) => c[0] === "menu"), []);
  assert.deepStrictEqual(app.errors, []);
});

test("right-click inside the selection keeps it; outside, it selects that cell", { skip }, async () => {
  await draw();
  await grid().focus();
  await page().keyboard.press("Shift+ArrowDown");
  await page().keyboard.press("Shift+ArrowRight");
  assert.deepStrictEqual(await marked("sel"), ["0,0", "0,1", "1,0", "1,1"]);
  await cell(1, 1).click({ button: "right" });
  assert.deepStrictEqual(await marked("sel"), ["0,0", "0,1", "1,0", "1,1"]);
  await cell(5, 1).click({ button: "right" });  // below it, in one of its columns
  assert.deepStrictEqual(await marked("sel"), ["5,1"]);
  assert.strictEqual((await calls()).filter((c) => c[0] === "menu").length, 2);
});
