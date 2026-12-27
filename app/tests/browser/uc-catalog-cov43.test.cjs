// Workspaces > Databricks > Catalog (uc-catalog.js): the paths the main Catalog tests don't walk. Refresh reads
// the catalogs again from the start, a schema you can't read says to ask for USE SCHEMA, and a catalog that
// couldn't be read says why again each time it's opened. The engine calls are fakes: nothing reaches a workspace.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const part = (value) => ({ schema: "databricks-catalog@1", where: "workspace", host: HOST, started: false, ok: true, signed_in: true,
  value, truncated: false, note: "" });
const refused = (error, status = 403) => ({ schema: "databricks-catalog@1", where: "workspace", host: HOST, started: false, ok: false,
  signed_in: true, status, error });
const named = (name, extra = {}) => ({ name, where: "workspace", ...extra });
let catalogs = ["finance", "main"];
function list(p) {
  if (p.kind === "catalogs") return part(catalogs.map((n) => named(n, { kind: "catalog" })));
  if (p.kind === "schemas") {
    if (p.catalog === "finance") return refused("Databricks refused the request (HTTP 403).");
    if (p.catalog === "ops") return refused("Databricks answered HTTP 500.", 500);
    return part([named("locked"), named("sales")]);
  }
  if (p.schema === "locked") return refused("Databricks refused the request (HTTP 403).");
  return part(p.kind === "tables" ? [named("orders", { kind: "table", table_type: "MANAGED" })] : []);
}

let app;
const page = () => app.page;
before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      engine_connections: () => ({ connections: [{ key: "cli:dev", label: "dev (Databricks CLI)", source: "cli", host: HOST, warehouse_id: "",
        cluster_id: "", catalog: "", schema: "", remote_compute: "ask" }] }),
      databricks_sync_pairs: () => ({ pairs: [] }),
      databricks_catalog: (p) => list(p),
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderDatabricksCatalog === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

const node = (name) => page().locator(".uc-tree .uc-node-btn", { hasText: new RegExp(`^(▸ |▾ )?${name}$`) });
async function openCatalog() {
  await page().evaluate(() => { dbxLastView = "databricks_catalog"; Object.assign(ucState, { conns: null, open: {}, lists: {}, pick: null, detail: null, notice: null }); go("workspaces"); });
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().locator(".uc-tree").waitFor({ timeout: 10000 });
}

test("a schema you can't read says, under each group, to ask for USE SCHEMA and USE CATALOG", { skip }, async () => {
  await openCatalog();
  await node("main").click();
  await node("locked").click();
  const errors = page().locator(".uc-tree .uc-error");
  await errors.nth(2).waitFor();
  const want = "You can't read schema main.locked. Ask its owner for USE SCHEMA on it, and USE CATALOG on main.";
  assert.deepStrictEqual(await errors.allTextContents(), [want, want, want]);
  assert.strictEqual(await page().locator(".uc-detail .uc-status").count(), 0, "a refused schema leaves the detail pane alone");
  assert.ok(await node("sales").isVisible(), "the other schema stays in the tree");
});

test("a catalog that couldn't be read says why again each time it's opened, and shut it says nothing", { skip }, async () => {
  await openCatalog();
  const status = page().locator(".uc-detail .uc-status");
  await node("finance").click();
  await status.waitFor();
  const said = "No accessYou can see catalog finance, but you can't read it. Ask the catalog's owner for USE CATALOG on finance.";
  assert.strictEqual(await status.textContent(), said);
  await node("finance").click();   // shut: the notice goes
  await page().waitForFunction(() => !document.querySelector(".uc-node.on"));
  assert.strictEqual(await page().locator(".uc-detail").count(), 0, "nothing picked, so no detail pane");
  const reads = app.calls.filter((c) => c.method === "databricks_catalog" && c.params.catalog === "finance").length;
  await node("finance").click();   // again: no second read, the same words from what's kept
  await page().locator(".uc-node.on").waitFor();
  assert.strictEqual(await status.textContent(), said);
  assert.strictEqual(await page().locator(".uc-node.on").textContent(), "▸ finance");
  assert.strictEqual(app.calls.filter((c) => c.method === "databricks_catalog" && c.params.catalog === "finance").length, reads);
});

test("a catalog that failed for another reason says Not read, in the engine's words", { skip }, async () => {
  catalogs = ["main", "ops"];
  try {
    await openCatalog();
    await node("ops").click();
    const status = page().locator(".uc-detail .uc-status");
    await status.waitFor();
    assert.strictEqual(await status.textContent(), "Not readDatabricks answered HTTP 500.");
  } finally { catalogs = ["finance", "main"]; }
});

test("Refresh forgets what was open and reads the catalogs again from the start", { skip }, async () => {
  await openCatalog();
  await node("main").click();
  await node("sales").click();
  await node("orders").waitFor();
  catalogs = ["main", "new_lake"];
  try {
    app.calls.length = 0;
    await page().locator(".uc-head button", { hasText: "Refresh" }).click();
    await node("new_lake").waitFor();
    assert.strictEqual(await node("sales").count(), 0, "the schemas under main are shut again");
    assert.strictEqual(await node("main").getAttribute("aria-expanded"), "false");
    assert.deepStrictEqual(app.calls.filter((c) => c.method === "databricks_catalog").map((c) => c.params), [{ connection: "cli:dev", kind: "catalogs" }]);
  } finally { catalogs = ["finance", "main"]; }
});

test("choosing the workspace again reads its catalogs again", { skip }, async () => {
  await openCatalog();
  app.calls.length = 0;
  await page().locator('select[aria-label="Workspace"]').dispatchEvent("change");
  await page().waitForFunction(() => !!document.querySelector(".uc-tree .uc-node-btn"));
  assert.deepStrictEqual(app.calls.filter((c) => c.method === "databricks_catalog").map((c) => c.params), [{ connection: "cli:dev", kind: "catalogs" }]);
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
