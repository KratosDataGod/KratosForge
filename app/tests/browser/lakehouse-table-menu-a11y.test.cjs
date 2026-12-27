// WR-527: axe on a lakehouse table's menu (WR-526, "New notebook from this table…"). The Lakehouse page's
// tree is opened to a table and its menu is opened two ways, by right-click and by Shift+F10 on the table,
// with the new entry showing; axe's WCAG 2.1 A and AA rules find nothing serious in the menu or in the tree
// row it was opened from (the … button showing), and nothing is written.
// axe-core is pinned in ci.yml (AXE_CORE_VERSION); without it these skip.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = (!playwright && "Playwright is not installed") || (!axeSource && "axe-core is not installed");
const WS = "11111111-2222-3333-4444-555555555555";
const LH = "aaaaaaaa-0000-0000-0000-000000000001";
const WRITES = ["new_notebook", "wizard_create", "create_lakehouse"];

let app;
const page = () => app.page;
const menu = () => page().getByRole("menu");

const mocks = {
  readiness_check: () => [],
  list_tables: () => ({ silver: ["customers", "orders"] }),
  list_files: () => [],
  preview_table: () => ({ columns: [{ name: "order_id", type: "long" }], rows: [[1]], row_count: 1, version: 1 }),
};

before(async () => {
  if (skip) return;
  app = await openApp({ mocks });
  await page().evaluate(({ ws, lh }) => {
    state.settings = { ...(state.settings || {}), show_preview: { value: true } };
    openLakehouse({ workspace_id: ws, workspace_name: "Sales Dev", lakehouse_id: lh, name: "LH_Silver" });
  }, { ws: WS, lh: LH });
  await page().locator(".lakehouse-tree .tree-row", { hasText: "Tables" }).click();
  await page().locator(".lh-table-row", { hasText: "orders" }).waitFor();
});
after(async () => { await app?.close(); });

const row = () => page().locator(".lh-table-row", { hasText: "orders" });

async function closeMenu() {
  await page().keyboard.press("Escape");
  await menu().waitFor({ state: "detached" });
}

test("the menu opened by right-click, and its table row, pass axe", { skip }, async () => {
  await row().hover();
  await row().locator(".tree-row").first().click({ button: "right" });
  await menu().getByRole("menuitem", { name: /New notebook from this table/ }).waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#menu"), []);
  assert.deepStrictEqual(await axeFindings(page(), ".lakehouse-tree"), []);
  await closeMenu();
});

test("the menu opened by Shift+F10 on the table, and its table row, pass axe", { skip }, async () => {
  const table = row().locator(".tree-row").first();
  await table.focus();
  await page().keyboard.press("Shift+F10");
  await menu().getByRole("menuitem", { name: /New notebook from this table/ }).waitFor();
  assert.strictEqual(await table.getAttribute("aria-expanded"), "true");
  assert.deepStrictEqual(await axeFindings(page(), "#menu"), []);
  assert.deepStrictEqual(await axeFindings(page(), ".lakehouse-tree"), []);
  await closeMenu();
  assert.deepStrictEqual(app.calls.filter((c) => WRITES.includes(c.method)), []);
});
