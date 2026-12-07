// Data mesh > Home (mesh-home.js): the view chosen last time on this PC is the one it opens on, drawn
// as on; an answer that comes back after you moved to another tab doesn't put Home's views on that
// tab; and an answer from an earlier drawing of Home doesn't replace the newer one's line.
// mesh_home is mocked, and held back where a test needs it late.
// Mutation batch 768 (docs/quality/mutation/batch-768.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const TEAM = () => ({
  project: { name: "orders" },
  products: [{ id: "sales/orders", name: "orders", version: "", status: "published", owners: ["olu@contoso.com"], readers: [], needs: [] }],
  waiting: [], asks: [], depends: [], follows_known: false, reviews_due: 0, reviews_known: true,
});
const ORG = () => ({ totals: { domains: 0, products: 0, two_owners: 0, reviews_due: 0, waiting: 0, stale: 0 }, domains: [], stale: [], stale_days: 7 });

const db = { project: null, hold: null };
let app;
const page = () => app.page;
const seg = () => page().locator(".mesh-views .seg button");

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    meta_project: () => ({ path: "", default_path: "C:/work/new", presets: {} }),
    platform_requests: () => [],
    mesh_home: async ({ view: v }) => {
      const project = db.project;  // as it was when asked
      const hold = db.hold;
      db.hold = null;
      if (hold) await hold;
      return { view: v, me: { user: "chris@contoso.com", admin: true }, project, incidents_read: false, problems: [], team: TEAM(), oncall: null, org: ORG() };
    },
  } });
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  Object.assign(db, { project: { name: "orders", domain: "sales", team: "" }, hold: null });
  await page().evaluate(() => { try { localStorage.removeItem("fd.meshHome"); } catch { /* none */ } });
  app.errors.length = 0;
});

// A held answer: the test lets it go.
const holdNext = () => { let go; db.hold = new Promise((r) => { go = r; }); return () => go(); };
// After a let-go answer, one more call there and back, then two frames, so the page has used it.
const settle = () => page().evaluate(async () => {
  await rpc("platform_requests", {});
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
});

test("Home opens on the view chosen last time on this PC, and draws it as on", { skip }, async () => {
  await page().evaluate(() => { localStorage.setItem("fd.meshHome", "org"); meshHome.view = null; state.meta.tab = "home"; go("metadata"); render(); });
  await page().locator(".mh-tiles").waitFor();
  assert.strictEqual(await seg().filter({ hasText: "Organization" }).getAttribute("aria-pressed"), "true");
  assert.deepStrictEqual(await seg().evaluateAll((b) => b.map((x) => x.className)), ["", "", "on"]);
  assert.deepStrictEqual(app.errors, []);
});

test("an answer that comes after you moved to Requests leaves Requests' views alone", { skip }, async () => {
  const letGo = holdNext();
  await page().evaluate(() => { meshHome.view = "team"; state.meta.tab = "home"; go("metadata"); render(); });
  await page().waitForFunction(() => state.meta.tab === "home" && document.querySelector(".meta-body"));
  await page().evaluate(() => goMeta("requests"));
  await seg().filter({ hasText: "Waiting on you" }).waitFor();
  letGo();
  await settle();
  assert.deepStrictEqual(await seg().allInnerTexts(), ["Waiting on you (0)", "Sent by you", "Everything"]);
  assert.strictEqual(await page().locator(".mh").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("an answer for an earlier drawing of Home doesn't replace the newer one's project line", { skip }, async () => {
  db.project = { name: "old-project", domain: "", team: "" };
  const letGo = holdNext();
  await page().evaluate(() => { meshHome.view = "team"; state.meta.tab = "home"; go("metadata"); render(); });
  await page().waitForFunction(() => state.meta.tab === "home" && document.querySelector(".meta-body"));
  db.project = { name: "orders", domain: "sales", team: "" };
  await page().evaluate(() => render());
  await page().locator(".mesh-page", { hasText: "Project orders · domain sales" }).waitFor();
  letGo();
  await settle();
  const text = await page().locator(".mesh-page").innerText();
  assert.match(text, /Project orders · domain sales/);
  assert.doesNotMatch(text, /old-project/);
  assert.deepStrictEqual(app.errors, []);
});
