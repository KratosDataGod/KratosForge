// Home's mesh map (meshmap.js): a catalog that can't be read says why, an empty platform says where
// domains come from, a platform with domains but no projects still draws them; the summary line
// counts domains, subdomains, projects, products and links; a subdomain is drawn inside its domain;
// a product's tooltip names who it is open to; and each arrow leaves the product on the side facing
// its reader and ends at the reader's box (a loop on the right for a reader in the same column),
// with a link to a project that isn't drawn left out. mesh_map is mocked.
// Mutation batch 766 (docs/quality/mutation/batch-766.md).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";

const GEOMETRY = {
  me: "orders", problem: "",
  domains: [{ id: "sales", name: "Sales", parent_id: null, owners: "" }, { id: "finance", name: "Finance", parent_id: null, owners: "" },
    { id: "emea", name: "EMEA", parent_id: "sales", owners: "" }],
  projects: [{ name: "orders", domain_id: "sales", team: "" }, { name: "close", domain_id: "finance", team: "" },
    { name: "emea-sales", domain_id: "sales", subdomain_id: "emea", team: "" }],
  products: [{ id: "orders/fact", project: "orders", name: "fact", access: "public", status: "published" },
    { id: "fin/close", project: "close", name: "close_book", access: "private", status: "published" }],
  links: [{ from: "close", product: "orders/fact", to: "orders" }, { from: "emea-sales", product: "orders/fact", to: "orders" },
    { from: "orders", product: "fin/close", to: "close" }, { from: "ghost", product: "orders/fact", to: "orders" }],
};

const SUMMARY = {
  me: "a", problem: "",
  domains: [{ id: "d1", name: "One", parent_id: null, fabric_domain: "f1", owners: "" }, { id: "d2", name: "Two", parent_id: null, owners: "" },
    { id: "d3", name: "Three", parent_id: "d1", owners: "" }],
  projects: [{ name: "a", domain_id: "d1", team: "" }, { name: "b", domain_id: "d2", team: "" }],
  products: [{ id: "a/x", project: "a", name: "x", access: "public", status: "published" },
    { id: "b/y", project: "b", name: "y", access: "domain", status: "published" }],
  links: [{ from: "b", product: "a/x", to: "a" }, { from: "a", product: "b/y", to: "b" }],
};

const db = { map: GEOMETRY, fail: null };
let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { mesh_map: () => { if (db.fail) throw new Error(db.fail); return db.map; } } });
});
after(async () => { await app?.close(); });

// Home is drawn again (not reused from its cache), and the mesh card read again.
const showHome = async (map, fail = null) => {
  Object.assign(db, { map, fail });
  await page().evaluate(() => { homeCache.done = false; go("settings"); });
  await page().evaluate(() => { homeCache.done = false; go("home"); });
  await page().locator(".page.home").first().waitFor();
  app.errors.length = 0;
};

test("each arrow leaves the product on the side facing its reader and ends at the reader's box", { skip }, async () => {
  await showHome(GEOMETRY);
  await page().locator(".mesh-map").waitFor();
  // The subdomain is drawn inside its domain, and a product's tooltip says who it is open to.
  assert.strictEqual(await page().locator(".mesh-domain .mesh-sub .mesh-domain-head b").innerText(), "EMEA");
  assert.deepStrictEqual(await page().locator(".mesh-domains > .mesh-domain > .mesh-domain-head b").allInnerTexts(), ["Sales", "Finance"]);
  assert.strictEqual(await page().locator('[data-product="orders/fact"]').getAttribute("title"), "orders/fact · open to Everyone");
  // Sales and Finance sit side by side, so readers are to the right, to the left and in the same column.
  const check = () => page().evaluate(() => {
    const map = document.querySelector(".mesh-map");
    const base = map.getBoundingClientRect();
    const r = (sel) => map.querySelector(sel).getBoundingClientRect();
    const fact = r('[data-product="orders/fact"]'), close = r('[data-product="fin/close"]');
    const nClose = r('[data-project="close"]'), nOrders = r('[data-project="orders"]'), nEmea = r('[data-project="emea-sales"]');
    const mid = (a) => a.top + a.height / 2 - base.top;
    const head = (b) => b.top + 18 - base.top;
    const X = (x) => x - base.left;
    const want = {};
    // A reader to the right: from the product's right edge to the reader's left edge, pulled at least 40px.
    { const x1 = X(fact.right), x2 = X(nClose.left), bend = Math.max(40, Math.abs(x2 - x1) / 2);
      want["close reads orders/fact"] = [x1, mid(fact), x1 + bend, mid(fact), x2 - bend, head(nClose), x2, head(nClose)]; }
    // A reader in the same column: from the product's right edge round a 36px loop to the reader's right edge.
    { const x1 = X(fact.right), x2 = X(nEmea.right);
      want["emea-sales reads orders/fact"] = [x1, mid(fact), x1 + 36, mid(fact), x2 + 36, head(nEmea), x2, head(nEmea)]; }
    // A reader to the left: from the product's left edge to the reader's right edge.
    { const x1 = X(close.left), x2 = X(nOrders.right), bend = Math.max(40, Math.abs(x2 - x1) / 2);
      want["orders reads fin/close"] = [x1, mid(close), x1 - bend, mid(close), x2 + bend, head(nOrders), x2, head(nOrders)]; }
    const got = {};
    for (const p of document.querySelectorAll(".mesh-links path[marker-end]")) {
      got[p.querySelector("title").textContent] = p.getAttribute("d").match(/-?[\d.]+(e-?\d+)?/g).map(Number);
    }
    const sideBySide = nClose.left >= fact.right && nOrders.right <= close.left;
    const same = Object.keys(got).sort().join("|") === Object.keys(want).sort().join("|")
      && Object.entries(want).every(([k, v]) => v.every((n, i) => Math.abs(n - got[k][i]) < 0.01));
    return { sideBySide, same, want, got };
  });
  // Links are drawn after layout (and again on resize): wait for them to settle.
  let last;
  for (let i = 0; i < 50; i++) {
    last = await check();
    if (last.same) break;
    await page().waitForTimeout(100);
  }
  assert.ok(last.sideBySide, "Sales and Finance are drawn side by side");
  assert.deepStrictEqual(last.got, last.want);
  assert.deepStrictEqual(app.errors, []);
});

test("the summary counts domains, subdomains, projects, products and links", { skip }, async () => {
  await showHome(SUMMARY);
  await page().locator(".mesh-map").waitFor();
  const summary = page().locator("p", { hasText: "Arrows go from a product" });
  assert.strictEqual((await summary.innerText()).trim(),
    "2 domains and 1 subdomain from Fabric, 2 projects, 2 data products, 2 links. Arrows go from a product to the projects that read it.");
  assert.deepStrictEqual(app.errors, []);
});

test("a catalog that can't be read says why", { skip }, async () => {
  await showHome(GEOMETRY, "The catalog is locked by another writer.");
  await page().getByText("The platform's catalog couldn't be read:").waitFor();
  assert.strictEqual((await page().locator("p", { hasText: "couldn't be read" }).innerText()).trim(),
    "The platform's catalog couldn't be read: The catalog is locked by another writer.");
  assert.deepStrictEqual(app.errors, []);
});

test("with nothing on the platform it says where domains come from; domains with no projects are still drawn", { skip }, async () => {
  await showHome({ me: "", problem: "", domains: [], projects: [], products: [], links: [] });
  await page().getByText("No domains yet").waitFor();
  assert.strictEqual(await page().locator(".mesh-map").count(), 0);
  assert.strictEqual(await page().getByText("couldn't be read").count(), 0);
  await showHome({ me: "", problem: "", domains: [{ id: "ops", name: "Operations", parent_id: null, owners: "" }], projects: [], products: [], links: [] });
  await page().locator(".mesh-map").waitFor();
  assert.strictEqual(await page().locator(".mesh-domain", { hasText: "Operations" }).getByText("No projects yet").count(), 1);
  assert.strictEqual(await page().getByText("No domains yet").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});
