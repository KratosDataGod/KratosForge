// Data mesh > Domains > Map: the "No domain" card opens the projects that haven't joined a domain yet,
// as every other card opens its domain ("" stands for no domain, so it must not read as "no card chosen").
// See harness.cjs for how to run it.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;

const mocks = {
  meta_project: () => { throw new Error("No project is open"); },
  mesh_map: () => ({
    me: "", problem: "",
    domains: [{ id: "sales", name: "Sales", parent_id: null }],
    projects: [{ name: "Orders", domain_id: "sales", subdomain_id: null, team: "Sales data team" },
      { name: "Scratch", domain_id: null, subdomain_id: null, team: "Lab" }],
    products: [], links: [],
  }),
  meta_runs: () => [],
};

before(async () => {
  if (skip) return;
  app = await openApp({ mocks });
  await page().evaluate(() => goMeta("overview"));
  await page().waitForSelector(".mf-domains");
});
after(async () => { if (app) await app.close(); });

test("the No domain card opens the projects without a domain, and the crumbs lead back", { skip }, async () => {
  await page().click('.mf-domain:has-text("No domain")');
  await page().waitForSelector(".mf-projects");
  assert.match(await page().textContent(".mf h2"), /^No domain$/);
  const rows = await page().$$eval(".mf-projects tbody tr", (r) => r.map((x) => x.innerText));
  assert.strictEqual(rows.length, 1);
  assert.match(rows[0], /Scratch/);
  assert.match(await page().textContent(".mf-crumbs"), /Domains\s*\/\s*No domain/);
  assert.strictEqual(await page().$(".mf-domains"), null, "the domain list is no longer drawn");
  await page().click('.mf-crumbs button:has-text("Domains")');
  assert.ok(await page().$(".mf-domains"));
  assert.deepStrictEqual(app.errors, []);
});
