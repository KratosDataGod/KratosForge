// Format code (nbformat.js) beyond nbformat-coverage.test.cjs: a cell the engine can't read is
// reported as an error (an alert, kept in Activity) for Format cell and Format notebook, a format that
// comes back after another notebook was opened says nothing there, and Shift+Alt+F is in the
// Keyboard shortcuts list only on the notebook page. notebook_format is mocked: a source with "#bad"
// can't be read, any other is already formatted.
// Mutation batch 774 (docs/quality/mutation/batch-774.md).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
let gate = null;  // a promise the mock waits on before it answers

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    notebook_format: async ({ sources }) => {
      if (gate) await gate;
      return sources.map((s) => (s.includes("#bad")
        ? { error: "Not formatted, because Python can't read it (line 1: invalid syntax)." }
        : { changed: false, source: s }));
    },
  } });
});
after(async () => { await app?.close(); });

const load = (name, cells) => page().evaluate(({ name, cells }) => {
  const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
  loadIntoState({ name, cells }); state.ribbonTab = "edit"; go("notebook");
}, { name, cells });
const cellEl = (i) => page().locator(".cell").nth(i);
const toast = () => page().locator("#toast");

test("Format cell on a cell Python can't read shows the reason as an error", { skip }, async () => {
  await load("Tidy", [{ type: "code", source: "def f( :  #bad", meta: {} }]);
  await cellEl(0).locator(".cm-content").click();
  await page().keyboard.press("Shift+Alt+F");
  await toast().filter({ hasText: "Python can't read it" }).waitFor();
  assert.strictEqual(await toast().getAttribute("role"), "alert");
  assert.match(await toast().getAttribute("class"), /\berror\b/);
});

test("Format notebook that leaves a cell as written reports it as an error", { skip }, async () => {
  await load("Tidy", [{ type: "code", source: "a = 1", meta: {} }, { type: "code", source: "if :  #bad", meta: {} }]);
  await page().getByRole("button", { name: "Format notebook" }).click();
  await toast().filter({ hasText: "One cell was left as written: cell 2." }).waitFor();
  assert.strictEqual(await toast().getAttribute("role"), "alert");
  assert.match(await toast().getAttribute("class"), /\berror\b/);
});

test("a cell format that answers after another notebook was opened says nothing there", { skip }, async () => {
  await load("First", [{ type: "code", source: "x = 1", meta: {} }]);
  let release;
  gate = new Promise((r) => { release = r; });
  try {
    await page().evaluate(() => { window.__fmt = formatCells([state.notebook.cells[0]]); });
    await load("Second", [{ type: "code", source: "y = 2", meta: {} }]);
    release();
    await page().evaluate(() => window.__fmt);
    assert.doesNotMatch(await toast().textContent(), /already formatted/);
    assert.strictEqual(await page().evaluate(() => state.notebook.name), "Second");
  } finally {
    gate = null;
    release?.();
  }
});

test("Shift+Alt+F is listed in Keyboard shortcuts on the notebook page and not elsewhere", { skip }, async () => {
  const listed = () => page().evaluate(() => {
    shortcutsDialog();
    const text = document.querySelector(".shortcuts-list").textContent;
    closeDialog();
    return text.includes("While editing a code cell: format it");
  });
  await load("Tidy", [{ type: "code", source: "x = 1", meta: {} }]);
  assert.strictEqual(await listed(), true);
  await page().evaluate(() => go("home"));
  await page().waitForFunction(() => state.view === "home");
  assert.strictEqual(await listed(), false);
});
