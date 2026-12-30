// The SQL page on a Databricks SQL warehouse or a Snowflake warehouse (WR-1091, Preview; sqlplatform.js),
// from the approved mockup ux/sql-editor-platforms/mockup.html: the Runs on picker, the first-run confirm
// per warehouse, Not sent for anything that isn't a read, Don't ask again only while the warehouse runs,
// history and saved queries per connection, and Open in SQL editor and Preview rows on catalog pages. The
// engine calls are fakes here: nothing reaches Databricks or Snowflake.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, sqlRunMocks, animationsDone } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const conn = (x) => ({ label: "", key: "", host: "", account: "", method: "", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "", role: "", user: "", ...x });
const SF = conn({ id: "sf", platform: "snowflake", label: "acme", account: "acme-dev", method: "keypair", role: "ANALYST", warehouse_id: "ANALYST_WH", catalog: "ANALYTICS" });
const DBX = conn({ id: "dbx", platform: "databricks", label: "Analytics", key: "profile:team:dbx", host: "https://adb-dev.azuredatabricks.net", method: "oauth", warehouse_id: "wh1" });
const NO_WH = conn({ id: "nowh", platform: "snowflake", label: "nowh", account: "acme-dev" });
const PROFILES = () => ({ active: "team", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [], connections: [SF, DBX, NO_WH] }],
  databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });
const LH = { workspace_id: "ws1", workspace_name: "Sales Dev", lakehouse_id: "lh1", name: "Sales_LH" };
const SF_REF = { kind: "snowflake", connection: "profile:team:sf", name: "ANALYST_WH", conn_name: "acme", where: "acme-dev", role: "ANALYST", warehouse: "ANALYST_WH" };

let warehouseState = "suspended";
const about = (p) => (p.connection === "profile:team:dbx"
  ? { platform: "databricks", host: "https://adb-dev.azuredatabricks.net", role: "", warehouse: { id: "wh1" } }
  : { platform: "snowflake", account: "acme-dev", role: "ANALYST", warehouse: { name: "ANALYST_WH" } });
const runs = sqlRunMocks((p) => {
  if (/^\s*CREATE/i.test(p.query)) throw Object.assign(new Error("CREATE changes data on Snowflake, and this engine runs read-only statements for now (SELECT, WITH, SHOW, DESCRIBE and EXPLAIN). Run it in Snowsight."), { kind: "permission" });
  return { columns: [{ name: "REGION", type: "VARCHAR" }, { name: "REVENUE", type: "NUMBER" }], rows: [["West", 1284310.5], ["East", 1107944.2], ["<b>South</b>", 655402]] };
});
function platformStart(p) {
  if (!p.confirmed || (p.remembered && remember === false)) {
    return { ...about(p), needs_confirm: true, remember,
      warehouse: p.connection === "profile:team:dbx" ? { id: "wh1", name: "Shared serverless", state: warehouseState === "suspended" ? "stopped" : "running", auto_stop_mins: 10 }
        : { name: "ANALYST_WH", state: warehouseState, size: "X-Small", auto_suspend: 600 } };
  }
  const run = runs.sql_start({ query: p.query || "SELECT * FROM t LIMIT 100" });
  return { ...about(p), ok: true, run: { ...run, target: "platform", platform: { platform: about(p).platform, warehouse: about(p).warehouse?.name || "", statement: "01b2c3d4-0000-4000-8000-000000000001" } } };
}
let remember = true;
let profileAnswer = () => ({ ok: true, platform: "snowflake", statement: "01b2c3d4-0000-4000-8000-000000000001",
  tiles: [{ label: "Total", seconds: 1.8 }, { label: "Bytes scanned", bytes: 48200000 }, { label: "Partitions read", text: "12 of 340" }, { label: "Spilled", text: "None" }],
  steps: [{ id: 1, name: "TableScan ANALYTICS.SALES.ORDERS", share: 62, rows: 1204118, note: "12 of 340 partitions read (96% pruned)" },
    { id: 2, name: "Aggregate <b>x</b>", share: 21, rows: 4, note: "REGION" }],
  more_steps: false, facts: [],
  source: "Read with GET_QUERY_OPERATOR_STATS, one more SELECT on ANALYST_WH, when you opened this tab",
  link: "https://app.snowflake.com/acme/dev/#/compute/history/queries/01b2c3d4-0000-4000-8000-000000000001/detail", link_label: "Open the full profile in Snowflake" });

let app;
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: ["sql_format"],
    mocks: {
      ...runs,
      readiness_check: () => [],
      engine_profiles: PROFILES,
      engine_connections: () => ({ connections: [{ key: "profile:team:dbx", label: "Team · Analytics", source: "profile", host: DBX.host, warehouse_id: "wh1", cluster_id: "", method: "oauth", cli: "" }] }),
      sql_queries_list: () => ({ queries: [{ place: "mine", place_label: "My queries", name: "orders.sql", title: "Orders", warehouse: "ANALYST_WH", platform: "snowflake", description: "", sql: "SELECT 1", version: "v1", problem: "" },
        { place: "mine", place_label: "My queries", name: "wh.sql", title: "Fabric only", warehouse: "WH_Gold", description: "", sql: "SELECT 2", version: "v2", problem: "" }],
      places: [{ id: "mine", label: "My queries" }], notes: [] }),
      platform_sql_start: platformStart,
      platform_sql_preview: platformStart,
      platform_sql_profile: (p) => profileAnswer(p),
      platform_sql_select: (p) => ({ sql: `SELECT * FROM ${p.parts.map((x) => `"${x}"`).join(".")} LIMIT 100;`, dialect: "snowflake" }),
      list_tables: () => ({ dbo: ["orders"] }),
      snowflake_objects: (p) => ({ ok: true, schema: "snowflake-objects@1", role: "ANALYST", items: (p.kind === "databases" ? ["ANALYTICS"] : p.kind === "schemas" ? ["SALES"] : p.kind === "tables" ? ["ORDERS"] : []).map((name) => ({ name })), next: "", limit: 200 }),
      snowflake_object: () => ({ ok: true, kind: "table", object: { name: "ORDERS", kind: "TABLE", rows: 2400000, bytes: 195035136, owner: "SYSADMIN", created_on: "2025-03-14", cluster_by: "" },
        columns: { items: [{ name: "REGION", type: "TEXT", nullable: true, comment: "" }], total: 1, next: null } }),
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof sqlRunsOnPicker === "function" && !!document.querySelector(".rail-item"));
  await page().evaluate(() => { localStorage.removeItem("kf.sql.platform.noask"); });
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

async function shot(name) {
  if (!SHOTS) return;
  await animationsDone(page());
  await page().screenshot({ path: path.join(SHOTS, name) });
}
async function setSql(text) {
  await page().evaluate((text) => {
    const v = sqlPage.editor.view;
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: text }, selection: { anchor: text.length } });
  }, text);
}
const settled = () => page().waitForFunction(() => !sqlPage.tabs[sqlPage.active].running);
const dialog = () => page().getByRole("dialog");

test("Runs on lists this page's lakehouse and each platform connection with a warehouse", { skip }, async () => {
  await page().evaluate((lh) => openSqlQuery(lh), LH);
  await page().locator(".sql-page .sql-runs-on").waitFor();
  assert.match(await page().locator(".sql-runs-on").textContent(), /^Runs on: Sales_LH · This PC/);
  await page().locator(".sql-runs-on").click();
  const menu = page().locator("#menu");
  await menu.waitFor();
  const text = (await menu.locator(".info, [role=menuitem]").allTextContents()).map((t) => t.trim());
  assert.deepStrictEqual(text, ["This PC", "Sales_LH · Fabric lakehouse, runs on this PC",
    "This PC · no sign-in", "Files in a folder…", "Empty scratch database", "Databricks", "Analytics · adb-dev.azuredatabricks.net",
    "Snowflake", "ANALYST_WH · acme-dev · ANALYST", "Add a connection in Settings > Connections"], "a connection without a warehouse isn't offered");
  await shot("1d-picker.png");
  await menu.getByRole("menuitem", { name: /ANALYST_WH/ }).click();
  await page().locator(".platform-page .sql-edit .cm-editor").waitFor();
  assert.match(await page().locator(".platform-page .sql-actions").textContent(), /Runs on: ANALYST_WH · acme-dev.*Snowflake SQL.*Reads only.*Run/s);
  assert.match(await page().locator(".platform-page .sql-capacity-note").textContent(), /^Runs in Snowflake · uses credits · reads only$/);
  assert.match(await page().evaluate(() => sqlPage.editor.text()), /^-- Snowflake SQL runs in Snowflake on ANALYST_WH\. KratosForge sends only queries that read\./);
});

test("the first run asks, naming the warehouse, account, role and what resuming costs; Cancel sends nothing", { skip }, async () => {
  app.calls.length = 0;
  await page().evaluate(() => {  // every announcement, so a declined run can be shown never to say "Query running"
    window.saidLog = [];
    new MutationObserver(() => { const t = document.getElementById("announce").textContent; if (t) window.saidLog.push(t); })
      .observe(document.getElementById("announce"), { childList: true, characterData: true, subtree: true });
  });
  await setSql("SELECT region, SUM(amount) AS revenue\nFROM ANALYTICS.SALES.ORDERS\nGROUP BY region\nORDER BY revenue DESC;");
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().waitFor();
  const body = await dialog().textContent();
  assert.match(body, /^Run on ANALYST_WH\?/);
  assert.match(body, /This runs your query on warehouse ANALYST_WH in acme-dev, as role ANALYST\. ANALYST_WH is suspended\. Running this resumes it, and it uses credits until it auto-suspends \(after 10 minutes idle\)\./);
  assert.match(body, /Your role still decides what the warehouse allows\. Results stay on this PC\./);
  assert.match(body, /Don't ask again for this warehouse on this PC/);
  await shot("2a-confirm.png");
  assert.strictEqual(await page().evaluate(() => document.activeElement?.textContent), "Cancel",
    "focus starts on Cancel, so a stray Space can't tick Don't ask again");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await settled();
  assert.deepStrictEqual(calls("platform_sql_start").map((p) => !!p.confirmed), [false], "only the question went to the engine");
  await page().waitForFunction(() => document.getElementById("announce").textContent === "Query not run");
  assert.ok(!(await page().evaluate(() => window.saidLog)).includes("Query running"), "nothing was sent, so nothing was said to run");
});

test("after the confirm the rows come back as any run's, and platform text is drawn as text", { skip }, async () => {
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await settled();
  await page().locator(".sql-grid table").waitFor();
  assert.strictEqual(calls("platform_sql_start").at(-1).confirmed, true);
  assert.strictEqual(calls("platform_sql_start").at(-1).connection, "profile:team:sf");
  const cells = await page().locator(".sql-grid tbody td").allTextContents();
  assert.ok(cells.some((c) => c.includes("<b>South</b>")), "markup from the warehouse stays text");
  assert.match(await page().locator(".sql-run-msg").textContent(), /in Snowflake/);
  await shot("1a-results.png");
});

test("the Profile tab reads the run's profile from the warehouse only when it opens, once per run", { skip }, async () => {
  // PB-152 (WR-1144), from mockup screen 4.
  assert.strictEqual(calls("platform_sql_profile").length, 0, "nothing read before the tab opens");
  await page().getByRole("tab", { name: /^Profile/ }).click();
  const box = page().locator(".sql-platform-profile");
  // On Snowflake the read is one more SELECT, which can resume the warehouse: it waits for a click that says so.
  const ask = box.getByRole("button", { name: "Read profile", exact: true });
  await ask.waitFor();
  assert.match(await box.textContent(), /runs one more query on ANALYST_WH\. It uses credits, and resumes ANALYST_WH if it's suspended\./);
  assert.strictEqual(calls("platform_sql_profile").length, 0, "nothing read before Read profile");
  await shot("5c-profile-ask.png");
  await ask.click();
  await box.locator("table").waitFor();
  assert.deepStrictEqual(calls("platform_sql_profile"), [{ run_id: await page().evaluate(() => sqlPage.tabs[sqlPage.active].exec.id), confirmed: true }]);
  assert.strictEqual(await page().evaluate(() => document.activeElement?.classList.contains("sql-platform-profile")), true, "focus stays on the profile");
  assert.deepStrictEqual(await box.locator(".qprofile-stat").allTextContents(), ["Total1.8 s", "Bytes scanned46.0 MB", "Partitions read12 of 340", "SpilledNone"]);
  const rows = await box.locator("tbody tr").allTextContents();
  assert.match(rows[0], /^1TableScan ANALYTICS\.SALES\.ORDERS 62%1,204,11812 of 340 partitions read \(96% pruned\)$/);
  assert.match(rows[1], /Aggregate <b>x<\/b>/, "names from the warehouse stay text");
  assert.match(await box.textContent(), /Read with GET_QUERY_OPERATOR_STATS, one more SELECT on ANALYST_WH, when you opened this tab/);
  await shot("5a-profile.png");
  await page().getByRole("tab", { name: "Results", exact: true }).click();
  await page().getByRole("tab", { name: /^Profile/ }).click();
  await box.locator("table").waitFor();
  assert.strictEqual(calls("platform_sql_profile").length, 1, "the same run's profile isn't read again");
  await page().getByRole("tab", { name: "Results", exact: true }).click();
});

test("a profile the warehouse can't give says why, and Try again reads it again", { skip }, async () => {
  profileAnswer = () => ({ ok: false, platform: "snowflake", error: "Role ANALYST can't read this query's profile. To see it, the role needs MONITOR on ANALYST_WH or must own the query. Ask your Snowflake admin. The results are unaffected." });
  await page().evaluate(() => { sqlPage.tabs[sqlPage.active].platProfile = null; });  // as for another run
  await page().getByRole("tab", { name: /^Profile/ }).click();
  await page().locator(".sql-platform-profile").getByRole("button", { name: /^Read profile/ }).press("Enter");
  const alert = page().locator(".sql-platform-profile [role=alert]");
  await alert.waitFor();
  assert.match(await alert.textContent(), /^Role ANALYST can't read this query's profile\./);
  assert.strictEqual(await page().evaluate(() => document.activeElement?.textContent), "Try again", "focus lands on Try again");
  const said = await page().evaluate(() => document.getElementById("announce")?.textContent || "");
  assert.ok(!said.includes("Role ANALYST"), "the error is said once, by its alert");
  const before = calls("platform_sql_profile").length;
  await page().locator(".sql-platform-profile").getByRole("button", { name: "Try again" }).press("Enter");
  await page().waitForFunction(() => document.querySelector(".sql-platform-profile [role=alert]"));
  assert.strictEqual(calls("platform_sql_profile").length, before + 1);
  assert.strictEqual(await page().evaluate(() => document.activeElement?.textContent), "Try again", "focus is kept on a second failure");
  await shot("5b-profile-refused.png");
  profileAnswer = () => ({ ok: true, platform: "snowflake", tiles: [], steps: [], facts: [], source: "x", link: "", link_label: "" });
  await page().getByRole("tab", { name: "Results", exact: true }).click();
});

test("a write is Not sent, and the history keeps it per connection without results", { skip }, async () => {
  warehouseState = "started";
  await setSql("CREATE TABLE ANALYTICS.SALES.ORDERS_2026 AS SELECT * FROM ANALYTICS.SALES.ORDERS;");
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await settled();
  assert.match(await page().locator(".sql-grid .output.error").textContent(), /^Not sent\. CREATE changes data on Snowflake.*Run it in Snowsight\. Or build it on this PC against a lakehouse first, then carry it to Snowflake\.$/s);
  assert.strictEqual(await page().locator(".sql-pill").textContent(), "Not sent");
  await shot("2c-not-sent.png");
  const kept = await page().evaluate(() => JSON.parse(localStorage.getItem("fabric-desktop.sqlhistory.snowflake.profile:team:sf")));
  assert.deepStrictEqual(kept.map((e) => [e.state, !!e.refused]), [["failed", true], ["completed", false]]);
  assert.ok(kept.every((e) => !("result" in e) && !("rows_data" in e)));
  await page().locator(".platform-page aside.explorer").getByRole("tab", { name: "History" }).click();
  const rows = await page().locator(".platform-page .wh-h-row").allTextContents();
  assert.match(rows[0], /CREATE TABLE.*Not sent/);
  assert.doesNotMatch(await page().locator(".platform-page aside.explorer").textContent(), /Query insights from Fabric/);
  await shot("4a-history.png");
});

test("Don't ask again skips the confirm only while the warehouse runs", { skip }, async () => {
  await setSql("SELECT 1");
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().locator("input[type=checkbox]").check();
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await settled();
  app.calls.length = 0;
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await settled();
  assert.deepStrictEqual(calls("platform_sql_start").map((p) => [!!p.confirmed, !!p.remembered]), [[false, false], [true, true]], "no dialog: a remembered yes");
  warehouseState = "suspended";
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().waitFor();
  assert.match(await dialog().textContent(), /It's suspended, so you're asked even though you checked Don't ask again\./);
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await settled();
});

test("with the organization's policy off, the confirm has no Don't ask again", { skip }, async () => {
  remember = false;
  warehouseState = "started";
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().waitFor();
  assert.strictEqual(await dialog().locator("input[type=checkbox]").count(), 0);
  assert.match(await dialog().textContent(), /Your organization asks for this every time\./);
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await settled();
  remember = true;
});

test("the Queries tab lists only this platform's saved queries", { skip }, async () => {
  await page().locator(".platform-page aside.explorer").getByRole("tab", { name: "Queries" }).click();
  await page().locator(".platform-page .wh-q-row").first().waitFor();
  const names = await page().locator(".platform-page .wh-q-row .label").allTextContents();
  assert.deepStrictEqual(names, ["Orders"]);
  await shot("4b-queries.png");
});

test("the explorer's view tabs keep focus as the arrow keys move between them", { skip }, async () => {
  // WR-1092: only the selected view is in the Tab order, and Right, Left, Home and End move focus with it.
  const list = page().locator(".platform-page aside.explorer [role=tablist]");
  await list.getByRole("tab", { name: "Warehouse" }).click();
  const tabStops = () => list.locator("[role=tab]").evaluateAll((ts) => ts.map((t) => t.tabIndex));
  assert.deepStrictEqual(await tabStops(), [0, -1, -1]);
  await list.getByRole("tab", { name: "Warehouse" }).focus();
  const focused = () => page().evaluate(() => document.activeElement?.getAttribute("role") === "tab" ? document.activeElement.textContent : document.activeElement?.tagName);
  for (const [key, name] of [["ArrowRight", "Queries"], ["ArrowRight", "History"], ["ArrowRight", "Warehouse"], ["ArrowLeft", "History"], ["Home", "Warehouse"], ["End", "History"]]) {
    await page().keyboard.press(key);
    await page().waitForFunction((n) => document.activeElement?.textContent === n && document.activeElement.getAttribute("aria-selected") === "true", name);
    assert.strictEqual(await focused(), name, key);
  }
  assert.deepStrictEqual(await tabStops(), [-1, -1, 0]);
  await list.getByRole("tab", { name: "Warehouse" }).click();
});

test("Databricks: the confirm names the SQL warehouse, model serving cost, and Check it on this PC opens the lakehouse", { skip }, async () => {
  await page().locator(".sql-runs-on").click();
  await page().locator("#menu").getByRole("menuitem", { name: /^Analytics/ }).click();
  await page().locator(".platform-page .sql-edit .cm-editor").waitFor();
  await setSql("SELECT region FROM main.sales.orders");
  await page().getByRole("button", { name: "Run", exact: true }).click();
  await dialog().waitFor();
  const body = await dialog().textContent();
  assert.match(body, /This runs your query on SQL warehouse Shared serverless in adb-dev\.azuredatabricks\.net, as you\./);
  assert.match(body, /ai_query uses model serving/);
  await shot("2b-dbx-confirm.png");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await settled();
  await page().getByRole("button", { name: "Check it on this PC" }).click();
  await page().waitForFunction(() => sqlPage.ref?.lakehouse_id === "lh1");
  assert.strictEqual(await page().evaluate(() => sqlPage.tabs[sqlPage.active].sql), "SELECT region FROM main.sales.orders");
  assert.strictEqual(await page().evaluate(() => sqlPage.tabs[sqlPage.active].dialect), "spark");
});

test("a Snowflake table opens in the SQL editor and previews rows after a click", { skip }, async () => {
  app.calls.length = 0;
  warehouseState = "started";
  await page().evaluate(() => localStorage.removeItem("kf.sql.platform.noask"));
  await page().evaluate(() => { sfState.conns = null; Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null, notice: null, filter: "", preview: null }); go("snowflake_objects"); });
  for (const name of ["ANALYTICS", "SALES", "ORDERS"]) {
    await page().locator(".sf-tree .sf-node-btn", { hasText: new RegExp(`^(▸ |▾ )?${name}$`) }).click();
  }
  const d = page().locator(".sf-detail");
  await d.locator(".sql-platform-preview button").waitFor();
  assert.strictEqual(calls("platform_sql_preview").length, 0, "nothing runs until a click");
  await shot("3a-before-preview.png");
  // From the keyboard: a declined confirm gives focus back to Preview rows; after the read, focus is on
  // Refresh and the rows are announced, as the button that started the read is gone.
  await d.getByRole("button", { name: "Preview rows" }).focus();
  await page().keyboard.press("Enter");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await page().waitForFunction(() => document.activeElement?.textContent === "Preview rows");
  await page().keyboard.press("Enter");
  await dialog().getByRole("button", { name: "Run on ANALYST_WH" }).click();
  await d.locator(".sql-platform-rows table").waitFor();
  await page().waitForFunction(() => document.activeElement?.textContent === "Refresh");
  await page().waitForFunction(() => document.getElementById("announce").textContent === "Showing 3 rows from ANALYST_WH");
  assert.deepStrictEqual(calls("platform_sql_preview").at(-1).parts, ["ANALYTICS", "SALES", "ORDERS"]);
  assert.match(await d.locator(".sql-platform-preview").textContent(), /First 3 rows, read on ANALYST_WH as role ANALYST at .*Not cached\./);
  await shot("3b-rows.png");
  await d.getByRole("button", { name: "Open in SQL editor" }).click();
  await page().locator(".platform-page .sql-edit .cm-editor").waitFor();
  assert.strictEqual(await page().evaluate(() => sqlPage.editor.text()), 'SELECT * FROM "ANALYTICS"."SALES"."ORDERS" LIMIT 100;');
  assert.deepStrictEqual(calls("platform_sql_select").at(-1), { connection: "profile:team:sf", parts: ["ANALYTICS", "SALES", "ORDERS"] });
});

test("with Preview hidden there's no picker, and a platform page goes back to Fabric", { skip }, async () => {
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: false } }; renderQuery(); });
  await page().waitForFunction(() => sqlPage.ref?.lakehouse_id === "lh1");
  assert.strictEqual(await page().locator(".sql-runs-on").count(), 0);
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: true } }; });
});

test("no page errors", { skip }, async () => {
  assert.deepStrictEqual(app.errors, []);
});
