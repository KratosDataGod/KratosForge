// Workspaces > Databricks > Catalog (Preview, uc-catalog.js, DBX-002; mockup screens 6a to 6c): the
// workspace's Unity Catalog beside Synced folders, with a banner that it isn't this PC. A table shows its
// type, format, owner, location, update time and columns; a volume its path, owner and files; a catalog you
// can't read says to ask for USE CATALOG. The engine calls are fakes: nothing reaches a workspace.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const NOW = new Date();
const today = (h, m) => new Date(NOW.getFullYear(), NOW.getMonth(), NOW.getDate(), h, m).toISOString();
const yesterday = (h, m) => new Date(NOW.getFullYear(), NOW.getMonth(), NOW.getDate() - 1, h, m).toISOString();

const part = (value, extra = {}) => ({ schema: "databricks-catalog@1", where: "workspace", host: HOST, started: false, ok: true, signed_in: true,
  value, truncated: false, note: "", ...extra });
const named = (name, extra = {}) => ({ name, where: "workspace", ...extra });
function list(p) {
  if (p.kind === "catalogs") return part(["finance", "main", "system"].map((n) => named(n, { kind: "catalog" })));
  if (p.kind === "schemas") {
    if (p.catalog === "finance") {
      return { schema: "databricks-catalog@1", where: "workspace", host: HOST, started: false, ok: false, signed_in: true, status: 403,
        error: "Couldn't read the schemas in finance. Databricks refused the request (HTTP 403)." };
    }
    return part([named("default"), named("sales")]);
  }
  if (p.kind === "tables") {
    return part([named("customers", { kind: "table", table_type: "MANAGED" }), named("orders", { kind: "table", table_type: "MANAGED" }),
      named("v_daily", { kind: "view", table_type: "VIEW" })]);
  }
  return part([named("landing", { kind: "volume", volume_type: "MANAGED" })]);
}
const ORDERS = { name: "orders", catalog: "main", schema: "sales", kind: "table", table_type: "MANAGED", format: "DELTA", owner: "data-eng",
  location: "abfss://uc@contosolake.dfs.core.windows.net/orders", updated_at: today(6, 2), sql: "`main`.`sales`.`orders`",
  columns: [{ name: "order_id", type: "bigint", comment: "" }, { name: "order_date", type: "date", comment: "Partition" },
    { name: "amount", type: "decimal(12,2)", comment: "" }] };
const LANDING = { name: "landing", kind: "volume", volume_type: "MANAGED", owner: "data-eng", path: "/Volumes/main/sales/landing",
  files: [{ name: "2026-11-22", folder: true, size: null, modified: yesterday(23, 10) },
    { name: "orders_2026-11-23.parquet", folder: false, size: 212 * 1024 * 1024, modified: today(5, 40) }] };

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
      databricks_catalog: list,
      databricks_catalog_item: (p) => part(p.volume ? LANDING : ORDERS),
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderDatabricksCatalog === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function shot(name) {
  if (!SHOTS) return;
  const extra = await page().evaluate(() => Math.max(0, ...[...document.querySelectorAll("*")]
    .filter((el) => /auto|scroll/.test(getComputedStyle(el).overflowY)).map((el) => el.scrollHeight - el.clientHeight)));
  await page().setViewportSize({ width: 1280, height: Math.ceil(1000 + extra + 8) });
  await page().screenshot({ path: path.join(SHOTS, name) });
  await page().setViewportSize({ width: 1280, height: 1000 });
}
const node = (name) => page().locator(".uc-tree .uc-node-btn", { hasText: new RegExp(`^(▸ |▾ )?${name}$`) });
async function openCatalog() {
  await page().evaluate(() => { dbxLastView = "databricks_catalog"; Object.assign(ucState, { conns: null, open: {}, lists: {}, pick: null, detail: null, notice: null }); go("workspaces"); });
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().locator(".uc-tree").waitFor({ timeout: 10000 });
}

test("6a: Catalog sits beside Synced folders, says it's the workspace's, and shows a table", { skip }, async () => {
  app.calls.length = 0;
  const rail = await page().locator(".rail-item").count();
  await openCatalog();
  assert.strictEqual(await page().locator(".rail-item").count(), rail);
  assert.match(await page().locator('.subtabs [role="tab"][aria-selected="true"]').textContent(), /^Databricks.*Preview/);
  assert.deepStrictEqual(await page().locator(".dbx-views [role=\"tab\"]").allTextContents(), ["CatalogPreview", "Synced folders", "Volumes on this PCPreview"]);
  assert.strictEqual(await page().locator(".dbx-views [aria-selected=\"true\"]").textContent(), "CatalogPreview");
  assert.strictEqual(await page().locator('select[aria-label="Workspace"] option:checked').textContent(), "dev (adb-1234567890123456.7)");
  assert.strictEqual(await page().locator(".uc-banner").textContent(),
    "WorkspaceThe catalog of the Databricks workspace, read with your sign-in. It isn't this PC: a notebook here reads the attached lakehouse, never these tables.");
  await node("main").click();
  await node("sales").click();
  await node("orders").click();
  const d = page().locator(".uc-detail");
  await d.locator("table").waitFor();
  assert.strictEqual(await d.locator("h2").textContent(), "main.sales.orders");
  assert.deepStrictEqual(await d.locator(".row .pill-s").allTextContents(), ["Managed table", "Delta"]);
  const kv = await d.locator("dl dt, dl dd").allTextContents();
  assert.deepStrictEqual(kv.slice(0, 5), ["Owner", "data-eng", "Location", "abfss://uc@contosolake.dfs.core.windows.net/orders", "Updated"]);
  assert.match(kv[5], /^Today 0?6:02/);
  assert.strictEqual(await d.locator("h3").textContent(), "Columns (3)");
  assert.deepStrictEqual(await d.locator("tbody tr").allTextContents(), ["order_idbigint", "order_datedatePartition", "amountdecimal(12,2)"]);
  assert.deepStrictEqual(await d.locator(".uc-btns button").allTextContents(), ["Copy name", "Copy a SELECT"]);
  assert.match(await page().locator(".uc-tree").textContent(), /Tables2.*customers.*orders.*Views1.*v_daily.*Volumes1.*landing/);
  assert.ok(!(await page().locator(".uc-tree").textContent()).includes("main.default"), "this PC's main.default never appears");
  assert.deepStrictEqual(app.calls.filter((c) => c.method === "databricks_catalog_item").map((c) => c.params),
    [{ connection: "cli:dev", catalog: "main", schema: "sales", name: "orders", volume: false }]);
  await shot("6a-uc-table.png");
});

test("6b: a volume shows its path, owner and top-level files", { skip }, async () => {
  await node("landing").click();
  const d = page().locator(".uc-detail");
  await d.locator("table").waitFor();
  assert.strictEqual(await d.locator("h2").textContent(), "main.sales.landing");
  assert.strictEqual(await d.locator(".row .pill-s").textContent(), "Managed volume");
  assert.deepStrictEqual(await d.locator("dl dt, dl dd").allTextContents(), ["Path", "/Volumes/main/sales/landing Copy path", "Owner", "data-eng"]);
  const rows = await d.locator("tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].map((c) => c.textContent)));
  assert.deepStrictEqual(rows.map((r) => r.slice(0, 2)), [["2026-11-22/", "·"], ["orders_2026-11-23.parquet", "212 MB"]]);
  assert.match(rows[0][2], /^Yesterday/);
  assert.match(rows[1][2], /^Today 0?5:40/);
  assert.strictEqual(await d.locator("dd", { hasText: "/Volumes/main/sales/landing" }).locator("button").textContent(), "Copy path");
  await shot("6b-uc-volume.png");
});

test("6c: a catalog you can't read says to ask for USE CATALOG", { skip }, async () => {
  await node("finance").click();
  const d = page().locator(".uc-detail");
  await d.locator(".uc-status").waitFor();
  assert.strictEqual(await d.locator(".uc-status").textContent(),
    "No accessYou can see catalog finance, but you can't read it. Ask the catalog's owner for USE CATALOG on finance.");
  assert.strictEqual(await page().locator(".uc-node.on").textContent(), "▾ finance");
  await shot("6c-uc-no-permission.png");
});

test("the Catalog view has no serious axe findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await openCatalog();
  await node("main").click();
  await node("sales").click();
  await node("orders").click();
  await page().locator(".uc-detail table").waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#view .uc-catalog"), []);
});

test("Synced folders and back; the tab remembers the last view", { skip }, async () => {
  await openCatalog();
  await page().locator(".dbx-views [role=\"tab\"]", { hasText: "Synced folders" }).click();
  await page().waitForFunction(() => state.view === "databricks_sync");
  assert.strictEqual(await page().locator(".dbx-views [aria-selected=\"true\"]").textContent(), "Synced folders");
  await page().evaluate(() => go("workspaces"));
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().waitForFunction(() => state.view === "databricks_sync");
  await page().locator(".dbx-views [role=\"tab\"]", { hasText: "Catalog" }).click();
  await page().locator(".uc-tree").waitFor();
});

test("only reads: the only Databricks calls are the catalog's and the synced folders list", { skip }, () => {
  const dbx = new Set(app.calls.map((c) => c.method).filter((m) => /databricks|engine_/.test(m)));
  assert.deepStrictEqual([...dbx].sort(), ["databricks_catalog", "databricks_catalog_item", "databricks_sync_pairs", "engine_connections"]);
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
