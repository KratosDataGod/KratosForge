// WR-542: Run all pressed from the keyboard turned itself off as the run started (setKernel), and the
// notebook was drawn afresh, so focus fell to the page and the next Tab started from the top. Run all now
// stays focusable while the cells run (aria-disabled, which a screen reader reads as unavailable), so focus
// stays on it and a second Enter (a double press, key repeat) does nothing; Cancel is one Tab away.
// Against the real engine and kernel.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const active = () => page().evaluate(() => {
  const a = document.activeElement;
  return a?.closest(".ribbon") ? a.getAttribute("aria-label") || a.textContent.trim() : a?.matches(".cell") ? "cell" : a?.tagName;
});

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["start_cell", "poll_cell", "interrupt_cell", "kernel_variables", "notebook_dependencies"],
    mocks: { save_notebook: () => ({ saved: true }), notebook_debug_get: () => ({ watches: [], ignore_hidden: [] }) } });
  await page().evaluate(() => {
    loadIntoState({ name: "Run focus", cells: [{ type: "code", cell_id: "f1", source: "import time\ntime.sleep(1.5)\nx = 1", meta: {} },
      { type: "code", cell_id: "f2", source: "y = 2", meta: {} }] });
    go("notebook");
  });
  await page().locator(".cell").first().waitFor();
});
after(async () => { await app?.close(); });

test("Run all from the keyboard keeps focus, and a second Enter while it runs cancels nothing", { skip }, async () => {
  const p = page();
  const runAll = p.locator(".ribbon").getByRole("button", { name: "Run all" });
  await runAll.focus();
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => state.kernel === "busy");
  assert.strictEqual(await active(), "Run all");
  assert.strictEqual(await runAll.getAttribute("aria-disabled"), "true");
  await p.waitForTimeout(100);
  await p.keyboard.press("Enter");  // a double press while the first cell runs
  await p.keyboard.down("Enter"); await p.waitForTimeout(300); await p.keyboard.up("Enter");  // key repeat
  assert.strictEqual(await active(), "Run all");
  await p.locator(".cell-status", { hasText: "Succeeded" }).nth(1).waitFor({ timeout: 30000 });
  await p.waitForFunction(() => state.kernel !== "busy");
  assert.strictEqual(await p.locator(".cell-status", { hasText: "Cancelled" }).count(), 0, "nothing was cancelled");
  assert.strictEqual(await active(), "Run all");
  assert.strictEqual(await runAll.getAttribute("aria-disabled"), null);

  // Cancel is one Tab away, and Enter there stops the run; focus then goes back to Run all.
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => state.kernel === "busy");
  await p.locator(".ribbon [data-stop]").focus();
  await p.keyboard.press("Enter");
  await p.locator(".cell-status", { hasText: "Cancelled" }).first().waitFor({ timeout: 30000 });
  await p.waitForFunction(() => state.kernel !== "busy");
  assert.strictEqual(await active(), "Run all");

  // A ribbon tab drawn afresh keeps focus on its tab too.
  await p.locator(".ribbon").getByRole("tab", { name: "Run" }).focus();
  await p.keyboard.press("Enter");
  await p.locator(".ribbon .tab.active", { hasText: "Run" }).waitFor();
  assert.strictEqual(await active(), "Run");
  assert.deepStrictEqual(app.errors, []);
});
