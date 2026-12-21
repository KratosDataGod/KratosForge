// Workspaces > Fabric (app.js renderWorkspaces, workspacesForAccount): a workspace's item list belongs
// to the account that read it. Here Chris expands a workspace, signs out in Settings, and Dana signs in
// on the same PC: the workspace is folded again and Dana's own list is read, not the one read for Chris.
// The item preview goes too, with the notebook cells it read, and so does the OneLake catalog when
// Settings switches organization. A workspace list or item list still being read when the account
// changes isn't kept. Sign-in and the Fabric reads are mocked in the shapes service.py returns; nothing
// reaches Fabric.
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
let hold = null;  // while set, list_items, list_workspaces and preview_notebook wait for it before answering
let tenant = HOME;
const GUEST = "aaaaaaaa-1111-2222-3333-444444444444";
const lake = (name, ws) => ({ item_id: `${name}-id`, lakehouse_id: `${name}-id`, name, workspace_id: ws.id, workspace_name: ws.displayName, type: "Lakehouse" });
const NW = { id: "22222222-aaaa-bbbb-cccc-000000000002", displayName: "Northwind shared", type: "Workspace" };
const item = (name) => ({ id: `${name}-id`, type: "Report", displayName: name });
const mocks = {
  readiness_check: () => [],
  list_workspaces: async () => { const mine = tenant === GUEST ? [NW] : [WS]; if (hold) await hold.promise; return mine; },
  catalog: () => (tenant === GUEST ? { workspaces: [NW], items: [lake("Northwind lake", NW)], favorites: [], skipped: [] }
    : { workspaces: [WS], items: [lake("Contoso lake", WS)], favorites: [], skipped: [] }),
  catalog_tables: () => ({ pending: false, items: {} }),
  endorsements: () => ({ pending: false, items: {} }),
  preview_notebook: async () => ({ ...(hold ? await hold.promise : {}), language: "python", cells: [{ type: "code", source: "chris_only = read_payroll()" }] }),
  workspace_marks: () => ({ favorites: [], pins: [] }),
  list_items: async () => {
    if (hold) await hold.promise;
    return who === CHRIS ? [item("Chris draft report"), { id: "nb-id", type: "Notebook", displayName: "Chris notebook" }] : [item("Team report")];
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

async function signOutInSettings() {
  await page().evaluate(() => go("settings"));
  await page().getByRole("button", { name: "Sign out" }).first().click();
  await page().getByRole("dialog").getByRole("button", { name: "Sign out" }).click();
  await page().waitForFunction(() => !state.user && state.view === "home");
}

test("the item preview, and the notebook cells it read, go when another account signs in", { skip }, async () => {
  who = CHRIS;
  await page().evaluate((u) => { setSignedIn({ user: u, tenant: "bbbbbbbb-1111-2222-3333-444444444444" }); go("workspaces"); }, CHRIS);
  await list().waitFor();
  await list().getByRole("button", { name: "Show items" }).click();
  await list().locator("tr", { hasText: "Chris notebook" }).last().locator("td.ws-type").click();
  const panel = page().locator(".preview-panel.open");
  await panel.getByText("chris_only = read_payroll()").waitFor();

  await signOutInSettings();
  who = DANA;
  await page().evaluate(() => go("workspaces"));
  await page().locator("#view .callout").getByRole("button", { name: "Sign in", exact: true }).click();
  await list().waitFor();
  assert.strictEqual(await page().locator(".preview-panel.open").count(), 0, "no preview is open for Dana");
  assert.doesNotMatch(await page().locator("#view").textContent(), /chris_only|Chris notebook/);
  assert.strictEqual(await page().evaluate(() => itemPreview.cache.size), 0, "what the preview read for Chris is gone");
});

test("a preview still being read when the account changes isn't kept for the next account", { skip }, async () => {
  who = CHRIS;
  await page().evaluate((u) => { setSignedIn({ user: u, tenant: "bbbbbbbb-1111-2222-3333-444444444444" }); go("workspaces"); }, CHRIS);
  await list().waitFor();
  if (!(await list().getByText("Chris notebook").count())) await list().getByRole("button", { name: "Show items" }).click();
  let release;
  hold = { promise: new Promise((r) => { release = r; }) };
  const from = app.calls.length;
  await list().locator("tr", { hasText: "Chris notebook" }).last().locator("td.ws-type").click();
  while (!calls(from, "preview_notebook").length) await page().waitForTimeout(20);
  who = DANA;
  await page().evaluate((u) => setSignedIn({ user: u, tenant: "bbbbbbbb-1111-2222-3333-444444444444" }), DANA);
  release();
  hold = null;
  await page().waitForTimeout(300);
  assert.strictEqual(await page().evaluate(() => itemPreview.cache.size), 0, "Chris's cells don't land in Dana's cache");
});

test("a workspace list still being read when the organization changes isn't kept", { skip }, async () => {
  who = CHRIS;
  await page().evaluate((u) => { setSignedIn({ user: u, tenant: "bbbbbbbb-1111-2222-3333-444444444444" }); state.workspaces = null; go("home"); }, CHRIS);
  let release;
  hold = { promise: new Promise((r) => { release = r; }) };
  const from = app.calls.length;
  await page().evaluate(() => { loadWorkspaces(); });
  while (!calls(from, "list_workspaces").length) await page().waitForTimeout(20);
  // Settings > Switch organization signs in to Northwind while Contoso's list is still out.
  tenant = GUEST;
  await page().evaluate((t) => { setSignedIn({ user: "chris@contoso.com", tenant: t, guest: true, organization: "northwind.com" }); }, GUEST);
  release();
  hold = null;
  await page().waitForTimeout(300);
  assert.strictEqual(await page().evaluate(() => state.workspaces), null, "Contoso's workspaces aren't kept for Northwind");
  assert.deepStrictEqual((await page().evaluate(() => loadWorkspaces())).map((w) => w.displayName), ["Northwind shared"]);
  tenant = HOME;
});

test("Switch organization drops the OneLake catalog; the next visit reads the new organization's", { skip }, async () => {
  who = CHRIS;
  await page().evaluate((u) => { setSignedIn({ user: u, tenant: "bbbbbbbb-1111-2222-3333-444444444444" }); catalogPage.tab = "catalog"; go("onelake"); }, CHRIS);
  await page().locator("#view").getByText("Contoso lake").first().waitFor();
  tenant = GUEST;
  await page().evaluate((t) => { setSignedIn({ user: "chris@contoso.com", tenant: t, guest: true, organization: "northwind.com" }); go("onelake"); }, GUEST);
  await page().locator("#view").getByText("Northwind lake").first().waitFor({ timeout: 10000 });
  assert.doesNotMatch(await page().locator("#view").textContent(), /Contoso lake/);
  assert.deepStrictEqual(await page().evaluate(() => onelakeCatalog().then((d) => d.items.map((r) => r.name))), ["Northwind lake"]);
  tenant = HOME;
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
