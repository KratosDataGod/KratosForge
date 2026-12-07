// Data mesh > Requests (mesh-requests.js): with nothing waiting on you but something you sent, it
// opens on Sent by you; the view picked is the one shown as on; and requests that can't be read
// leave a message and no error on the page.
// Mutation batch 767 (docs/quality/mutation/batch-767.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const base = { detail: {}, reason: "", note: "", decided_by: "", decided_at: "", project: "" };
const SENT = [
  { ...base, id: "r1", kind: "key_table", target: "promotion", requested_by: "chris@contoso.com", requested_at: "2026-10-25T09:00:00+00:00", status: "waiting", can_decide: false, mine: true },
  { ...base, id: "r2", kind: "source", target: "sap", requested_by: "bo@contoso.com", requested_at: "2026-10-24T09:00:00+00:00", status: "approved", can_decide: false, mine: false, decided_by: "chris@contoso.com", decided_at: "2026-10-24T10:00:00+00:00" },
];
const db = { requests: SENT, fail: null };

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    meta_project: () => ({ path: "", default_path: "C:/work/new", presets: { 3: [{ name: "bronze" }] } }),
    platform_requests: () => { if (db.fail) throw new Error(db.fail); return db.requests; },
  } });
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  Object.assign(db, { requests: SENT, fail: null });
  app.errors.length = 0;
});

const open = () => page().evaluate(() => { meshRequests.show = null; goMeta("requests"); });
const seg = (name) => page().locator(".mesh-views .seg button", { hasText: name });

test("with nothing waiting on you, Requests opens on what you sent, shown as the view that is on", { skip }, async () => {
  await open();
  await page().locator('.mesh-requests tr[data-request="r1"]').waitFor();
  assert.strictEqual(await seg("Sent by you").getAttribute("aria-pressed"), "true");
  assert.strictEqual(await seg("Sent by you").getAttribute("class"), "on");
  assert.match(await seg("Waiting on you").innerText(), /\(0\)/);
  assert.strictEqual(await seg("Waiting on you").getAttribute("class"), null);
  assert.strictEqual(await seg("Everything").getAttribute("class"), null);
  await seg("Everything").click();
  await page().locator('.mesh-requests tr[data-request="r2"]').waitFor();
  assert.strictEqual(await seg("Everything").getAttribute("class"), "on");
  assert.strictEqual(await page().locator(".mesh-views .seg button.on").count(), 1);
  assert.deepStrictEqual(app.errors, []);
});

test("requests that can't be read say so, with no error on the page", { skip }, async () => {
  db.fail = "The catalog is locked by another writer.";
  await open();
  await page().getByText("The catalog is locked by another writer.").first().waitFor();
  // Give the page the same turn it would take to draw a list, then check nothing broke.
  await page().evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  assert.strictEqual(await page().locator(".mesh-requests").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});
