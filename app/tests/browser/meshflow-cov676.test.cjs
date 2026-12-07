// Data mesh > Domains > Map (meshflow.js), the paths the other mesh tests leave out: a table that reads
// something outside the project (it shows as a source), lineage two hops down ("Then"), projects in no
// domain or in a domain the catalog doesn't list, a link to a product the catalog doesn't name, the
// domain's All domains and Glossary buttons, and a table's owner, Columns and Open in Design.
// The platform and project are mocked; what the person sees is checked.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const entity = (name, layer, source, reads = [], owner = "") => ({ name, layer, source, reads, owner, checks: 1, clean: 0, derive: 0, custom: [], mode: "full", watermark: "", keys: [], columns: [] });
const MAP = {
  me: "Orders", problem: "",
  domains: [{ id: "sales", name: "Sales", parent_id: null }],
  projects: [{ name: "Orders", domain_id: "sales", subdomain_id: null, team: "" }, { name: "Scratch", domain_id: null, subdomain_id: null, team: "" },
    { name: "Legacy", domain_id: "old-ops", subdomain_id: null, team: "" }],
  products: [],
  links: [{ from: "Legacy", product: "gone.product", to: "Scratch" }],
};

const db = { map: MAP };
let app;
const page = () => app.page;
const mf = () => page().locator(".mf");

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    meta_project: () => ({
      path: "C:/work/orders", name: "Orders", templates: {},
      layers: [{ name: "bronze", lakehouse: "LH_Bronze", entities: 1 }, { name: "silver", lakehouse: "LH_Silver", entities: 1 }, { name: "gold", lakehouse: "LH_Gold", entities: 1 }],
      entities: [entity("raw", "bronze", "landing erp/orders", ["erp.shared_calendar"]), entity("clean", "silver", "", ["raw"], "Dana"), entity("report", "gold", "", ["clean"])],
      products: [], links: [], environments: {}, exceptions: [], key_tables: [], source_systems: [], errors: [], run_order: [], designations: [],
      project: { name: "Orders", domain: "sales", team: "" },
    }),
    mesh_map: () => db.map,
    meta_runs: () => [],
  } });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  db.map = structuredClone(MAP);
  await page().evaluate(() => {
    window.__done = [];
    window.__real = window.__real || {};
    for (const n of ["goPlatform", "columnLineage", "openEntity"]) {
      window.__real[n] ||= window[n];
      window[n] = (...a) => { window.__done.push([n, ...a]); };
    }
  });
  app.errors.length = 0;
});

const show = async (sel) => {
  await page().evaluate(() => { Object.assign(meshFlow, { domain: null, sub: null, layer: null, table: null, dir: "both" }); goMeta("overview"); });
  await page().locator(sel).first().waitFor();
};

test("lineage: a read from outside the project is a source; the second hop down is labelled Then", { skip }, async () => {
  const cols = await page().evaluate(() => {
    const es = [{ name: "raw", reads: ["erp.shared_calendar"], source: "landing erp/orders" }, { name: "clean", reads: ["raw"] }, { name: "report", reads: ["clean"] }];
    return mfLineage(es, [], {}, "raw").map((c) => [c.label, c.items.map((i) => `${i.kind}:${i.name}`)]);
  });
  assert.deepStrictEqual(cols, [
    ["Source", ["source:landing erp/orders", "source:erp.shared_calendar"]],
    ["This table", ["this:raw"]],
    ["Reads it", ["table:clean"]],
    ["Then", ["table:report"]],
  ]);
  assert.deepStrictEqual(app.errors, []);
});

test("projects in no domain get their own card; an unlisted domain and product show by id in the feeds", { skip }, async () => {
  await show(".mf-domains");
  const cards = await mf().locator(".mf-domain b").allInnerTexts();
  assert.ok(cards.includes("Sales") && cards.includes("No domain"), cards.join(", "));
  const feed = mf().locator(".mf-feed");
  assert.strictEqual(await feed.count(), 1);
  assert.match(await feed.innerText(), /^No domain\s*→\s*old-ops\s*gone\.product$/);
  assert.match(await mf().locator(".mf-domain", { hasText: "No domain" }).innerText(), /\d+ projects? · 0 products/);
  assert.deepStrictEqual(app.errors, []);
});

// Legacy's domain (old-ops) isn't in the catalog, and today Legacy shows on no card at all (sent to the owner as a
// UI issue on 12-05). Either fix (a card for old-ops, or counting Legacy under No domain) turns this todo green.
test("a project in a domain the catalog doesn't list still shows on a card", { skip, todo: "Legacy (old-ops) is on no domain card" }, async () => {
  await show(".mf-domains");
  const cards = await mf().locator(".mf-domain b").allInnerTexts();
  const noDomain = await mf().locator(".mf-domain", { hasText: "No domain" }).innerText();
  assert.ok(cards.includes("old-ops") || /2 projects/.test(noDomain), `${cards.join(", ")} | ${noDomain}`);
});

test("a domain's All domains opens Domains, and Glossary opens the platform's glossary", { skip }, async () => {
  await show(".mf-domains");
  await mf().locator(".mf-domain", { hasText: "Sales" }).click();
  await mf().getByRole("button", { name: "Glossary" }).click();
  assert.deepStrictEqual(await page().evaluate(() => window.__done), [["goPlatform", "glossary"]]);
  await mf().getByRole("button", { name: "All domains" }).click();
  await page().waitForFunction(() => state.meta.tab === "domains");
  assert.deepStrictEqual(app.errors, []);
});

test("a table shows its owner, and Columns and Open in Design open that table", { skip }, async () => {
  await show(".mf-domains");
  await mf().locator(".mf-domain", { hasText: "Sales" }).click();
  await mf().getByRole("button", { name: /^silver/ }).click();
  await mf().getByRole("button", { name: "clean", exact: true }).click();
  await mf().locator(".mf-table").waitFor();
  assert.strictEqual(await mf().locator(".mf-table > p").last().innerText(),
    "1 check · owner Dana. Runs, tests and promotion are on the project's Runs, Quality and Deploy tabs.");
  // Picking a table of another layer from the lineage moves to that layer.
  await mf().locator(".mf-lineage").getByRole("button", { name: "report" }).click();
  await page().waitForFunction(() => meshFlow.table === "report" && meshFlow.layer === "gold");
  await mf().getByRole("button", { name: /^Columns/ }).click();
  await mf().getByRole("button", { name: "Open in Design" }).click();
  assert.deepStrictEqual(await page().evaluate(() => window.__done), [["columnLineage", "report"], ["openEntity", "report"]]);
  assert.deepStrictEqual(app.errors, []);
});
