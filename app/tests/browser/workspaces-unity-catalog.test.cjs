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
let world = {};   // a test's changes to the fakes: noConns, noCatalogs, itemFails
// The same connection after Settings pointed it at another workspace.
const OTHER = "https://adb-9999999999999999.9.azuredatabricks.net";
const moved = (p) => (p.kind === "catalogs" ? part([named("prod_lake", { kind: "catalog" })], { host: OTHER }) : part([named("bronze")], { host: OTHER }));
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      engine_connections: () => (world.noConns ? { connections: [] } : { connections: [{ key: "cli:dev", label: "dev (Databricks CLI)", source: "cli", host: world.host || HOST, warehouse_id: "",
        cluster_id: "", catalog: "", schema: "", remote_compute: "ask" }] }),
      databricks_sync_pairs: () => ({ pairs: [] }),
      databricks_catalog: (p) => (world.host ? moved(p) : world.noCatalogs && p.kind === "catalogs" ? part([]) : list(p)),
      databricks_catalog_item: (p) => (world.itemFails ? { schema: "databricks-catalog@1", where: "workspace", host: HOST, started: false, ok: false,
        signed_in: true, status: 500, error: `Couldn't read ${p.catalog}.${p.schema}.${p.name}. Databricks answered HTTP 500. Try again in a minute.` }
        : part(p.volume ? LANDING : ORDERS)),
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
  assert.deepStrictEqual(await page().locator(".dbx-views [role=\"tab\"]").allTextContents(), ["CatalogPreview", "ComputePreview", "JobsPreview", "Synced folders", "Volumes on this PCPreview"]);
  assert.strictEqual(await page().locator(".dbx-views [aria-selected=\"true\"]").textContent(), "CatalogPreview");
  assert.strictEqual(await page().locator('select[aria-label="Workspace"] option:checked').textContent(), "dev (adb-1234567890123456.7)");
  assert.strictEqual(await page().locator(".uc-banner").textContent(),
    "WorkspaceThe catalog of the Databricks workspace, read with your sign-in. It isn't this PC. A notebook here reads the attached lakehouse, never these tables.");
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
  assert.strictEqual(await page().locator(".uc-node.on").textContent(), "▸ finance");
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

test("by keyboard: Enter on a tree node keeps the focus on that node as the tree redraws", { skip }, async () => {
  await openCatalog();
  const focused = () => page().evaluate(() => document.activeElement?.dataset.fkey || "");
  await node("main").focus();
  await page().keyboard.press("Enter");
  await node("sales").waitFor();
  assert.strictEqual(await focused(), "c:main");
  assert.strictEqual(await node("main").getAttribute("aria-expanded"), "true");
  await page().keyboard.press("Tab");   // default
  await page().keyboard.press("Tab");   // sales
  await page().keyboard.press("Enter");
  await node("orders").waitFor();
  assert.strictEqual(await focused(), "s:main/sales");
  await node("orders").focus();
  await page().keyboard.press("Enter");
  await page().locator(".uc-detail table").waitFor();
  assert.strictEqual(await focused(), "t:main/sales/tables/orders");
  await node("Views").focus();
  await page().keyboard.press("Enter");
  assert.strictEqual(await node("Views").getAttribute("aria-expanded"), "false");
  assert.strictEqual(await focused(), "g:main/sales/views");
});

test("keepFocus: a redraw keeps the Workspace select focused, and never guesses between two controls with the same label", { skip }, async () => {
  await openCatalog();
  await page().locator('select[aria-label="Workspace"]').focus();
  await page().evaluate(() => ucDraw(document.querySelector(".uc-catalog")));
  assert.strictEqual(await page().evaluate(() => document.activeElement.getAttribute("aria-label")), "Workspace");
  const out = await page().evaluate(() => {
    const root = document.createElement("div");
    document.body.append(root);
    const draw = () => root.replaceChildren(h("button", {}, "Remove"), h("button", {}, "Remove"));
    draw();
    root.querySelector("button").focus();
    keepFocus(root, draw);
    const kept = root.contains(document.activeElement);
    root.remove();
    return kept;
  });
  assert.strictEqual(out, false);
});

test("Not set up: with no Databricks connection, it says where to add one", { skip }, async () => {
  world = { noConns: true };
  try {
    await page().evaluate(() => { dbxLastView = "databricks_catalog"; Object.assign(ucState, { conns: null, open: {}, lists: {}, pick: null, detail: null, notice: null }); go("workspaces"); });
    await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
    const d = page().locator(".uc-detail");
    await d.locator(".uc-status").waitFor();
    assert.strictEqual(await d.locator(".uc-status").textContent(),
      "Not set upThere's no Databricks workspace connection on this PC yet. Add one in Settings > Connections.");
    assert.deepStrictEqual(await d.locator("button").allTextContents(), ["Open Connections"]);
    assert.strictEqual(await page().locator(".uc-tree").count(), 0);
  } finally { world = {}; }
});

test("a workspace with no catalog you can see says whom to ask", { skip }, async () => {
  world = { noCatalogs: true };
  try {
    await page().evaluate(() => { dbxLastView = "databricks_catalog"; Object.assign(ucState, { conns: null, open: {}, lists: {}, pick: null, detail: null, notice: null }); go("workspaces"); });
    await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
    const p = page().locator(".uc-tree-card p");
    await p.waitFor();
    assert.strictEqual(await p.textContent(), "You can't see any catalog in this workspace. Ask a workspace admin for USE CATALOG on one.");
  } finally { world = {}; }
});

test("a table or volume that can't be read says so, in the engine's words, and the tree stays", { skip }, async () => {
  await openCatalog();
  await node("main").click();
  await node("sales").click();
  world = { itemFails: true };
  try {
    for (const [name, full] of [["orders", "main.sales.orders"], ["landing", "main.sales.landing"]]) {
      await node(name).click();
      const d = page().locator(".uc-detail");
      await d.locator(".uc-status").waitFor();
      assert.strictEqual(await d.locator("h2").textContent(), full);
      assert.strictEqual(await d.locator(".uc-status").textContent(), `Not read${`Couldn't read ${full}. Databricks answered HTTP 500. Try again in a minute.`}`);
      assert.ok(await node("customers").isVisible());
    }
  } finally { world = {}; }
});

// A window 960 px wide, and 200% (a 1440 x 940 window at twice the size is 720 x 470 of page): the page never
// scrolls sideways, and the switcher, tree and a table's detail fit the window.
for (const [name, size] of [["960 px", { width: 960, height: 800 }], ["200%", { width: 720, height: 470 }]]) {
  test(`at ${name}, the view switcher, tree and table detail fit the window`, { skip }, async () => {
    await page().setViewportSize(size);
    try {
      await openCatalog();
      await node("main").click();
      await node("sales").click();
      await node("orders").click();
      await page().locator(".uc-detail table").waitFor();
      const m = await page().evaluate(() => {
        const view = document.querySelector("#view").getBoundingClientRect();
        const fits = (sel) => [...document.querySelectorAll(sel)].every((el) => { const r = el.getBoundingClientRect(); return r.left >= view.left - 1 && r.right <= view.right + 1; });
        return { doc: document.documentElement.scrollWidth - window.innerWidth, views: fits(".dbx-views [role=tab]"), tree: fits(".uc-tree-card"),
          detail: fits(".uc-detail"), btns: fits(".uc-detail button") };
      });
      assert.deepStrictEqual(m, { doc: 0, views: true, tree: true, detail: true, btns: true });
    } finally {
      await page().setViewportSize({ width: 1280, height: 1000 });
    }
  });
}

test("a connection Settings points at another workspace under the same name reloads the catalog, and sends none of the old names", { skip }, async () => {
  await openCatalog();
  await node("main").click();
  await node("sales").waitFor();
  world.host = OTHER;
  const from = app.calls.length;
  await page().evaluate(() => go("home"));
  await page().evaluate(() => go("workspaces"));
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await node("prod_lake").waitFor({ timeout: 10000 });
  assert.doesNotMatch(await page().locator(".uc-tree").textContent(), /main|finance|sales/);
  assert.strictEqual(await page().locator('select[aria-label="Workspace"] option:checked').textContent(), "dev (adb-9999999999999999.9)");
  await node("prod_lake").click();
  await node("bronze").waitFor();
  const sent = app.calls.slice(from).filter((c) => c.method.startsWith("databricks_catalog")).map((c) => c.params);
  assert.ok(sent.every((p) => !["main", "finance", "system"].includes(p.catalog)), "none of the old workspace's names is sent");
  delete world.host;
});

test("only reads: the only Databricks calls are the catalog's and the synced folders list", { skip }, () => {
  const dbx = new Set(app.calls.map((c) => c.method).filter((m) => /databricks|engine_/.test(m)));
  assert.deepStrictEqual([...dbx].sort(), ["databricks_catalog", "databricks_catalog_item", "databricks_sync_pairs", "engine_connections"]);
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
