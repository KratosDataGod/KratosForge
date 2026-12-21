// Tables and files from the notebook's Explorer (nbdrag.js): the right-click menu opens at the
// pointer; a drop into a cell's editor lands exactly where it's dropped (at the very start, inside a
// line, inside a Python string, between spaces) with the caret after it, a file dropped into SQL is its path, and
// plain text still drops as text; and outside the editors only Explorer items dropped on the cells
// are taken: plain text over a cell isn't, nor an item over the Explorer, while an item dropped
// below the cells adds a cell. The lakehouse listing is mocked; what lands in the notebook is checked.
// Mutation batch 771 (docs/quality/mutation/batch-771.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const LH = { workspace_id: "w1", lakehouse_id: "l1", name: "LH_Bronze", workspace_name: "Dev" };
const CELLS = [
  { type: "code", cell_id: "c1", source: "x = 1", meta: {} },
  { type: "code", cell_id: "c2", source: "%%sql\nSELECT * FROM ", meta: {} },
  { type: "code", cell_id: "c3", source: 'y = ""', meta: {} },
  { type: "code", cell_id: "c4", source: '"note"\nprint(', meta: {} },
  { type: "code", cell_id: "c5", source: "%%sql\n    ", meta: {} },
];
const TABLE = { kind: "table", schema: "dbo", table: "sales" };
const FILE = { kind: "file", path: "Files/raw/orders.csv" };

let app;
const page = () => app.page;
const explorer = () => page().locator(".explorer");
const sources = () => page().evaluate(() => state.notebook.cells.map((c) => c.source));

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    save_notebook: () => ({ saved: true }),
    list_tables: () => ({ dbo: ["sales"] }),
    list_files: () => [{ name: "orders.csv", path: "Files/raw/orders.csv", is_dir: false, size: 2048 }],
  } });
  await page().evaluate(([cells, lh]) => {
    loadIntoState({ name: "Drops", cells, lakehouse: lh });
    state.showExplorer = true;
    state.explorerTab = "data";
    go("notebook");
  }, [CELLS, LH]);
  await explorer().getByRole("button", { name: "Tables" }).click();
  await explorer().getByRole("button", { name: "sales", exact: true }).waitFor();
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate((cells) => {
    closeMenu?.();
    state.notebook.cells.splice(0, state.notebook.cells.length, ...cells.map((c) => cellFrom(structuredClone(c))));
    state.selected = state.notebook.cells[0].id;
    renderNotebook();
  }, CELLS);
  await page().locator(".cell .cm-content").nth(4).waitFor();
  app.errors.length = 0;
});

// A drop into cell i's editor at document position pos (null: the end), as the browser sends one.
const dropAt = (i, pos, data) => page().evaluate(([i, pos, data]) => {
  const view = editors.get(state.notebook.cells[i].id);
  const at = pos === null ? view.state.doc.length : pos;
  const c = view.coordsAtPos(at);
  const dt = new DataTransfer();
  for (const [type, value] of Object.entries(data)) dt.setData(type, value);
  const x = c.left + 0.5, y = (c.top + c.bottom) / 2;
  const target = document.elementFromPoint(x, y);
  target.dispatchEvent(new DragEvent("dragover", { dataTransfer: dt, bubbles: true, cancelable: true, clientX: x, clientY: y }));
  target.dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true, clientX: x, clientY: y }));
}, [i, pos, data]);
const item = (it) => ({ "application/x-kratosforge-data-item": JSON.stringify(it), "text/plain": it.kind === "table" ? `${it.schema}.${it.table}` : it.path });

test("the right-click menu opens at the pointer", { skip }, async () => {
  const sales = explorer().getByRole("button", { name: "sales", exact: true });
  const box = await sales.boundingBox();
  await sales.click({ button: "right", position: { x: 12, y: 6 } });
  const menu = page().locator("#menu");
  await menu.waitFor();
  const m = await menu.boundingBox();
  assert.ok(Math.abs(m.y - (box.y + 6)) < 1, `the menu's top (${m.y}) is at the pointer (${box.y + 6})`);
  await page().keyboard.press("Escape");
  await menu.waitFor({ state: "hidden" });
  assert.deepStrictEqual(app.errors, []);
});

test("a drop lands exactly where it's dropped, with the caret after it", { skip }, async () => {
  await dropAt(0, 0, item(TABLE));
  assert.strictEqual((await sources())[0], '"dbo.sales"x = 1', "at the very start");
  await page().evaluate(() => { const c = state.notebook.cells[0]; editors.get(c.id).dispatch({ changes: { from: 0, to: editors.get(c.id).state.doc.length, insert: "x = 1" } }); });
  await dropAt(0, 1, item(TABLE));
  assert.strictEqual((await sources())[0], 'x"dbo.sales" = 1', "inside a line, the rest of the line stays after it");
  await page().keyboard.type("!");
  assert.strictEqual((await sources())[0], 'x"dbo.sales"! = 1', "the caret is after what was dropped");
  assert.deepStrictEqual(app.errors, []);
});

test("in SQL a file is its path; inside a Python string a name is bare, and after one it is quoted", { skip }, async () => {
  await dropAt(1, null, item(FILE));
  assert.strictEqual((await sources())[1], "%%sql\nSELECT * FROM Files/raw/orders.csv");
  await dropAt(2, 5, item(TABLE));
  assert.strictEqual((await sources())[2], 'y = "dbo.sales"');
  await dropAt(3, null, item(TABLE));
  assert.strictEqual((await sources())[3], '"note"\nprint("dbo.sales"');
  // On a line of spaces a one-line name goes where it's dropped, between them.
  await dropAt(4, 8, item(TABLE));
  assert.strictEqual((await sources())[4], "%%sql\n  dbo.sales  ");
  assert.deepStrictEqual(app.errors, []);
});

test("plain text dropped into a cell still lands as text", { skip }, async () => {
  await dropAt(0, null, { "text/plain": "hello" });
  await page().waitForFunction(() => state.notebook.cells[0].source === "x = 1hello");
  assert.deepStrictEqual(app.errors, []);
});

test("outside the editors only Explorer items on the cells are taken; one dropped below the cells adds a cell", { skip }, async () => {
  const send = (sel, type, data) => page().evaluate(([sel, type, data]) => {
    const target = document.querySelector(sel);
    const out = {};
    for (const kind of ["dragover", "drop"]) {
      const dt = new DataTransfer();
      for (const [t, v] of Object.entries(data)) dt.setData(t, v);
      const ev = new DragEvent(kind, { dataTransfer: dt, bubbles: true, cancelable: true });
      target.dispatchEvent(ev);
      out[kind] = ev.defaultPrevented;
    }
    return out;
  }, [sel, type, data]);
  // Plain text over a cell's gutter: not taken.
  assert.deepStrictEqual(await send(".cell .gutter", "text/plain", { "text/plain": "hello" }), { dragover: false, drop: false });
  // An item over the Explorer: not taken, and no cell is added.
  assert.deepStrictEqual(await send(".explorer", "item", item(TABLE)), { dragover: false, drop: false });
  assert.strictEqual((await sources()).length, 5);
  // An item dropped on the cells' area but on no cell: a cell that loads it, under the selected cell.
  assert.deepStrictEqual(await send(".cells", "item", item(TABLE)), { dragover: true, drop: true });
  assert.deepStrictEqual(await sources(), ["x = 1", 'df = lakehouse.read_table("dbo.sales")\ndf', "%%sql\nSELECT * FROM ", 'y = ""', '"note"\nprint(', "%%sql\n    "]);
  assert.deepStrictEqual(app.errors, []);
});
