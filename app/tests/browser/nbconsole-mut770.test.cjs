// The scratch console (nbconsole.js): it starts closed, the Scratch button opens it with the focus in
// the box and Close Scratch closes it; Clear waits for something to clear; Shift+Enter runs, while
// Enter or another Shift key doesn't; Up at the start of the box steps back through what ran (a line
// run twice in a row once, the last 50 kept) and Down at the end steps forward to an empty box; Copy
// to a new cell adds what's typed, or else the last line that ran, at the end; a blocked console's
// box can't be typed in; and after a run the kernel is idle, not stopped. start_cell is mocked.
// Mutation batch 770 (docs/quality/mutation/batch-770.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const ran = [];

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    save_notebook: () => ({ saved: true }), notebook_syntax: () => [], kernel_variables: () => [],
    start_cell: ({ code }) => { ran.push(code); return { status: "ok", outputs: [], version: 1 }; },
  } });
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    closeDialog();
    loadIntoState({ name: "Scratch more", cells: [{ type: "code", cell_id: "c1", source: "x = 1", meta: {} }, { type: "code", cell_id: "c2", source: "y = 2", meta: {} }] });
    state.ribbonTab = "view";
    go("notebook");
  });
  await page().locator(".cell .cm-content").first().waitFor();
  ran.length = 0;
  app.errors.length = 0;
});

const pane = () => page().getByRole("complementary", { name: "Scratch" });
const box = () => pane().getByLabel("Scratch input");
const openScratch = async () => {
  await page().evaluate(() => { consoleOf(state.notebook).open = true; renderNotebook(); });
  await box().waitFor();
};
const run = async (code) => {
  const n = await pane().locator(".console-entry").count();
  await box().fill(code);
  await box().press("Shift+Enter");
  await pane().locator(".console-entry").nth(n).getByText("Done, no output.").waitFor();
  await page().waitForFunction(() => document.activeElement?.classList.contains("console-input"));
};
const value = () => box().inputValue();
const caret = (start, end = start) => box().evaluate((el, [s, e]) => el.setSelectionRange(s, e), [start, end]);

test("Scratch starts closed; its button opens it with the focus in the box, and Close Scratch closes it", { skip }, async () => {
  const toggle = page().locator("button[aria-pressed]", { hasText: /^Scratch/ });
  await toggle.waitFor();
  assert.strictEqual(await page().locator(".consolepane").count(), 0);
  assert.strictEqual(await toggle.getAttribute("aria-pressed"), "false");
  await toggle.click();
  await box().waitFor();
  await page().waitForFunction(() => document.activeElement?.classList.contains("console-input"));
  assert.strictEqual(await pane().getByRole("button", { name: "Clear" }).isDisabled(), true, "nothing to clear yet");
  const close = pane().getByRole("button", { name: "Close Scratch" });
  assert.strictEqual(await close.locator("svg").getAttribute("width"), "14");
  await close.click();
  await page().locator(".consolepane").waitFor({ state: "detached" });
  assert.deepStrictEqual(app.errors, []);
});

test("Shift+Enter runs; Enter or another Shift key doesn't, and after a run the kernel is idle", { skip }, async () => {
  await openScratch();
  await box().fill("total = 1");
  await box().press("Shift+KeyA");
  await box().press("Enter");
  assert.deepStrictEqual(ran, []);
  assert.strictEqual(await pane().locator(".console-entry").count(), 0);
  await box().fill("total = 1");
  await run("total = 1");
  assert.deepStrictEqual(ran, ["total = 1"]);
  assert.match(await page().locator(".statusbar .dot").getAttribute("class"), /\bidle\b/);
  assert.deepStrictEqual(app.errors, []);
});

test("Up at the start steps back through what ran, once per line, and Down at the end steps forward to an empty box", { skip }, async () => {
  await openScratch();
  for (const code of ["a1", "a2", "a2", "a3"]) await run(code);
  assert.strictEqual(await value(), "");
  await box().press("ArrowUp");
  assert.strictEqual(await value(), "a3");
  await box().press("ArrowUp");
  assert.strictEqual(await value(), "a2");
  await box().press("ArrowUp");
  assert.strictEqual(await value(), "a1", "a2 ran twice in a row and is kept once");
  await box().press("ArrowUp");
  assert.strictEqual(await value(), "a1", "the oldest line stays");
  // Down only steps from the end of the box.
  await box().press("ArrowDown");
  assert.strictEqual(await value(), "a1");
  await box().press("End");
  await box().press("ArrowDown");
  assert.strictEqual(await value(), "a2");
  await box().press("End");
  assert.strictEqual(await value(), "a2", "only Down steps forward");
  await box().press("End");
  await box().press("ArrowDown");
  assert.strictEqual(await value(), "a3");
  await box().press("End");
  await box().press("ArrowDown");
  assert.strictEqual(await value(), "");
  await box().press("ArrowDown");
  assert.strictEqual(await value(), "");
  // Up only steps from the very start, with nothing selected.
  await box().fill("abc");
  await box().press("ArrowUp");
  assert.strictEqual(await value(), "abc", "the caret at the end moves up");
  await caret(0, 3);
  await box().press("ArrowUp");
  assert.strictEqual(await value(), "abc", "a selection from the start isn't the start");
  await caret(0);
  await box().press("ArrowUp");
  assert.strictEqual(await value(), "a3");
  assert.deepStrictEqual(app.errors, []);
});

test("Up reaches back 50 lines, not more", { skip }, async () => {
  await openScratch();
  for (let i = 1; i <= 51; i++) await run(`n${i}`);
  for (let i = 0; i < 52; i++) await box().press("ArrowUp");
  assert.strictEqual(await value(), "n2");
  assert.deepStrictEqual(app.errors, []);
});

test("Copy to a new cell adds the last line that ran, or what's typed, at the end", { skip }, async () => {
  await page().evaluate(() => { state.selected = state.notebook.cells[0].id; });
  await openScratch();
  await run("first()");
  await run("second()");
  await page().evaluate(() => { state.selected = state.notebook.cells[0].id; });
  await pane().getByRole("button", { name: "Copy to a new cell" }).click();
  await page().waitForFunction(() => state.notebook.cells.length === 3);
  assert.deepStrictEqual(await page().evaluate(() => state.notebook.cells.map((c) => c.source)), ["x = 1", "y = 2", "second()"]);
  await page().evaluate(() => { state.selected = state.notebook.cells[0].id; });
  await box().fill("typed line");
  await pane().getByRole("button", { name: "Copy to a new cell" }).click();
  await page().waitForFunction(() => state.notebook.cells.length === 4);
  assert.strictEqual(await page().evaluate(() => state.notebook.cells[3].source), "typed line");
  assert.deepStrictEqual(app.errors, []);
});

test("a console that can't run here can't be typed in", { skip }, async () => {
  await page().evaluate(() => { state.notebook.compute = "fabric"; });
  await openScratch();
  await pane().getByText("This notebook runs in Fabric", { exact: false }).waitFor();
  assert.strictEqual(await box().isDisabled(), true);
  assert.deepStrictEqual(app.errors, []);
});
