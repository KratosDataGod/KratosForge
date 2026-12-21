// Keyboard, focus and screen-reader names on the SQL page and an Academy exercise (WR-543..546):
// - WR-543: a result grid's column resize handle is a focusable separator, so it says its width
//   (aria-valuenow, in pixels); axe called it critical (aria-required-attr).
// - WR-544: F2 on a query tab renames it, as double-click does.
// - WR-545: Show a hint puts focus on the hint just shown, not on the page.
// - WR-546: a result view or Explorer view tab chosen from the keyboard keeps focus.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, sqlRunMocks, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const LH = { workspace_id: "ws1", lakehouse_id: "lh1", name: "Sales" };
let app;
const page = () => app.page;
const active = () => page().evaluate(() => (document.activeElement?.getAttribute("aria-label") || document.activeElement?.textContent || "").trim());

before(async () => {
  if (skip) return;
  app = await openApp({
    engine: ["app_settings", "save_app_settings", "academy_catalog", "academy_exercise", "academy_start", "academy_save",
      "academy_run", "academy_validate", "academy_hint", "academy_reset", "academy_readiness", "profile_get", "learn_catalog"],
    mocks: { readiness_check: () => [], list_tables: () => ({ dbo: ["sales"] }), table_columns: () => [{ name: "id", type: "long" }],
      ...sqlRunMocks(() => ({ columns: [{ name: "x", type: "int64" }, { name: "y", type: "string" }], rows: [[1, "a"], [null, "b"]] })) },
  });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
  await page().evaluate((lh) => openSqlQuery(lh), LH);
  await page().waitForSelector(".sql-edit .cm-editor");
});
after(async () => { await app?.close(); });

async function runQuery() {
  await page().locator(".sql-edit .cm-content").click();
  await page().keyboard.press("Control+a");
  await page().keyboard.type("SELECT 1");
  await page().keyboard.press("F5");
  await page().locator(".sql-result-table").waitFor();
}

test("a result column's resize handle says its width, and axe finds nothing serious on the grid (WR-543)", { skip: noAxe }, async () => {
  const p = page();
  await runQuery();
  const handle = p.getByRole("separator", { name: "Width of x" });
  await p.waitForFunction(() => {
    const el = document.querySelector('.sql-result-table [aria-label="Width of x"]');
    return Number(el.getAttribute("aria-valuenow")) === Math.round(el.parentElement.getBoundingClientRect().width);
  });
  assert.deepStrictEqual([await handle.getAttribute("aria-valuemin"), await handle.getAttribute("aria-valuemax")], ["40", "1200"]);
  const before = Number(await handle.getAttribute("aria-valuenow"));
  await handle.focus();
  await p.keyboard.press("ArrowRight");
  assert.strictEqual(Number(await handle.getAttribute("aria-valuenow")), Math.max(40, Math.min(1200, before + 16)));
  assert.strictEqual(await handle.getAttribute("aria-valuetext"), `${Math.max(40, Math.min(1200, before + 16))} pixels`);
  assert.deepStrictEqual(await axeFindings(p, ".sql-result-table"), []);
  assert.deepStrictEqual(app.errors, []);
});

test("F2 on a query tab renames it, and focus comes back to the tab (WR-544)", { skip }, async () => {
  const p = page();
  const tab = p.locator(".sql-tabs [aria-selected=true]");
  assert.match(await tab.getAttribute("aria-keyshortcuts"), /\bF2\b/);
  await tab.focus();
  await p.keyboard.press("F2");
  const box = p.locator("#dialog-root").getByRole("textbox", { name: "Name" });
  await box.waitFor();
  await box.fill("Revenue check");
  await p.keyboard.press("Enter");
  await p.locator("#dialog-root .dialog").waitFor({ state: "detached" });
  await p.waitForFunction(() => document.activeElement?.matches(".sql-tabs [aria-selected=true]"));
  assert.match(await active(), /Revenue check/);
  assert.deepStrictEqual(app.errors, []);
});

test("a result view or Explorer view tab chosen from the keyboard keeps focus (WR-546)", { skip }, async () => {
  const p = page();
  await runQuery();
  const views = p.locator(".sql-views[aria-label='Result views'] [role=tab]");
  assert.ok(await views.count() > 1, "Preview shows more than Results");
  await views.nth(1).focus();
  const name = (await views.nth(1).innerText()).trim();
  await p.keyboard.press("Enter");
  await p.waitForFunction((n) => document.activeElement?.matches(".sql-views [role=tab][aria-selected=true]")
    && document.activeElement.textContent.trim() === n, name);
  await p.locator(".sql-views[aria-label='Result views'] [role=tab]", { hasText: "Results" }).focus();
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => document.activeElement?.matches(".sql-views [role=tab][aria-selected=true]") && document.activeElement.textContent.trim() === "Results");
  // ArrowRight (app.js clicks the next tab while focus is still on this one) keeps focus in the list too.
  await p.keyboard.press("ArrowRight");
  await p.waitForFunction((n) => document.activeElement?.matches(".sql-views [role=tab][aria-selected=true]")
    && document.activeElement.textContent.trim() === n, name);

  const aside = p.locator(".sql-explorer [aria-label='Explorer views'] [role=tab]");
  if (await aside.count() > 1) {
    await aside.nth(1).focus();
    const label = (await aside.nth(1).innerText()).trim();
    await p.keyboard.press("Enter");
    await p.waitForFunction((n) => document.activeElement?.matches(".sql-explorer [role=tab][aria-selected=true]")
      && document.activeElement.textContent.trim() === n, label);
    await p.locator(".sql-explorer [aria-label='Explorer views'] [role=tab]").first().focus();
    await p.keyboard.press("Enter");
    await p.waitForFunction(() => document.activeElement?.matches(".sql-explorer [role=tab][aria-selected=true]"));
    await p.keyboard.press("ArrowRight");
    await p.waitForFunction((n) => document.activeElement?.matches(".sql-explorer [role=tab][aria-selected=true]")
      && document.activeElement.textContent.trim() === n, label);
  }
  assert.ok(await aside.count() > 1, "the Explorer has more than one view here");
  assert.deepStrictEqual(app.errors, []);
});

test("Show a hint puts focus on the hint just shown, then on the next one (WR-545)", { skip }, async () => {
  const p = page();
  await p.evaluate(() => academyOpen("E37"));
  await p.locator("button", { hasText: "Start the exercise" }).click();
  await p.locator("textarea.learn-editor").waitFor();
  await p.locator(".academy-panel [role=tab]", { hasText: "Hints" }).click();
  await p.locator(".academy-panel button", { hasText: "Show a hint" }).focus();
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => document.activeElement?.matches(".learn-hint"));
  assert.match(await p.evaluate(() => document.activeElement.textContent), /^Hint 1 of 3/);
  await p.keyboard.press("Tab");
  assert.strictEqual(await active(), "Show the next hint");
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => document.activeElement?.matches(".learn-hint") && /^Hint 2 of 3/.test(document.activeElement.textContent));
  assert.deepStrictEqual(app.errors, []);
});
