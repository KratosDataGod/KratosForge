// Workspaces > Fabric (app.js renderWorkspaces, workspacesForAccount): a workspace's item list belongs
// to the account that read it. Here Chris expands a workspace, signs out in Settings, and Dana signs in
// on the same PC: the workspace is folded again and Dana's own list is read, not the one read for Chris.
// Switching organization in Settings drops the lists the same way. Sign-in and the Fabric reads are
// mocked in the shapes service.py returns; nothing reaches Fabric.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, startupReads } = require("./harness.cjs");

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;
const CHRIS = "chris@contoso.com";
const DANA = "dana@contoso.com";
const HOME = "bbbbbbbb-1111-2222-3333-444444444444";
const WS = { id: "11111111-aaaa-bbbb-cccc-000000000001", displayName: "Sales analytics", type: "Workspace" };
let who = CHRIS;  // the account the engine has signed in
let hold = null;  // while set, list_items waits for it before answering
const item = (name) => ({ id: `${name}-id`, type: "Report", displayName: name });
const mocks = {
  readiness_check: () => [],
  list_workspaces: () => [WS],
  workspace_marks: () => ({ favorites: [], pins: [] }),
  list_items: async () => {
    if (hold) await hold.promise;
    return who === CHRIS ? [item("Chris draft report")] : [item("Team report")];
  },
  sign_out: () => ({ user: null }),
  sign_in: () => ({ user: who, tenant: HOME }),
  organization_status: () => ({ setting: "", fixed: false, current: null, user: who, tenant: HOME, home_tenant: HOME,
    home_domain: "contoso.com", guest: false, recent: [] }),
};

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["app_settings"], mocks });
  await startupReads(app);
});
after(async () => { if (app) await app.close(); });

const calls = (from, method) => app.calls.slice(from).filter((c) => c.method === method).map((c) => c.params);
const list = () => page().locator(".ws-list");

async function expandAs(user) {
  await page().evaluate(() => go("workspaces"));
  if (user) await page().locator("#view .callout").getByRole("button", { name: "Sign in", exact: true }).click();
  await list().waitFor();
  await list().getByRole("button", { name: "Show items" }).click();
}

test("another account signed in after Sign out reads its own item list, not the last account's", { skip }, async () => {
  who = CHRIS;
  await page().evaluate(() => { state.user = null; go("home"); });
  await expandAs(CHRIS);
  await list().getByText("Chris draft report").waitFor();

  await page().evaluate(() => go("settings"));
  await page().getByRole("button", { name: "Sign out" }).first().click();
  await page().getByRole("dialog").getByRole("button", { name: "Sign out" }).click();
  await page().waitForFunction(() => !state.user && state.view === "home");

  who = DANA;
  const from = app.calls.length;
  await page().evaluate(() => go("workspaces"));
  await page().locator("#view .callout").getByRole("button", { name: "Sign in", exact: true }).click();
  await list().waitFor();
  assert.strictEqual(await list().getByRole("button", { name: "Show items" }).count(), 1, "the workspace Chris opened is folded for Dana");
  await list().getByRole("button", { name: "Show items" }).click();
  await list().getByText("Team report").waitFor();
  assert.strictEqual(await list().getByText("Chris draft report").count(), 0);
  assert.deepStrictEqual(calls(from, "list_items"), [{ workspace_id: WS.id }], "Dana's list is read for Dana");
});

test("an item list still being read when the account changes is dropped", { skip }, async () => {
  await page().evaluate(() => { workspacesPage.open.clear(); workspacesPage.items = {}; go("workspaces"); });
  await list().waitFor();
  let release;
  hold = { promise: new Promise((r) => { release = r; }) };
  const from = app.calls.length;
  await list().getByRole("button", { name: "Show items" }).click();
  while (!calls(from, "list_items").length) await page().waitForTimeout(20);
  // Dana's read is still out when Chris signs back in.
  who = CHRIS;
  await page().evaluate((u) => setSignedIn({ user: u, tenant: "bbbbbbbb-1111-2222-3333-444444444444" }), CHRIS);
  release();
  hold = null;
  await page().waitForTimeout(300);
  assert.deepStrictEqual(await page().evaluate(() => workspacesPage.items), {}, "the answer read for Dana isn't kept for Chris");
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
