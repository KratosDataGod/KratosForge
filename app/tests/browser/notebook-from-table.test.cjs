// WR-526 (PB-034): "New notebook from this table…" opens the new notebook wizard (wizard.js) from a table.
// Checks, against the real engine's templates (wizard_templates, wizard_preview in wizard.py):
// - a table in a lakehouse's tree has a menu, by right-click and by its … button, with the new entry beside
//   Open in notebook, New SQL query and Copy name
// - the table preview has the same entry beside Open in notebook
// - the wizard opens on the templates that read a table ("Templates that read a table" and "Show all"),
//   says which table it started from, fills in only the table to read (schema.table) and attaches that
//   lakehouse; the table goes through to the cells the review shows
// - a table with no schema is filled in as dbo.<table>
// - Show all brings back every template, with nothing filled in for one that reads no table
// - with preview features hidden, neither entry shows (the wizard is Preview)
// Nothing is created: no test presses Create.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const WS = "11111111-2222-3333-4444-555555555555";
const SILVER = "aaaaaaaa-0000-0000-0000-000000000001";
const FLAT = "aaaaaaaa-0000-0000-0000-000000000002";
const NAMES = { [SILVER]: "LH_Silver", [FLAT]: "LH_Flat" };

let app;
const page = () => app.page;
const dialog = () => page().getByRole("dialog", { name: "New notebook from a template" });
const menu = () => page().getByRole("menu");
const calls = (method) => app.calls.filter((c) => c.method === method);

const mocks = {
  readiness_check: () => [],
  // LH_Flat stands for a lakehouse whose tables come with no schema name.
  list_tables: ({ lakehouse_id }) => (lakehouse_id === SILVER ? { silver: ["customers", "orders"] } : { "": ["orders"] }),
  list_files: () => [],
  preview_table: ({ table }) => ({ columns: [{ name: "order_id", type: "long" }], rows: [[1]], row_count: 1, version: 1, table }),
  new_notebook: () => { throw new Error("not in this test"); },
  wizard_create: () => { throw new Error("not in this test"); },
};

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["wizard_templates", "wizard_preview"], mocks });
});
after(async () => { await app?.close(); });

// The Lakehouse page of one lakehouse, its Tables open; preview features shown or hidden.
async function lakehouse(id, { previews = true } = {}) {
  await page().evaluate(() => { closeMenu(); closeDialog(); });
  await page().locator("#dialog-root .dialog").waitFor({ state: "detached" });
  await page().evaluate(({ ws, id, name, previews }) => {
    state.settings = { ...(state.settings || {}), show_preview: { value: previews } };
    state.tree = {};
    itemPreview.target = null;
    openLakehouse({ workspace_id: ws, workspace_name: "Sales Dev", lakehouse_id: id, name });
  }, { ws: WS, id, name: NAMES[id], previews });
  await page().locator(".lakehouse-tree .tree-row", { hasText: "Tables" }).click();
  await page().locator(".lh-table-row", { hasText: "orders" }).waitFor();
}

const row = (table) => page().locator(".lh-table-row", { hasText: table });
const menuItems = () => menu().getByRole("menuitem").evaluateAll((els) => els.map((e) => e.firstChild.firstChild.textContent));

async function templatesStep() {
  await dialog().waitFor();
  await dialog().locator(".wizard-template").first().waitFor();
}
const groupButtons = () => dialog().getByRole("group", { name: "Template groups" }).getByRole("button").evaluateAll((els) => els.map((e) => e.textContent));
const titles = () => dialog().locator(".wizard-template b").allInnerTexts();
const source = () => dialog().getByLabel("Table to read (schema.table)", { exact: true });

async function pick(title) {
  await dialog().locator(".wizard-template", { hasText: title }).click();
  await dialog().locator('.wizard-steps [aria-current="step"]', { hasText: "2. Inputs and output" }).waitFor();
}

test("right-click on a table offers it beside Open in notebook, and the wizard starts from that table", { skip }, async () => {
  await lakehouse(SILVER);
  await row("orders").locator(".tree-row").first().click({ button: "right" });
  await menu().waitFor();
  assert.deepStrictEqual(await menuItems(),
    ["Preview", "Open in notebook", "New notebook from this table…", "New SQL query", "Copy name"]);
  await menu().getByRole("menuitem", { name: /New notebook from this table/ }).click();
  await templatesStep();

  // The templates that read a table, and a way to see them all.
  const { templates } = await page().evaluate(() => wizardState.templates);
  const reading = templates.filter((t) => t.fields.includes("source"));
  assert.ok(reading.length > 0 && reading.length < templates.length);
  assert.deepStrictEqual(await groupButtons(), [`Templates that read a table ${reading.length}`, `Show all ${templates.length}`]);
  assert.deepStrictEqual(await titles(), reading.map((t) => t.title));
  assert.strictEqual(await dialog().locator(".wizard-from").innerText(), "Starting from silver.orders in LH_Silver (Sales Dev).");

  // Only the table to read is filled in, and the lakehouse is attached.
  await pick("Clean a table");
  assert.strictEqual(await source().inputValue(), "silver.orders");
  assert.strictEqual(await page().locator("#wizard-from-hint").innerText(), "From the table you started from");
  assert.strictEqual(await source().getAttribute("aria-describedby"), "wizard-from-hint");
  for (const label of ["Columns to keep (all when empty)", "Columns that identify a row", "Table to write (schema.table)"]) {
    assert.strictEqual(await dialog().getByLabel(label, { exact: true }).inputValue(), "", `${label} is left empty`);
  }
  assert.match(await dialog().innerText(), /Attached to LH_Silver\. Table names are checked when the notebook runs\./);
  assert.deepStrictEqual(await page().evaluate(() => wizardState.lakehouse),
    { workspace_id: WS, workspace_name: "Sales Dev", lakehouse_id: SILVER, name: "LH_Silver" });

  // The table goes through to the cells the engine writes.
  await dialog().getByLabel("Columns that identify a row", { exact: true }).fill("order_id");
  await dialog().getByLabel("Table to write (schema.table)", { exact: true }).fill("gold.orders");
  await dialog().getByRole("button", { name: "Next: review", exact: true }).click();
  await dialog().locator('.wizard-steps [aria-current="step"]', { hasText: "3. Review" }).or(dialog().locator(".field-error")).waitFor();
  assert.strictEqual(await dialog().locator(".field-error").count(), 0, await dialog().locator(".field-error").allInnerTexts().then(String));
  assert.match(await dialog().locator(".wizard-cells").innerText(), /silver\.orders/);
  assert.strictEqual(calls("wizard_create").length, 0);
});

test("the … button opens the same menu, and so does Shift+F10 on the table", { skip }, async () => {
  await lakehouse(SILVER);
  await row("customers").hover();
  await row("customers").locator(".lh-more").click();
  await menu().waitFor();
  assert.ok((await menuItems()).includes("New notebook from this table…"));
  await page().keyboard.press("Escape");
  await menu().waitFor({ state: "detached" });
  const table = row("customers").locator(".tree-row").first();
  await table.focus();
  await page().keyboard.press("Shift+F10");
  await menu().waitFor();
  assert.strictEqual(await table.getAttribute("aria-expanded"), "true");
  await menu().getByRole("menuitem", { name: /New notebook from this table/ }).click();
  await templatesStep();
  assert.strictEqual(await dialog().locator(".wizard-from b").innerText(), "silver.customers");
});

test("the table preview has the entry beside Open in notebook", { skip }, async () => {
  await lakehouse(SILVER);
  await row("orders").locator(".tree-row").first().click();
  const panel = page().locator(".preview-panel.open");
  await panel.locator(".preview-title .name", { hasText: "silver.orders" }).waitFor();
  const labels = await panel.locator(".preview-actions button").allInnerTexts();
  const at = labels.indexOf("Open in notebook");
  assert.ok(at >= 0);
  assert.match(labels[at + 1], /^New notebook from this table…/);
  await panel.getByRole("button", { name: /New notebook from this table/ }).click();
  await templatesStep();
  await pick("Profile a table");
  assert.strictEqual(await source().inputValue(), "silver.orders");
});

test("a table with no schema is filled in as dbo.<table>", { skip }, async () => {
  await lakehouse(FLAT);
  await row("orders").locator(".tree-row").first().click({ button: "right" });
  await menu().getByRole("menuitem", { name: /New notebook from this table/ }).click();
  await templatesStep();
  assert.strictEqual(await dialog().locator(".wizard-from").innerText(), "Starting from dbo.orders in LH_Flat (Sales Dev).");
  await pick("Clean a table");
  assert.strictEqual(await source().inputValue(), "dbo.orders");
  await row("orders").count();  // the page is still there behind the dialog
});

test("Show all brings back every template, with nothing filled in for one that reads no table", { skip }, async () => {
  await lakehouse(SILVER);
  await row("orders").locator(".tree-row").first().click({ button: "right" });
  await menu().getByRole("menuitem", { name: /New notebook from this table/ }).click();
  await templatesStep();
  const { templates } = await page().evaluate(() => wizardState.templates);
  await dialog().getByRole("button", { name: /^Show all/ }).click();
  assert.deepStrictEqual(await titles(), templates.map((t) => t.title));
  const other = templates.find((t) => !t.fields.includes("source"));
  await pick(other.title);
  assert.deepStrictEqual(await page().evaluate(() => wizardState.values.source), undefined);
  assert.strictEqual(await page().locator("#wizard-from-hint").count(), 0);
  // Back and a template that reads a table: filled in again.
  await dialog().getByRole("button", { name: "Back", exact: true }).click();
  await pick("Clean a table");
  assert.strictEqual(await source().inputValue(), "silver.orders");
});

test("with preview features hidden, neither entry shows", { skip }, async () => {
  await lakehouse(SILVER, { previews: false });
  await row("orders").locator(".tree-row").first().click({ button: "right" });
  await menu().waitFor();
  assert.deepStrictEqual(await menuItems(), ["Open in notebook", "New SQL query", "Copy name"]);
  await page().keyboard.press("Escape");
  await page().evaluate(() => { selectPreview({ kind: "table", schema: "silver", table: "orders",
    ref: state.lakehouseView }); });
  const buttons = await page().locator(".preview-actions button").allInnerTexts().catch(() => []);
  assert.ok(!buttons.some((b) => b.includes("New notebook from this table")));
});
