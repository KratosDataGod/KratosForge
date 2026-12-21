// Data mesh > Requests (mesh-requests.js): with nothing waiting on you but something you sent, it
// opens on Sent by you; the view picked is the one shown as on; requests that can't be read
// leave a message and no error on the page; and an answer for an earlier drawing of the tab,
// coming back after the newer one, doesn't put its counts on the page.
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
const WAITING = [
  { ...base, id: "w1", kind: "access", target: "sales/orders", requested_by: "ana@contoso.com", requested_at: "2026-10-26T09:00:00+00:00", status: "waiting", can_decide: true, mine: false },
  { ...base, id: "w2", kind: "access", target: "sales/returns", requested_by: "bo@contoso.com", requested_at: "2026-10-26T10:00:00+00:00", status: "waiting", can_decide: true, mine: false },
];
const db = { requests: SENT, fail: null, hold: null };

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    meta_project: () => ({ path: "", default_path: "C:/work/new", presets: { 3: [{ name: "bronze" }] } }),
    platform_requests: async () => {
      if (db.fail) throw new Error(db.fail);
      const requests = db.requests;  // as they were when asked
      const hold = db.hold;
      db.hold = null;
      if (hold) await hold;
      return requests;
    },
  } });
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  Object.assign(db, { requests: SENT, fail: null, hold: null });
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

test("an answer for an earlier drawing of Requests, coming back late, doesn't replace the newer counts", { skip }, async () => {
  db.requests = WAITING;
  let letGo;
  db.hold = new Promise((r) => { letGo = r; });
  await open();
  await page().waitForFunction(() => state.meta.tab === "requests" && document.querySelector(".meta-body"));
  db.requests = SENT;
  await page().evaluate(() => render());
  await page().locator('.mesh-requests tr[data-request="r1"]').waitFor();
  assert.strictEqual(await seg("Waiting on you").innerText(), "Waiting on you (0)");
  letGo();
  // One more call there and back, then two frames, so the page has used the late answer.
  await page().evaluate(async () => {
    await rpc("meta_project", {});
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  });
  assert.strictEqual(await seg("Waiting on you").innerText(), "Waiting on you (0)");
  assert.strictEqual(await seg("Sent by you").getAttribute("aria-pressed"), "true");
  assert.deepStrictEqual(app.errors, []);
});
