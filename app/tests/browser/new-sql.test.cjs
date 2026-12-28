// Create > SQL query (WR-1182, newsql.js), from the approved mockup ux/platform-parity-next screen 7: the tile
// asks where a new query runs (recent lakehouses on this PC, and with Preview on the warehouses of saved
// Databricks and Snowflake connections) and opens the SQL page there. Nothing runs from the dialog.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, animationsDone } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const conn = (x) => ({ label: "", key: "", host: "", account: "", method: "", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "", role: "", user: "", ...x });
const SF = conn({ id: "sf", platform: "snowflake", label: "acme", account: "acme-dev", method: "keypair", role: "ANALYST", warehouse_id: "ANALYST_WH" });
const DBX = conn({ id: "dbx", platform: "databricks", label: "Analytics", host: "https://adb-dev.azuredatabricks.net", method: "oauth", warehouse_id: "wh1" });
let connections = [];
const PROFILES = () => ({ active: "team", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [], connections }],
  databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });
const LH = { workspace_id: "ws1", workspace_name: "Sales Dev", lakehouse_id: "lh1", name: "Sales_LH" };
const LH2 = { workspace_id: "ws1", workspace_name: "Sales Dev", lakehouse_id: "lh2", name: "Finance_LH" };

let app;
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method);
const dialog = () => page().getByRole("dialog");

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    mocks: { readiness_check: () => [], engine_profiles: PROFILES, list_tables: () => ({ dbo: ["orders"] }) },
  });
  await page().waitForFunction(() => typeof newSqlQueryDialog === "function" && !!document.querySelector(".rail-item"));
  await page().evaluate(() => localStorage.removeItem("kf.sql.recent"));
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

async function shot(name) {
  if (!SHOTS) return;
  await animationsDone(page());
  await page().screenshot({ path: path.join(SHOTS, name) });
}
async function openTile() {
  await page().evaluate(() => go("create"));
  await page().locator(".tile", { hasText: "SQL query" }).click();
  await dialog().waitFor();
}

test("Create has a SQL query tile beside Notebook", { skip }, async () => {
  await page().evaluate(() => go("create"));
  const names = await page().locator(".tiles").first().locator(".tile").allTextContents();
  assert.match(names[0], /^Notebook/);
  assert.match(names[1], /^SQL query.*Query a lakehouse's tables with SQL, run on this PC/);
});

// Files on this PC can always run (sql-local.test.cjs); these two are the dialog without that Preview feature.
const previewOff = (off) => page().evaluate((v) => {
  if (v) { window.__kfSqlLocal = PREVIEW_FEATURES.sqlLocal; delete PREVIEW_FEATURES.sqlLocal; } else PREVIEW_FEATURES.sqlLocal = window.__kfSqlLocal;
}, off);

test("without files on this PC, nothing to run on and signed out, it says a lakehouse comes first and offers Sign in", { skip }, async () => {
  await previewOff(true);
  await page().evaluate(() => { state.user = null; });
  await openTile();
  const text = await dialog().textContent();
  assert.match(text, /A SQL query runs against a lakehouse's tables, so it needs one first\./);
  assert.match(text, /Sign in to pick a lakehouse from your Fabric workspaces, or create a new one\. Its tables are read from OneLake to this PC\. Running a query starts no Fabric job, though reading OneLake still uses some capacity\./);
  assert.match(text, /Working with Databricks or Snowflake\? Add a connection in Settings > Connections/);
  for (const name of ["Sign in", "New lakehouse"]) assert.ok(await dialog().getByRole("button", { name, exact: true }).isVisible(), name);
  assert.deepStrictEqual(await dialog().locator(".dialog-actions button").allTextContents(), ["Close"], "one way to close");
  await shot("7c-nothing.png");
  await dialog().getByRole("button", { name: "Add a connection in Settings > Connections" }).click();
  await page().waitForFunction(() => state.view === "settings" && state.settingsTab === "connections");
});

test("without files on this PC, signed in with nothing opened yet, the first button picks a lakehouse in OneLake", { skip }, async () => {
  await page().evaluate(() => { state.user = "dana@contoso.com"; });
  await openTile();
  assert.match(await dialog().textContent(), /^New SQL query.*Pick a lakehouse from your Fabric workspaces/s);
  await dialog().getByRole("button", { name: "Pick a lakehouse" }).click();
  await page().waitForFunction(() => state.view === "onelake");
  await previewOff(false);
});

test("a lakehouse the SQL page opened is listed, newest first, and Open SQL editor goes there", { skip }, async () => {
  await page().evaluate(([a, b]) => { openSqlQuery(a); openSqlQuery(b); }, [LH, LH2]);
  await openTile();
  const rows = await dialog().getByRole("group", { name: "Lakehouses · runs on this PC" }).locator(".new-sql-choice").allTextContents();
  assert.strictEqual(rows.length, 2);
  assert.match(rows[0], /^Finance_LH Sales Dev · opened just now$/);
  assert.match(rows[1], /^Sales_LH/);
  assert.ok(await dialog().locator(".new-sql-choice input").first().isChecked(), "the newest is picked");
  assert.match(await dialog().textContent(), /Where should it run\?.*LAKEHOUSES · RUNS ON THIS PC|Where should it run\?.*Lakehouses · runs on this PC/s);
  await dialog().locator(".new-sql-choice", { hasText: "Sales_LH" }).click();
  await dialog().getByRole("button", { name: "Open SQL editor" }).click();
  await page().waitForFunction(() => state.view === "query" && sqlPage.ref?.lakehouse_id === "lh1");
  assert.strictEqual(calls("platform_sql_start").length, 0, "nothing runs from the dialog");
});

test("with Preview on, saved Databricks and Snowflake warehouses are offered under Preview, read only", { skip }, async () => {
  connections = [SF, DBX];
  await openTile();
  const text = await dialog().textContent();
  assert.match(text, /Warehouses · runs on the platform\s*Preview/i);
  assert.match(text, /ANALYST_WH Snowflake · acme-dev · read only/);
  assert.match(text, /Analytics Databricks · adb-dev\.azuredatabricks\.net · read only/);
  assert.match(text, /You can change it later with Runs on at the top of the SQL page\./);
  await shot("7b-where.png");
  await dialog().locator(".new-sql-choice", { hasText: "ANALYST_WH" }).click();
  await dialog().getByRole("button", { name: "Open SQL editor" }).click();
  await page().waitForFunction(() => state.view === "query" && sqlPage.ref?.kind === "snowflake" && sqlPage.ref.connection === "profile:team:sf");
});

test("with Preview hidden, no platform warehouse is offered", { skip }, async () => {
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: false } }; });
  await openTile();
  assert.strictEqual(await dialog().locator(".new-sql-choice", { hasText: "ANALYST_WH" }).count(), 0);
  assert.strictEqual(await dialog().locator(".new-sql-choice").count(), 2);
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: true } }; });
});

test("only lakehouses are kept, five at most, each once, and nothing unreadable", { skip }, async () => {
  const kept = await page().evaluate(([a]) => {
    localStorage.setItem("kf.sql.recent", JSON.stringify([{ ref: { lakehouse_id: 5 } }, "junk", { ref: a }, { ref: a, at: 1, tenant: String(state.tenant || "") }]));
    const before = sqlRecentList().length;
    openSqlQuery({ kind: "warehouse", item_id: "w1", name: "WH" });
    openSqlQuery({ kind: "snowflake", connection: "profile:team:sf", name: "ANALYST_WH" });
    for (let i = 0; i < 7; i++) openSqlQuery({ ...a, lakehouse_id: `x${i}`, name: `L${i}`, secret: "no" });
    openSqlQuery({ ...a, lakehouse_id: "x6", name: "L6" });
    return { before, list: sqlRecentList() };
  }, [LH]);
  assert.strictEqual(kept.before, 1, "a bad entry is dropped, a good one kept");
  assert.deepStrictEqual(kept.list.map((r) => r.ref.name), ["L6", "L5", "L4", "L3", "L2"]);
  assert.ok(kept.list.every((r) => !("secret" in r.ref) && !("kind" in r.ref)), "only the names and ids are kept");
});

test("after a switch of organization, the other organization's lakehouses aren't listed", { skip }, async () => {
  const seen = await page().evaluate(([a]) => {
    localStorage.removeItem("kf.sql.recent");
    state.tenant = "t-contoso";
    openSqlQuery(a);
    const contoso = sqlRecentList().map((r) => r.ref.name);
    state.tenant = "t-fabrikam";
    const fabrikam = sqlRecentList().map((r) => r.ref.name);
    openSqlQuery({ ...a, lakehouse_id: "f1", name: "Fab_LH" });
    const fabrikam2 = sqlRecentList().map((r) => r.ref.name);
    state.tenant = null;
    const signedOut = sqlRecentList().length;
    state.tenant = "t-contoso";
    return { contoso, fabrikam, fabrikam2, signedOut, back: sqlRecentList().map((r) => r.ref.name) };
  }, [LH]);
  assert.deepStrictEqual(seen, { contoso: ["Sales_LH"], fabrikam: [], fabrikam2: ["Fab_LH"], signedOut: 0, back: ["Sales_LH"] });
});

test("no page errors", { skip }, async () => {
  assert.deepStrictEqual(app.errors, []);
});
