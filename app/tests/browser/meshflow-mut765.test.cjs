// Data mesh > Domains > Map (meshflow.js): each domain's card counts its own projects and the products
// they publish (one project, two projects), and only the open project's domain is marked as its own;
// a domain's table marks this project's row and lists each project's own products; a table's lineage
// names the projects that read its product by the product's title, leaves out this project reading
// its own product, and highlights the direction picked.
// The platform and project are mocked; what the person sees is checked.
// Mutation batch 765 (docs/quality/mutation/batch-765.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const MAP = {
  me: "Orders", problem: "",
  domains: [{ id: "sales", name: "Sales", parent_id: null }, { id: "finance", name: "Finance", parent_id: null }],
  projects: [{ name: "Orders", domain_id: "sales", subdomain_id: null, team: "" }, { name: "Billing", domain_id: "sales", subdomain_id: null, team: "" },
    { name: "Close", domain_id: "finance", subdomain_id: null, team: "" }, { name: "Scratch", domain_id: null, subdomain_id: null, team: "" }],
  products: [{ id: "orders.fact", project: "Orders", name: "fact" }, { id: "billing.inv", project: "Billing", name: "Invoices" },
    { id: "fin.close", project: "Close", name: "Close" }],
  links: [{ from: "Billing", product: "orders.fact", to: "Orders" }, { from: "Orders", product: "orders.fact", to: "Orders" }],
};
const entity = (name, layer) => ({ name, layer, source: "", reads: [], owner: "", checks: 0, clean: 0, derive: 0, custom: [], mode: "full", watermark: "", keys: [], columns: [] });

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    meta_project: () => ({
      path: "C:/work/orders", name: "Orders", templates: {},
      layers: [{ name: "gold", lakehouse: "LH_Gold", entities: 1 }],
      entities: [entity("fact_orders", "gold")],
      products: [{ name: "fact", title: "Fact orders 360", access: "public", status: "published", ports: [{ name: "main", entity: "fact_orders" }] }],
      links: [], environments: {}, exceptions: [], key_tables: [], source_systems: [], errors: [], run_order: [], designations: [],
      project: { name: "Orders", domain: "sales", team: "" },
    }),
    mesh_map: () => MAP,
    meta_runs: () => [],
  } });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => { Object.assign(meshFlow, { domain: null, sub: null, layer: null, table: null, dir: "both" }); goMeta("overview"); });
  await page().locator(".mf-domains .mf-domain").first().waitFor();
  app.errors.length = 0;
});

test("each domain card counts its own projects and their products; only this project's domain is marked", { skip }, async () => {
  const card = (name) => page().locator(".mf-domain", { has: page().locator("b.grow", { hasText: new RegExp(`^${name}$`) }) });
  const count = async (name) => (await card(name).locator("span.small:not(.muted-text)").innerText()).trim();
  assert.strictEqual(await count("Sales"), "2 projects · 2 products");
  assert.strictEqual(await count("Finance"), "1 project · 1 product");
  assert.strictEqual(await count("No domain"), "1 project · 0 products");
  assert.strictEqual(await card("Sales").locator(".badge").innerText(), "This project's domain");
  assert.strictEqual(await card("Finance").locator(".badge").count(), 0);
  assert.strictEqual(await card("No domain").locator(".badge").count(), 0);
  assert.deepStrictEqual(await page().locator(".mf-domain.me b.grow").allInnerTexts(), ["Sales"]);
  assert.deepStrictEqual(app.errors, []);
});

test("a domain's table marks this project's row and lists each project's own products", { skip }, async () => {
  await page().locator(".mf-domain", { hasText: "Sales" }).click();
  const row = (name) => page().locator(".mf-projects tbody tr", { has: page().locator("td:first-child b", { hasText: new RegExp(`^${name}$`) }) });
  await row("Orders").waitFor();
  assert.strictEqual(await row("Orders").locator("td").first().locator(".badge").innerText(), "This project");
  assert.strictEqual(await row("Billing").locator("td").first().locator(".badge").count(), 0);
  assert.strictEqual((await row("Orders").locator("td").nth(2).innerText()).trim(), "fact");
  assert.strictEqual((await row("Billing").locator("td").nth(2).innerText()).trim(), "Invoices");
  assert.deepStrictEqual(app.errors, []);
});

test("a table's lineage names the other projects reading its product by title, not this project, and marks the direction picked", { skip }, async () => {
  await page().locator(".mf-domain", { hasText: "Sales" }).click();
  await page().locator(".mf-layers .layer-chip", { hasText: "gold" }).click();
  await page().locator(".mf-layer button", { hasText: "fact_orders" }).click();
  await page().locator(".mf-lineage").waitFor();
  const cols = await page().$$eval(".mf-lineage > div", (d) => d.map((x) => x.innerText.replace(/\s+/g, " ").trim()));
  assert.deepStrictEqual(cols, ["This table fact_orders", "Data products Product Fact orders 360", "Other projects Billing reads Fact orders 360"]);
  const group = page().getByRole("group", { name: "Show" });
  const primary = () => group.locator("button.primary").allInnerTexts();
  assert.deepStrictEqual(await primary(), ["Whole lineage"]);
  await group.getByRole("button", { name: "Only what it reads" }).click();
  await group.locator('button[aria-pressed="true"]', { hasText: "Only what it reads" }).waitFor();
  assert.deepStrictEqual(await primary(), ["Only what it reads"]);
  assert.strictEqual(await group.locator("button.outline").count(), 2);
  assert.deepStrictEqual(app.errors, []);
});
