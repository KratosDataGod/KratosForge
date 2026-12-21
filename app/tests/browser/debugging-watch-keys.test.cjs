// Watches in the variables pane (debugging.js) from the keyboard: Enter adds the watch, saves exactly
// that for the notebook, and leaves focus in the box so the next watch can be typed straight away (the
// pane is drawn afresh, which used to drop focus to the page). An empty box adds nothing. The engine's
// watch store is mocked.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
let watches = [];

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    save_notebook: () => ({ saved: true }),
    kernel_variables: () => [],
    notebook_dependencies: () => ({}),
    notebook_debug_get: () => ({ watches, ignore_hidden: [] }),
    notebook_debug_set: (p) => { if (p.watches) watches = p.watches; return { watches, ignore_hidden: [] }; },
  } });
  await page().evaluate(() => {
    loadIntoState({ name: "Watch keys", cells: [{ type: "code", cell_id: "c1", source: "rows = [1, 2]", meta: {} }] });
    state.showVariables = true;
    go("notebook");
  });
  await page().locator(".varpane .dbg-pane").waitFor();
});
after(async () => { await app?.close(); });

test("Enter adds a watch and keeps focus in the box for the next one; an empty box adds nothing", { skip }, async () => {
  const box = () => page().locator(".varpane").getByRole("textbox", { name: "Watch expression" });
  const sets = () => app.calls.filter((c) => c.method === "notebook_debug_set").map((c) => c.params.watches);
  await box().click();
  await page().keyboard.press("Enter");
  assert.deepStrictEqual(sets(), [], "an empty box saves nothing");

  await page().keyboard.type("len(rows)");
  await page().keyboard.press("Enter");
  await page().locator(".varpane .dbg-watch", { hasText: "len(rows)" }).waitFor();
  await page().waitForFunction(() => document.activeElement?.matches(".varpane .dbg-add"));
  assert.strictEqual(await box().inputValue(), "");

  // Straight on to the next watch, without reaching for the mouse.
  await page().keyboard.type("rows[0]");
  await page().keyboard.press("Enter");
  await page().locator(".varpane .dbg-watch", { hasText: "rows[0]" }).waitFor();
  assert.deepStrictEqual(sets(), [["len(rows)"], ["len(rows)", "rows[0]"]]);
  assert.ok(await page().evaluate(() => document.activeElement?.matches(".varpane .dbg-add")));
  assert.deepStrictEqual(app.errors, []);
});

// WR-539: Remove on a watch drew the pane afresh and dropped focus to the page. Focus now goes to the
// next watch's Remove (the last one's when it was the last), then to the box when none is left.
test("removing watches from the keyboard keeps focus in the pane, ending in the box", { skip }, async () => {
  const p = page();
  const box = p.locator(".varpane").getByRole("textbox", { name: "Watch expression" });
  for (const expr of ["a1", "a2", "a3"]) {
    await box.click();
    await p.keyboard.type(expr);
    await p.keyboard.press("Enter");
    await p.locator(".varpane .dbg-watch", { hasText: expr }).waitFor();
  }
  const label = () => p.evaluate(() => document.activeElement?.getAttribute("aria-label"));
  const removed = async (expr) => {
    await p.keyboard.press("Enter");
    await p.locator(".varpane .dbg-watch", { hasText: new RegExp(`^${expr}`) }).waitFor({ state: "detached" });
  };
  await p.getByRole("button", { name: "Remove watch a2" }).focus();
  await removed("a2");
  assert.strictEqual(await label(), "Remove watch a3", "the next one's Remove");
  await removed("a3");
  assert.strictEqual(await label(), "Remove watch a1", "the last one left");
  // The first test's two watches are still there, above a1.
  await removed("a1");
  assert.strictEqual(await label(), "Remove watch rows[0]");
  await removed("rows\\[0\\]");
  assert.strictEqual(await label(), "Remove watch len(rows)");
  await removed("len\\(rows\\)");
  assert.ok(await p.evaluate(() => document.activeElement?.matches(".varpane .dbg-add")), "the box once none is left");
  assert.deepStrictEqual(app.errors, []);
});
