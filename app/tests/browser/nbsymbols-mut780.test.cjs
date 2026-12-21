// Go to definition (F12, nbsymbols.js) beyond notebook-symbols.test.cjs, against the real engine: from a
// use before a later definition in the same cell it goes to the earlier cell's definition, on a
// definition it stays there, and with no definition before the cursor it goes to the first one after.
// An engine that fails is reported as an error. F2's rename box opens at the cursor and counts its
// places in the right words, and F12 is taken by the editor so the window doesn't act on it too.
// Mutation batch 780 (docs/quality/mutation/batch-780.md).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["notebook_symbol", "notebook_syntax"], mocks: { save_notebook: () => ({ saved: true }) } });
});
after(async () => { await app?.close(); });

const load = (sources) => page().evaluate((sources) => {
  if (typeof symHide === "function") symHide();
  const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
  loadIntoState({ name: `Defs ${Math.random()}`, cells: sources.map((source, i) => ({ type: "code", cell_id: `c${i}`, source, meta: {} })) });
  go("notebook");
}, sources).then(() => page().waitForFunction((n) => state.notebook.cells.every((c) => editors.get(c.id)), sources.length));

// Puts the cursor in cell i, just inside the nth `text`.
const cursor = (i, text, nth = 0) => page().evaluate(([i, text, nth]) => {
  const view = editors.get(state.notebook.cells[i].id);
  let at = -1;
  for (let k = 0; k <= nth; k += 1) at = view.state.doc.toString().indexOf(text, at + 1);
  view.focus();
  view.dispatch({ selection: { anchor: at + 1 } });
}, [i, text, nth]);

// After F12: the selected cell's number, the selected text and its line, once the selection moves.
async function wentTo(from) {
  await page().waitForFunction((from) => {
    const view = editors.get(state.selected);
    if (!view) return false;
    const { from: a, to: b } = view.state.selection.main;
    return a !== b && `${state.selected}:${a}` !== from;
  }, from);
  return page().evaluate(() => {
    const view = editors.get(state.selected);
    const { from, to } = view.state.selection.main;
    return `cell ${state.notebook.cells.findIndex((c) => c.id === state.selected) + 1}: ${view.state.sliceDoc(from, to)}@${view.state.doc.lineAt(from).number}`;
  });
}

test("F12 on a use goes to the earlier cell's definition, not one later in the same cell", { skip }, async () => {
  await load(["rate = 2", "print(rate)\nrate = 3"]);
  await cursor(1, "rate");
  await page().keyboard.press("F12");
  assert.strictEqual(await wentTo(""), "cell 1: rate@1");
});

test("F12 on a definition stays on it", { skip }, async () => {
  await load(["rate = 2", "rate = 3\nprint(rate)"]);
  await cursor(1, "rate");
  await page().keyboard.press("F12");
  assert.strictEqual(await wentTo(""), "cell 2: rate@1");
  assert.strictEqual(await page().evaluate(() => state.selected === state.notebook.cells[1].id), true);
});

test("F12 with no definition before the cursor goes to the first one after it", { skip }, async () => {
  await load(["print(rate)", "rate = 2", "rate = 3"]);
  await cursor(0, "rate");
  await page().keyboard.press("F12");
  assert.strictEqual(await wentTo(""), "cell 2: rate@1");
});

test("an engine that fails is reported as an error", { skip }, async () => {
  await load(["rate = 2"]);
  await page().evaluate(() => {
    window.__fdCallReal = window.__fdCall;
    window.__fdCall = async (method, params) => (method === "notebook_symbol"
      ? { error: "The engine stopped." } : window.__fdCallReal(method, params));
  });
  try {
    await cursor(0, "rate");
    await page().keyboard.press("F12");
    await page().locator("#toast", { hasText: "The engine stopped." }).waitFor();
    assert.strictEqual(await page().locator("#toast").getAttribute("role"), "alert");
    assert.match(await page().locator("#toast").getAttribute("class"), /\berror\b/);
  } finally {
    await page().evaluate(() => { window.__fdCall = window.__fdCallReal; });
  }
});

test("F2's rename box opens just under the cursor and counts two places in the right words", { skip }, async () => {
  await load(["rate = 2\nx = 1\ny = 2\nz = 3", "print(rate)"]);
  await cursor(0, "rate");
  await page().keyboard.press("F2");
  const pop = page().locator(".nb-sym");
  await pop.waitFor();
  assert.strictEqual(await pop.locator(".nb-sym-note").innerText(), "Renames 2 places. Enter to rename, Esc to cancel.");
  const [top, below] = await page().evaluate(() => {
    const view = editors.get(state.notebook.cells[0].id);
    return [document.querySelector(".nb-sym").getBoundingClientRect().top, view.coordsAtPos(view.state.selection.main.head).bottom + 4];
  });
  assert.ok(Math.abs(top - below) < 1, `the box's top ${top} is under the cursor's line (${below})`);
  await page().keyboard.press("Escape");
  await pop.waitFor({ state: "hidden" });
});

test("F12 in a Python cell is taken by the editor, so the window doesn't act on it as well", { skip }, async () => {
  await load(["rate = 2", "print(rate)"]);
  await page().evaluate(() => {
    window.__f12 = [];
    document.addEventListener("keydown", (e) => { if (e.key === "F12") window.__f12.push(e.defaultPrevented); });
  });
  await cursor(1, "rate");
  await page().keyboard.press("F12");
  assert.strictEqual(await wentTo(""), "cell 1: rate@1");
  assert.deepStrictEqual(await page().evaluate(() => window.__f12), [true]);
});
