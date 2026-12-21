// Workspaces > Power BI: the find box by keyboard (WR-520; see harness.cjs for how to run it). Typing a whole
// name keeps focus and the caret in the box while the list filters on every key; before, the box was moved on
// each redraw and lost focus after the first letter. The chips and the workspace picker keep focus too.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const WS = "d64d74d5-58ab-4882-aedc-a7d2b835b094";
let app;
const page = () => app.page;
const names = () => page().locator(".pbi-list tbody tr td:nth-child(2)").allTextContents();

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      environment: () => ({ python: "Python 3 (test)", user: "dev@contoso.com", tenant: "t1" }),
      list_workspaces: () => [{ id: WS, displayName: "Sales Analytics" }],
      workspace_marks: () => ({ favorites: [], pins: [] }),
      list_items: () => [{ id: "r1", type: "Report", displayName: "fdlt_pc_report" }, { id: "r2", type: "Report", displayName: "fdlt_cloud_report" },
        { id: "d1", type: "Dashboard", displayName: "Executive overview" }],
    },
  });
  await page().waitForSelector("#rail-main .rail-item");
  await page().evaluate(async () => {
    await loadSettings();
    state.user = "dev@contoso.com";
    state.workspaces = null; workspacesPage.items = {};
    Object.assign(pbiPage, { filter: "all", favoritesOnly: false, find: "", workspace: "" });
    go("powerbi");
  });
  await page().locator(".pbi-list").waitFor({ timeout: 10000 });
  app.errors.length = 0;
});

after(async () => { await app?.close(); });

const focus = () => page().evaluate(() => {
  const a = document.activeElement;
  return { label: a?.getAttribute("aria-label") || a?.textContent?.trim(), caret: a?.selectionStart ?? null, value: a?.value ?? null };
});

test("typing a whole name keeps focus and the caret in the find box, and the list narrows on each key", { skip }, async () => {
  await page().getByRole("searchbox", { name: "Find content" }).focus();
  for (const ch of "fdlt_pc_report") {
    await page().keyboard.type(ch);
    const at = await focus();
    assert.strictEqual(at.label, "Find content", `focus left the find box after "${ch}"`);
    assert.strictEqual(at.caret, at.value.length, "the caret isn't at the end");
  }
  assert.strictEqual((await focus()).value, "fdlt_pc_report");
  assert.deepStrictEqual(await names(), ["fdlt_pc_report"]);
  // Editing in the middle keeps the caret where it was too.
  await page().keyboard.press("Home");
  await page().keyboard.press("ArrowRight");
  await page().keyboard.press("Delete");
  const at = await focus();
  assert.deepStrictEqual([at.label, at.value, at.caret], ["Find content", "flt_pc_report", 1]);
  assert.deepStrictEqual(await names(), []);
  await page().keyboard.press("Control+a");
  await page().keyboard.type("report");
  assert.deepStrictEqual((await names()).sort(), ["fdlt_cloud_report", "fdlt_pc_report"]);
  assert.strictEqual((await focus()).label, "Find content");
  assert.deepStrictEqual(app.errors, []);
});

test("a chip pressed by keyboard keeps focus, and so does the workspace picker", { skip }, async () => {
  await page().getByRole("searchbox", { name: "Find content" }).fill("");
  await page().getByRole("searchbox", { name: "Find content" }).focus();
  await page().keyboard.press("Tab");
  await page().keyboard.press("Tab");  // past "All" to the next chip
  const chip = (await focus()).label;
  await page().keyboard.press("Enter");
  assert.strictEqual((await focus()).label, chip, "focus left the chip");
  assert.strictEqual(await page().locator(".pbi-chips button", { hasText: chip }).getAttribute("aria-pressed"), "true");
  const pick = page().getByRole("combobox", { name: "Workspace" });
  await pick.focus();
  await pick.selectOption(WS);
  assert.strictEqual((await focus()).label, "Workspace");
  assert.deepStrictEqual(app.errors, []);
});
