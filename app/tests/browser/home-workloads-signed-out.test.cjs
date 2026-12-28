// Home's Your workloads card when signed out (WR-547, CPC-018): Home already offers sign-in once, so the
// card never asks again. With nothing to show it leaves Home; with unowned workloads it shows them.
const { test, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
after(async () => { await app?.close(); });

async function home(list) {
  await app?.close();
  app = await openApp({ mocks: { list_notebooks: () => [], meta_project: () => ({ path: null }), workloads_list: list } });
  const p = app.page;
  await p.waitForFunction(() => state.view === "home" && homeCache.done, null, { timeout: 20000 });
  return p;
}

const loaded = (p) => p.waitForFunction(() => !document.querySelector(".wl-home")
  || !document.querySelector(".wl-home").textContent.includes("Reading your workloads"), null, { timeout: 20000 });

test("signed out with nothing to show, the card leaves Home and asks for no sign-in", { skip }, async () => {
  const p = await home(() => ({ user: null, rows: [], total: 0, views: [] }));
  await loaded(p);
  assert.strictEqual(await p.locator(".wl-home").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("signed out with unowned workloads, the card shows them without a sign-in line", { skip }, async () => {
  const p = await home(() => ({ user: null, rows: [], total: 0, views: [{ id: "unowned", count: 2 }] }));
  await loaded(p);
  const text = await p.textContent(".wl-home");
  assert.match(text, /2 workloads have no owner/);
  assert.doesNotMatch(text, /Sign in/);
  assert.doesNotMatch(text, /Nothing is assigned to you yet/);
});

test("signed in, it says how many you own", { skip }, async () => {
  const p = await home(() => ({ user: "ana@contoso.com", rows: [], total: 0, views: [] }));
  await loaded(p);
  const text = await p.textContent(".wl-home");
  assert.match(text, /You own 0, declared in project files or assigned on this PC\./);
  assert.match(text, /Nothing is assigned to you yet/);
});
