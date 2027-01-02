// SQL page on a Databricks SQL warehouse or a Snowflake warehouse (WR-1091, sqlplatform.js): the paths the
// main test doesn't reach. A remembered yes the organization doesn't take asks again; a preview that is still
// running is followed to its rows; a preview that fails offers Try again; a platform run whose engine call
// fails keeps the reason in the tab; the Unity Catalog page's ref names the connection's SQL warehouse.
// The engine calls are fakes here: nothing reaches Databricks or Snowflake.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, sqlRunMocks } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const conn = (x) => ({ label: "", key: "", host: "", account: "", method: "", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "", role: "", user: "", ...x });
const SF = conn({ id: "sf", platform: "snowflake", label: "acme", account: "acme-dev", method: "keypair", role: "ANALYST", warehouse_id: "ANALYST_WH" });
const PROFILES = () => ({ active: "team", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [], connections: [SF] }],
  databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });
const SF_REF = { kind: "snowflake", connection: "profile:team:sf", name: "ANALYST_WH", conn_name: "acme", where: "acme-dev", role: "ANALYST", warehouse: "ANALYST_WH" };

const runs = sqlRunMocks(() => ({ columns: [{ name: "REGION", type: "VARCHAR" }], rows: [["West"], ["East"]] }));
let orgRefusesRemembered = false;  // the organization's policy turned off after the person ticked Don't ask again
let previewAs = "completed";       // the state the preview's first status comes back in
let startFails = "";               // an engine failure for the next run
const asking = { platform: "snowflake", account: "acme-dev", role: "ANALYST", needs_confirm: true, remember: true,
  warehouse: { name: "ANALYST_WH", state: "started", size: "X-Small", auto_suspend: 600 } };
function platformStart(p) {
  if (startFails) throw new Error(startFails);
  if (!p.confirmed) return asking;
  if (p.remembered && orgRefusesRemembered) return { ...asking, remember: false };
  return { platform: "snowflake", ok: true, run: { ...runs.sql_start({ query: p.query || "SELECT 1" }), target: "platform" } };
}
function platformPreview(p) {
  if (!p.confirmed) return asking;
  const run = runs.sql_start({ query: "SELECT 1" });
  if (previewAs === "failed") return { ok: true, run: { ...run, state: "failed", error: "", rows: 0 } };
  if (previewAs === "failed-why") return { ok: true, run: { ...run, state: "failed", error: "Warehouse ANALYST_WH is suspended by the administrator.", rows: 0 } };
  return { ok: true, run: { ...run, state: previewAs } };
}

let app;
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);
const dialog = () => page().getByRole("dialog");
const settled = () => page().waitForFunction(() => !sqlPage.tabs[sqlPage.active].running);

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: ["sql_format"],
    mocks: {
      ...runs,
      readiness_check: () => [],
      engine_profiles: PROFILES,
      engine_connections: () => ({ connections: [] }),
      sql_queries_list: () => ({ queries: [], places: [{ id: "mine", label: "My queries" }], notes: [] }),
      platform_sql_start: platformStart,
      platform_sql_preview: platformPreview,
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof sqlPlatformPreview === "function" && !!document.querySelector(".rail-item"));
  await page().evaluate(() => localStorage.removeItem("kf.sql.platform.noask"));
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

async function setSql(text) {
  await page().evaluate((text) => {
    const v = sqlPage.editor.view;
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: text }, selection: { anchor: text.length } });
  }, text);
}

test("a remembered yes the organization no longer takes asks again; Cancel there runs nothing", { skip }, async () => {
  await page().evaluate((ref) => openSqlQuery(ref), SF_REF);
  await page().locator(".platform-page .sql-edit .cm-editor").waitFor();
  await setSql("SELECT region FROM ANALYTICS.SALES.ORDERS");
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().locator("input[type=checkbox]").check();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await settled();
  await page().locator(".sql-grid table").waitFor();

  orgRefusesRemembered = true;
  app.calls.length = 0;
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().waitFor();
  assert.match(await dialog().textContent(), /Your organization asks for this every time\./, "asked again, with no Don't ask again");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await settled();
  assert.deepStrictEqual(calls("platform_sql_start").map((p) => [!!p.confirmed, !!p.remembered]), [[false, false], [true, true]],
    "the remembered yes was sent once and refused; the declined confirm sent nothing more");
  await page().waitForFunction(() => document.getElementById("announce").textContent === "Query not run");
});

test("saying yes to that second ask runs it as a plain confirmed run", { skip }, async () => {
  app.calls.length = 0;
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await settled();
  await page().locator(".sql-grid table").waitFor();
  assert.deepStrictEqual(calls("platform_sql_start").map((p) => [!!p.confirmed, !!p.remembered]), [[false, false], [true, true], [true, false]]);
  assert.match(await page().locator(".sql-grid tbody").textContent(), /West.*East/s);
  orgRefusesRemembered = false;
  await page().evaluate(() => localStorage.removeItem("kf.sql.platform.noask"));
});

test("a platform run whose engine call fails keeps the reason in the tab and runs nothing", { skip }, async () => {
  startFails = "The Snowflake connection's key couldn't be read.";
  await setSql("SELECT 2");
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await settled();
  startFails = "";
  const tab = await page().evaluate(() => ({ error: sqlPage.tabs[sqlPage.active].error, retry: typeof sqlPage.tabs[sqlPage.active].errorRetry }));
  assert.deepStrictEqual(tab, { error: "The Snowflake connection's key couldn't be read.", retry: "function" });
  assert.match(await page().locator(".platform-page").textContent(), /The Snowflake connection's key couldn't be read\./);
  await dialog().waitFor({ state: "detached" });
});

async function preview() {
  await page().evaluate((ref) => {
    localStorage.removeItem("kf.sql.platform.noask");
    document.getElementById("cov51-box")?.remove();
    const box = Object.assign(document.createElement("div"), { id: "cov51-box" });
    document.body.append(box);
    sqlPlatformPreview(box, ref, ["ANALYTICS", "SALES", "ORDERS"]);
  }, SF_REF);
  const box = page().locator("#cov51-box");
  await box.getByRole("button", { name: "Preview rows" }).click();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  return box;
}

test("a preview still running is followed until its rows come", { skip }, async () => {
  previewAs = "running";
  app.calls.length = 0;
  const box = await preview();
  await box.locator(".sql-platform-rows table").waitFor();
  assert.ok(calls("sql_status").length >= 1, "the run was followed");
  assert.deepStrictEqual(await box.locator("tbody td").allTextContents(), ["West", "East"]);
  assert.match(await box.textContent(), /^First 2 rows, read on ANALYST_WH as role ANALYST at .*Not cached\./);
});

test("a preview that fails says why and offers Try again, which reads again", { skip }, async () => {
  previewAs = "failed-why";
  const box = await preview();
  await box.locator(".output.error").waitFor();
  assert.strictEqual(await box.locator(".output.error").textContent(), "Warehouse ANALYST_WH is suspended by the administrator.");
  assert.strictEqual(await box.locator(".output.error").getAttribute("role"), "alert");
  await page().waitForFunction(() => document.activeElement?.textContent === "Try again");
  previewAs = "failed";  // no reason from the engine: the state is named
  await box.getByRole("button", { name: "Try again" }).click();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await page().waitForFunction(() => document.querySelector("#cov51-box .output.error")?.textContent === "The preview failed.");
  previewAs = "completed";
  await box.getByRole("button", { name: "Try again" }).click();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await box.locator(".sql-platform-rows table").waitFor();
  await page().evaluate(() => document.getElementById("cov51-box").remove());
});

test("the Unity Catalog page's SQL ref names the connection's SQL warehouse, and none without one", { skip }, async () => {
  const refs = await page().evaluate(() => {
    const keep = { conns: ucState.conns, connection: ucState.connection };
    ucState.conns = [{ key: "profile:team:dbx", label: "Analytics", host: "https://adb-dev.azuredatabricks.net", warehouse_id: "wh1" },
      { key: "profile:team:old", label: "", host: "https://adb-old.azuredatabricks.net", warehouse_id: "" }];
    ucState.connection = "profile:team:dbx";
    const withWarehouse = ucSqlRef();
    ucState.connection = "profile:team:old";
    const without = ucSqlRef();
    ucState.connection = "profile:team:gone";
    const gone = ucSqlRef();
    Object.assign(ucState, keep);
    return { withWarehouse, without, gone };
  });
  assert.deepStrictEqual(Object.keys(refs.withWarehouse), ["kind", "connection", "name", "conn_name", "where", "role", "warehouse"]);
  assert.strictEqual(refs.withWarehouse.kind, "databricks");
  assert.strictEqual(refs.withWarehouse.connection, "profile:team:dbx");
  assert.strictEqual(refs.withWarehouse.conn_name, "Analytics");
  assert.strictEqual(refs.withWarehouse.warehouse, "wh1");
  assert.strictEqual(refs.withWarehouse.role, "");
  assert.match(refs.withWarehouse.where, /adb-dev/);
  assert.strictEqual(refs.without, null);
  assert.strictEqual(refs.gone, null);
});

test("no page errors", { skip }, async () => {
  assert.deepStrictEqual(app.errors, []);
});
