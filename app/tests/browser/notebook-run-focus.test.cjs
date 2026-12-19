// WR-542: Run all pressed from the keyboard turned itself off as the run started (setKernel), and the
// notebook was drawn afresh, so focus fell to the page and the next Tab started from the top. Focus now
// goes to Cancel while the cells run, so Enter can stop them, and back to Run all when the run ends.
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

test("Run all from the keyboard: focus goes to Cancel while it runs, then back to Run all", { skip }, async () => {
  const p = page();
  await p.locator(".ribbon").getByRole("button", { name: "Run all" }).focus();
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => state.kernel === "busy");
  await p.waitForFunction(() => document.activeElement?.matches(".ribbon [data-stop]"));
  assert.strictEqual(await active(), "Cancel");
  await p.locator(".cell-status", { hasText: "Succeeded" }).nth(1).waitFor({ timeout: 30000 });
  await p.waitForFunction(() => state.kernel !== "busy");
  assert.strictEqual(await active(), "Run all");

  // Enter on Cancel stops the run there, and focus is on Run all again.
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => document.activeElement?.matches(".ribbon [data-stop]"));
  await p.keyboard.press("Enter");
  await p.locator(".cell-status", { hasText: "Cancelled" }).waitFor({ timeout: 30000 });
  await p.waitForFunction(() => state.kernel !== "busy");
  assert.strictEqual(await active(), "Run all");

  // A ribbon tab drawn afresh keeps focus on its tab too.
  await p.locator(".ribbon").getByRole("tab", { name: "Run" }).focus();
  await p.keyboard.press("Enter");
  await p.locator(".ribbon .tab.active", { hasText: "Run" }).waitFor();
  assert.strictEqual(await active(), "Run");
  assert.deepStrictEqual(app.errors, []);
});
