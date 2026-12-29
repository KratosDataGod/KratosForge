// Notebook find (nbfind.js) beyond nbfind-coverage3.test.cjs: with Outputs ticked, a table output that
// has no rows is skipped without breaking the search, the 5,000 cap holds when it is reached in one
// output and the next output has a match too, and typing in another cell keeps the current match in
// the first cell where it was. The count is red only when nothing matches, the bar's step and Replace
// buttons wait for a match, its icons are 14 px, Ctrl+H opens it with the replace row, and closing it
// takes the marks out of the cells. Other Ctrl keys, such as Ctrl+S, keep their own job. No engine calls.
// Mutation batch 773 (docs/quality/mutation/batch-773.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const bar = () => page().locator(".nb-find");
const counted = (text) => page().waitForFunction((t) => document.querySelector(".nb-find-count")?.textContent === t, text);

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { readiness_check: () => [], save_notebook: () => ({ saved: true }) } });
});
after(async () => { if (app) await app.close(); });
beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    if (nbFind.open) closeFind();
    Object.assign(nbFind, { q: "", with: "", regex: false, word: false, matchCase: false, markdown: true, replace: false });  // Outputs: each test ticks the box as it needs
    closeDialog(); toastClose();
  });
  app.errors.length = 0;
});

const load = (cells, outputs = {}) => page().evaluate(([cells, outputs]) => {
  loadIntoState({ name: `Find ${Math.random().toString(36).slice(2, 7)}`, cells: structuredClone(cells) });
  for (const [i, o] of Object.entries(outputs)) Object.assign(state.notebook.cells[i], { outputs: o });
  state.notebook.cells.forEach((c) => { c.meta.outputs_hidden = true; });
  go("notebook");
}, [cells, outputs]).then(() => page().locator(".cells").waitFor());

const openBar = () => page().evaluate(() => openFind());

test("with Outputs ticked, a table output with no rows is skipped and the search still counts", { skip }, async () => {
  await load([{ type: "code", cell_id: "c1", source: "print(total)", meta: {} }],
    { 0: [{ type: "table", columns: ["total"] }, { type: "stream", text: "total 3" }] });
  await openBar();
  await bar().getByLabel("Find in notebook").fill("total");
  await counted("1 of 1");
  await bar().locator("label.nb-find-out input").setChecked(true);
  await counted("1 of 2");
  assert.deepStrictEqual(app.errors, []);
});

test("the 5,000 cap reached in one output holds when the next output has a match too", { skip }, async () => {
  await load([{ type: "code", cell_id: "c1", source: "show()", meta: {} }],
    { 0: [{ type: "stream", text: "x".repeat(6000) }, { type: "stream", text: "x" }] });
  await openBar();
  await bar().locator("label.nb-find-out input").setChecked(true);
  await bar().getByLabel("Find in notebook").fill("x");
  await counted("1 of 5000+");
});

test("typing in another cell keeps the current match in the first cell where it was", { skip }, async () => {
  await load([{ type: "code", cell_id: "c1", source: "total = total + total", meta: {} },
    { type: "code", cell_id: "c2", source: "y = 1", meta: {} }]);
  await openBar();
  await bar().getByLabel("Find in notebook").fill("total");
  await counted("1 of 3");
  await bar().getByRole("button", { name: "Next match" }).click();
  await counted("2 of 3");
  await page().evaluate(() => { window.__counted = nbFind.matches; });
  await page().locator(".cell").nth(1).locator(".cm-content").click();
  await page().keyboard.press("End");
  await page().keyboard.type("0");
  await page().waitForFunction(() => state.notebook.cells[1].source === "y = 10");
  // The bar counts again a moment after typing (a new list of matches); the current one stays.
  await page().waitForFunction(() => nbFind.matches !== window.__counted);
  await counted("2 of 3");
});

test("the count is red only when nothing matches, and the step and Replace buttons wait for a match", { skip }, async () => {
  await load([{ type: "code", cell_id: "c1", source: "total = 1", meta: {} }]);
  await page().evaluate(() => openFind(true));
  const count = bar().locator(".nb-find-count");
  await bar().getByLabel("Find in notebook").fill("nothing here");
  await counted("No results");
  assert.match(await count.getAttribute("class"), /\bbad\b/);
  for (const name of ["Previous match", "Next match", "Replace", "Replace all"]) {
    assert.strictEqual(await bar().getByRole("button", { name, exact: true }).isDisabled(), true, name);
  }
  await bar().getByLabel("Find in notebook").fill("total");
  await counted("1 of 1");
  assert.doesNotMatch(await count.getAttribute("class"), /\bbad\b/);
  for (const name of ["Previous match", "Next match", "Replace", "Replace all"]) {
    assert.strictEqual(await bar().getByRole("button", { name, exact: true }).isDisabled(), false, name);
  }
});

test("the bar's step buttons have 14 px icons", { skip }, async () => {
  await load([{ type: "code", cell_id: "c1", source: "total = 1", meta: {} }]);
  await openBar();
  for (const name of ["Previous match", "Next match"]) {
    const box = await bar().getByRole("button", { name }).locator("svg").boundingBox();
    assert.deepStrictEqual([box.width, box.height], [14, 14], name);
  }
});

test("Ctrl+H opens the bar with its replace row, and closing it takes the marks out of the cells", { skip }, async () => {
  await load([{ type: "code", cell_id: "c1", source: "total = total + 1", meta: {} }]);
  await page().locator(".cell").first().locator(".cm-content").click();
  await page().keyboard.press("Control+h");
  await bar().waitFor();
  assert.match(await bar().getAttribute("class"), /\bwith-replace\b/);
  await bar().getByLabel("Find in notebook").fill("total");
  await counted("1 of 2");
  const marks = page().locator(".cell .nb-find-match");
  assert.strictEqual(await marks.count(), 2);
  await page().keyboard.press("Escape");
  await bar().waitFor({ state: "detached" });
  await page().waitForFunction(() => !document.querySelector(".cell .nb-find-match"));
  assert.strictEqual(await page().evaluate(() => nbFind.open), false);
});

test("Ctrl+S in command mode saves the notebook and doesn't open the find bar", { skip }, async () => {
  await load([{ type: "code", cell_id: "c1", source: "total = 1", meta: {} }]);
  await page().evaluate(() => { state.notebook.dirty = true; });
  await page().locator(".cell").first().locator(".cm-content").click();
  await page().keyboard.press("Escape");
  await page().waitForFunction(() => !document.activeElement.closest(".cm-editor"));
  app.calls.length = 0;
  await page().keyboard.press("Control+s");
  await page().waitForFunction(() => !state.notebook.dirty);
  assert.ok(app.calls.some((c) => c.method === "save_notebook"));
  assert.strictEqual(await bar().count(), 0);
});
