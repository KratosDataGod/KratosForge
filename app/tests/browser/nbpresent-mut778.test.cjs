// Notebook > View > Present (nbpresent.js) beyond nbpresent-coverage.test.cjs: the slide names its number
// for a screen reader, only S opens the slide strip, Ctrl and Alt keys the browser would act on are
// stopped while presenting, Shift+F5 alone doesn't present, and going to another page while the outputs
// are read doesn't open Present over it. The export page is mocked in notebook_print_page's shape;
// nothing runs.
// Mutation batch 778 (docs/quality/mutation/batch-778.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
let gate = null;  // a promise the export page waits on before it answers

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { save_notebook: () => ({ saved: true }), notebook_syntax: () => [], notebook_dependencies: () => ({ cells: [] }),
    notebook_print_page: async () => {
      if (gate) await gate;
      return { html: "<div class=\"nbfp-cell\"><pre>3 rows</pre></div>" };
    } } });
});
after(async () => { await app?.close(); });
beforeEach(async () => {
  if (skip) return;
  gate = null;
  await page().evaluate(() => { closeNotebookPresent(); closeDialog(); toastClose(); });
  app.errors.length = 0;
});

const DECK = { name: "Deck", cells: [
  { type: "markdown", cell_id: "m1", source: "# Intro\n\nHello.", meta: {} },
  { type: "markdown", cell_id: "m2", source: "## Numbers", meta: {} },
  { type: "markdown", cell_id: "m3", source: "## Close", meta: {} },
] };
async function load(nb = DECK) {
  await page().evaluate((nb) => {
    loadIntoState(structuredClone(nb));
    if (nb.outputs) state.notebook.cells.forEach((c) => { if (c.type === "code") c.outputs = [{ type: "stream", text: "3 rows" }]; });
    state.ribbonTab = "view";
    go("notebook");
  }, nb);
  await page().locator(".cell").first().waitFor();
}
const present = () => page().getByRole("dialog", { name: /presenting$/ });
async function open() {
  await page().getByRole("button", { name: /^Present/ }).click();
  await present().waitFor();
}

test("the slide is named by its number and title for a screen reader", { skip }, async () => {
  await load();
  await open();
  const slide = page().locator(".nbp-slide");
  assert.strictEqual(await slide.getAttribute("aria-label"), "Slide 1 of 3, Intro");
  await page().keyboard.press("ArrowRight");
  assert.strictEqual(await slide.getAttribute("aria-label"), "Slide 2 of 3, Numbers");
});

test("only S opens the slide strip: another letter doesn't", { skip }, async () => {
  await load();
  await open();
  const strip = page().getByRole("navigation", { name: "Slides" });
  await page().keyboard.press("x");
  assert.strictEqual(await strip.isVisible(), false);
  await page().keyboard.press("s");
  await strip.waitFor();
});

test("while presenting, Ctrl+S and Alt+Left are stopped, and Ctrl+C keeps the browser's copy", { skip }, async () => {
  await load();
  // Present stops every key at the window, so this listener goes on first, before Present opens; it
  // reads each key once every handler has had it.
  await page().evaluate(() => {
    window.__keys = [];
    window.addEventListener("keydown", (e) => { if (!["Control", "Alt", "Shift", "Meta"].includes(e.key)) setTimeout(() => window.__keys.push([e.key, e.ctrlKey, e.altKey, e.defaultPrevented]), 0); }, true);
  });
  await open();
  await page().keyboard.press("Control+s");
  await page().keyboard.press("Alt+ArrowLeft");
  await page().keyboard.press("Control+c");
  await page().waitForFunction(() => window.__keys.length === 3);
  assert.deepStrictEqual(await page().evaluate(() => window.__keys), [
    ["s", true, false, true], ["ArrowLeft", false, true, true], ["c", true, false, false]]);
  await present().waitFor();  // still presenting
});

test("Shift+F5 without Ctrl doesn't present the notebook", { skip }, async () => {
  await load();
  await page().locator(".cell").first().click();
  await page().keyboard.press("Shift+F5");
  assert.deepStrictEqual(await page().evaluate(() => [nbPresent.opening, !!nbPresent.root]), [false, false]);
  await page().keyboard.press("Control+Shift+F5");
  await present().waitFor();
});

test("going to another page while the outputs are read doesn't open Present there", { skip }, async () => {
  await load({ name: "Run deck", outputs: true, cells: [
    { type: "markdown", cell_id: "m1", source: "# Results", meta: {} },
    { type: "code", cell_id: "c1", source: "show(df)", meta: {} },
  ] });
  let release;
  gate = new Promise((r) => { release = r; });
  try {
    await page().evaluate(() => { window.__opening = openNotebookPresent(); });
    await page().evaluate(() => go("home"));
    await page().waitForFunction(() => state.view === "home");
    release();
    await page().evaluate(() => window.__opening);
    assert.strictEqual(await present().count(), 0);
    assert.strictEqual(await page().evaluate(() => !!nbPresent.root), false);
  } finally {
    gate = null;
    release?.();
  }
});
