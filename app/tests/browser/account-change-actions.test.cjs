// What the app read for one Fabric account goes when the account changes (features.js onAccountChange,
// app.js workspacesForAccount), so no button acts on the last account's items: Data Factory copy jobs and
// dataflows (Run and Refresh in Fabric), the workspace and lakehouse pages and Back to them, a pipeline
// read from a Fabric workspace, the KratosForge environment's pickers and check, and who you are on the
// platform. The account changes the way Settings > Switch organization changes it (setSignedIn, then a
// redraw). While Switch organization signs in, its wait covers the page until the switch answers, however
// it ends, and nothing already running can take it away. Every engine call is mocked; nothing reaches Fabric.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CONTOSO = "bbbbbbbb-1111-2222-3333-444444444444";
const NORTHWIND = "aaaaaaaa-1111-2222-3333-444444444444";
const WS_A = { id: "11111111-aaaa-bbbb-cccc-00000000000a", displayName: "Contoso sales" };
const WS_B = { id: "22222222-aaaa-bbbb-cccc-00000000000b", displayName: "Northwind ops" };
const CJ_A = "c0c0c0c0-0000-0000-0000-00000000000a";
const DF_A = "d0d0d0d0-0000-0000-0000-00000000000a";
let tenant = CONTOSO;
let hold = null;  // while set, cp_discover and organization_switch wait for it before answering
let refuse = false;  // while set, organization_switch fails, as when the sign-in window is closed
let cancel = false;  // while set, organization_switch ends as a cancelled sign-in (auth.py SignInCancelled)
let nbHold = null;  // while set, new_notebook waits for it before answering
const mine = () => (tenant === CONTOSO ? WS_A : WS_B);
const lake = (item) => ({ type: "LakehouseTable", connection_type: "Lakehouse", connection_id: "", workspace_id: WS_A.id, item_id: item,
  root_folder: "Tables", database: "" });
const PRE = { allowed: true, label: "Run in Fabric", workload: "cj_contoso", env_label: "", where: "Fabric · Contoso sales",
  identity: "You: a run started here runs as the person who starts it", target: "cj_contoso in Contoso sales",
  consequence: "Starts copy job cj_contoso in Fabric now.", warnings: [], risk: null, recorded: "Recorded on this workload." };

let app;
const page = () => app.page;
const calls = (from, method) => app.calls.slice(from).filter((c) => c.method === method).map((c) => c.params);
const touchesA = (from) => app.calls.slice(from).filter((c) => JSON.stringify(c.params || {}).includes(WS_A.id));

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1440, height: 900 },
    mocks: {
      readiness_check: () => [],
      list_workspaces: () => [mine()],
      workspace_marks: () => ({ favorites: [], pins: [] }),
      workspace_copy_jobs: (p) => ({ workspace_id: p.workspace_id, copy_jobs: p.workspace_id === WS_A.id
        ? [{ workspace_id: WS_A.id, item_id: CJ_A, name: "cj_contoso", description: "", folder_id: "" }] : [] }),
      workspace_copy_job_definition: (p) => ({ workspace_id: p.workspace_id, item_id: p.item_id, name: p.name, ok: true, problems: [],
        timeout: "0.12:00:00", retry: null, job_mode: "Batch", source: lake("lh-a"), destination: lake("lh-b"),
        local_check: { possible: true, reasons: [] }, tables: [] }),
      fabric_copy_job_runs: (p) => ({ workspace_id: p.workspace_id, item_id: p.item_id, runs: [] }),
      workspace_dataflows: (p) => ({ workspace_id: p.workspace_id, dataflows: p.workspace_id === WS_A.id
        ? [{ workspace_id: WS_A.id, item_id: DF_A, name: "df_contoso", description: "", folder_id: "" }] : [] }),
      workspace_dataflow_definition: (p) => ({ workspace_id: p.workspace_id, item_id: p.item_id, name: p.name, ok: true, problems: [],
        mashup: "", connections: [], queries: [] }),
      fabric_dataflow_refreshes: (p) => ({ workspace_id: p.workspace_id, item_id: p.item_id, refreshes: [] }),
      workload_preflight: () => PRE,
      workloads_list: () => ({ rows: [], scanning: true }),
      list_lakehouses: () => [],
      cp_discover: async () => { const ws = mine(); if (hold) await hold.promise; return { namespaces: [{ id: ws.id, display_name: ws.displayName }] }; },
      workload_act: () => ({ ok: true }),
      organization_status: () => ({ setting: "", fixed: false, current: null, user: "chris@contoso.com", tenant, home_tenant: CONTOSO,
        home_domain: "contoso.com", guest: tenant !== CONTOSO, recent: [{ tenant_id: NORTHWIND, domain: "northwind.com", name: "Northwind" }] }),
      notebook_places: () => ({ places: [] }),
      new_notebook: async () => { if (nbHold) await nbHold.promise; return { name: "Notebook 1", cells: [{ type: "code", source: "", meta: {} }] }; },
      organization_switch: async (p) => { if (hold) await hold.promise; if (refuse) throw new Error("The sign-in window was closed");
        if (cancel) throw new Error("SignInCancelled: The sign-in was cancelled."); tenant = p.tenant || CONTOSO;
        return { user: "chris@contoso.com", tenant, guest: tenant !== CONTOSO, current: { tenant_id: tenant, domain: "northwind.com", name: "Northwind" } }; },
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderDfCopyJobs === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function signInTo(t) {
  tenant = t;
  await page().evaluate((tid) => { setSignedIn({ user: "chris@contoso.com", tenant: tid, guest: tid !== "bbbbbbbb-1111-2222-3333-444444444444" }); render(); }, t);
}

test("a copy job open for one organization is gone after Switch organization, with its Run in Fabric", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => { plPage.area = "copyjobs"; go("pipelines"); });
  await page().selectOption('.df-ws select[aria-label="Workspace"]', { label: "Contoso sales" });
  await page().locator(".df-flow-row", { hasText: "cj_contoso" }).click();
  await page().locator(".df-detail-head button", { hasText: "Run in Fabric" }).waitFor();

  const from = app.calls.length;
  await signInTo(NORTHWIND);
  await page().locator('.df-ws select[aria-label="Workspace"]').waitFor();
  assert.strictEqual(await page().locator(".df-detail-head").count(), 0, "no copy job is open");
  assert.strictEqual(await page().locator("button", { hasText: "Run in Fabric" }).count(), 0);
  assert.doesNotMatch(await page().locator("#view").textContent(), /cj_contoso|Contoso sales/);
  assert.deepStrictEqual(await page().locator('.df-ws select[aria-label="Workspace"] option').allTextContents(), ["Choose a workspace", "Northwind ops"]);
  assert.deepStrictEqual(touchesA(from), [], "nothing is sent for Contoso's workspace");
});

test("a dataflow open for one organization is gone after Switch organization, with its Refresh in Fabric", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => { plPage.area = "dataflows"; go("pipelines"); });
  await page().selectOption('.df-ws select[aria-label="Workspace"]', { label: "Contoso sales" });
  await page().locator(".df-flow-row", { hasText: "df_contoso" }).click();
  await page().locator("button", { hasText: "Refresh in Fabric" }).waitFor();

  const from = app.calls.length;
  await signInTo(NORTHWIND);
  await page().locator('.df-ws select[aria-label="Workspace"]').waitFor();
  assert.strictEqual(await page().locator("button", { hasText: "Refresh in Fabric" }).count(), 0);
  assert.doesNotMatch(await page().locator("#view").textContent(), /df_contoso|Contoso sales/);
  assert.deepStrictEqual(touchesA(from), []);
});

test("the lakehouse page and Back to it go with the account; the page shows the new account's workspaces", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate((ws) => { go("home"); openLakehouse({ workspace_id: ws.id, workspace_name: ws.displayName, lakehouse_id: "lh-a", name: "Contoso lake" }); }, WS_A);
  await page().locator("#view h1", { hasText: "Contoso lake" }).waitFor();
  assert.ok(await page().evaluate(() => nav.stack.some((e) => e.view === "lakehouse")));

  await signInTo(NORTHWIND);
  await page().waitForFunction(() => state.view === "workspaces");
  assert.deepStrictEqual(await page().evaluate(() => [state.lakehouseView, state.openWorkspace]), [null, null]);
  assert.ok(await page().evaluate(() => nav.stack.every((e) => !["lakehouse", "workspace"].includes(e.view))), "Back can't reopen Contoso's lakehouse");
  assert.strictEqual(await page().locator("button", { hasText: "Open in new notebook" }).count(), 0);
  assert.doesNotMatch(await page().locator("#view").textContent(), /Contoso lake/);
});

test("a pipeline read from a Fabric workspace goes with the account; one opened from this PC stays", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate((ws) => { plPage.pipeline = { source: { text: "{}" }, origin: { label: "Contoso", fabric: { type: "DataPipeline", workspace_id: ws.id, item_id: "p" } }, imp: {} }; }, WS_A);
  await signInTo(NORTHWIND);
  assert.strictEqual(await page().evaluate(() => plPage.pipeline), null);
  await page().evaluate(() => { plPage.pipeline = { source: { text: "{}" }, origin: { label: "C:\\pipelines\\load.json" }, imp: {} }; });
  await signInTo(CONTOSO);
  assert.strictEqual(await page().evaluate(() => plPage.pipeline?.origin?.label), "C:\\pipelines\\load.json");
  await page().evaluate(() => { plPage.pipeline = null; });
});

test("the environment's workspace pickers and check are read again for the new account, and a late list isn't kept", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => kfeLoadChoices(document.createElement("div")));
  assert.deepStrictEqual(await page().evaluate(() => kfe.workspaces.map((w) => w.display_name)), ["Contoso sales"]);
  await page().evaluate(() => { kfe.check = { status: "ready" }; kfe.form = { workspace: "11111111-aaaa-bbbb-cccc-00000000000a" }; });

  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [kfe.workspaces, kfe.check, kfe.form]), [null, null, null]);

  // Contoso's list still out when Northwind signs in isn't kept for Northwind.
  await signInTo(CONTOSO);
  let release;
  hold = { promise: new Promise((r) => { release = r; }) };
  const from = app.calls.length;
  const loading = page().evaluate(() => kfeLoadChoices(document.createElement("div")));
  while (!calls(from, "cp_discover").length) await page().waitForTimeout(20);
  await signInTo(NORTHWIND);
  release();
  hold = null;
  await loading;
  assert.strictEqual(await page().evaluate(() => kfe.workspaces), null, "Contoso's workspaces aren't offered to Northwind");
});

test("who you are on the platform is read again after the account changes", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => { platformPage.me = { user: "chris@contoso.com", admin: true }; platformPage.seenNoted = true; });
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [platformPage.me, platformPage.seenNoted]), [null, false]);
});

test("the Home page drawn for one organization isn't reused for another", { skip }, async () => {
  await signInTo(CONTOSO);
  const a = await page().evaluate(() => homeKey());
  await signInTo(NORTHWIND);
  assert.notStrictEqual(await page().evaluate(() => homeKey()), a);
});

test("a Run in Fabric confirm open when the account changes closes, and nothing runs in the last organization", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => { plPage.area = "copyjobs"; go("pipelines"); });
  await page().selectOption('.df-ws select[aria-label="Workspace"]', { label: "Contoso sales" });
  await page().locator(".df-flow-row", { hasText: "cj_contoso" }).click();
  await page().locator(".df-detail-head button", { hasText: "Run in Fabric" }).click();
  const confirm = page().getByRole("dialog");
  await confirm.getByRole("button", { name: "Run in Fabric" }).waitFor();

  const from = app.calls.length;
  await signInTo(NORTHWIND);
  assert.strictEqual(await page().locator("#dialog-root").evaluate((r) => r.childElementCount), 0, "the confirm is gone");
  assert.deepStrictEqual(calls(from, "workload_act"), [], "nothing is started for Contoso");
});

test("while Switch organization signs in, a dialog that can't be dismissed covers the page", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => go("home"));
  let release;
  hold = { promise: new Promise((r) => { release = r; }) };
  const from = app.calls.length;
  await page().evaluate(() => { switchOrganizationDialog(); });
  const pick = page().getByRole("dialog").getByRole("radio").nth(1);
  await pick.check();
  await page().locator(".org-go").click();
  while (!calls(from, "organization_switch").length) await page().waitForTimeout(20);
  const wait = page().getByRole("dialog", { name: "Signing in to Northwind" });
  await wait.waitFor();
  await page().keyboard.press("Escape");
  await page().mouse.click(5, 5);
  assert.strictEqual(await wait.count(), 1, "Escape and a click outside leave it open");
  assert.strictEqual(await wait.getByRole("button", { name: "Close" }).count(), 0);
  release();
  hold = null;
  await wait.waitFor({ state: "detached" });
  assert.strictEqual(await page().evaluate(() => state.tenant), NORTHWIND);
});

test("a sign-in that ends without signing in closes the wait, and the organization stays", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => go("home"));
  let release;
  hold = { promise: new Promise((r) => { release = r; }) };
  refuse = true;
  const from = app.calls.length;
  await page().evaluate(() => { switchOrganizationDialog(); });
  await page().getByRole("dialog").getByRole("radio").nth(1).check();
  await page().locator(".org-go").click();
  while (!calls(from, "organization_switch").length) await page().waitForTimeout(20);
  const wait = page().getByRole("dialog", { name: "Signing in to Northwind" });
  await wait.waitFor();
  release();
  hold = null;
  await wait.waitFor({ state: "detached" });
  refuse = false;
  assert.strictEqual(await page().locator("#dialog-root").evaluate((r) => r.childElementCount), 0, "nothing covers the page");
  assert.strictEqual(await page().evaluate(() => state.tenant), CONTOSO);
});

// Starts Switch organization to Northwind and waits for the wait dialog, with the switch held until release().
async function startSwitch() {
  let release;
  hold = { promise: new Promise((r) => { release = r; }) };
  const from = app.calls.length;
  await page().evaluate(() => { switchOrganizationDialog(); });
  await page().getByRole("dialog").getByRole("radio").nth(1).check();
  await page().locator(".org-go").click();
  while (!calls(from, "organization_switch").length) await page().waitForTimeout(20);
  const wait = page().getByRole("dialog", { name: "Signing in to Northwind" });
  await wait.waitFor();
  return { wait, release: () => { hold = null; release(); } };
}

test("a sign-in cancelled in its window closes the wait with no error, and the organization stays", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => go("home"));
  cancel = true;
  const errorsBefore = await page().evaluate(() => activity.items.filter((i) => i.status === "error").length);
  const { wait, release } = await startSwitch();
  release();
  await wait.waitFor({ state: "detached" });
  cancel = false;
  assert.strictEqual(await page().locator("#dialog-root").evaluate((r) => r.childElementCount), 0, "nothing covers the page");
  assert.strictEqual(await page().evaluate(() => state.tenant), CONTOSO);
  assert.strictEqual(await page().evaluate(() => activity.items.filter((i) => i.status === "error").length), errorsBefore,
    "a cancelled sign-in isn't reported as a problem");
});

test("work started before Switch organization can't close the wait or open a dialog over it", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => go("home"));
  // New notebook is asked for before the switch, and the engine answers it while the switch waits: it
  // closes the dialog it expects to be open. A confirm opened meanwhile isn't shown, and counts as Cancel.
  let releaseNb;
  nbHold = { promise: new Promise((r) => { releaseNb = r; }) };
  const from = app.calls.length;
  const making = page().evaluate(() => newNotebook());
  while (!calls(from, "new_notebook").length) await page().waitForTimeout(20);
  const { wait, release } = await startSwitch();
  nbHold = null;
  releaseNb();
  await making;
  assert.strictEqual(await wait.count(), 1, "the wait still covers the page");
  assert.strictEqual(await page().evaluate(() => confirmDialog("Go ahead?", "A confirm from a page", "Go ahead")), false);
  assert.strictEqual(await wait.count(), 1, "the confirm didn't replace the wait");
  assert.strictEqual(await page().getByRole("dialog").count(), 1);
  release();
  await wait.waitFor({ state: "detached" });
  assert.strictEqual(await page().evaluate(() => state.tenant), NORTHWIND);
  assert.strictEqual(await page().locator("#dialog-root").evaluate((r) => r.childElementCount), 0, "the switch closed its wait");
  await page().evaluate(() => { state.notebook = null; go("home"); });
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
