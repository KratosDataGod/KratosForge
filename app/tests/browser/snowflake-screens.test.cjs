// Snowflake in the app (Preview, snowflake.js; mockup screens 3a to 5c): Workspaces > Snowflake reads
// objects with SHOW and never asks; Monitor > Snowflake and Optimize > Cost's Snowflake credits ask first,
// naming the warehouse, the account and its auto-suspend, and run only after the confirm. The engine calls
// are fakes here: nothing reaches Snowflake.
// axe covers dialogs: snowflake.js:sfConfirm
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const SHOTS = process.env.SCREENSHOT_DIR;
const conn = (x) => ({ label: "", key: "", host: "", account: "", method: "", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "", role: "", ...x });
const SF = conn({ id: "analytics", platform: "snowflake", account: "contoso-xy12345", method: "keypair", role: "ANALYST", warehouse_id: "ANALYTICS_WH", catalog: "SALES_DB" });
// A second account, for the cases where the connection changes on another page.
const FIN = conn({ id: "finance", platform: "snowflake", account: "fabrikam-ab98765", method: "keypair", role: "AUDITOR", warehouse_id: "FIN_WH", catalog: "FIN_DB" });
const A = "profile:team:analytics", B = "profile:team:finance";
let profiles = [SF];
const PROFILES = () => ({ active: "default", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [], connections: profiles }],
  databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });

const page = (items, next = "") => ({ ok: true, schema: "snowflake-objects@1", role: "ANALYST", items: items.map((name) => (typeof name === "string" ? { name } : name)), next, limit: 200 });
const NO_USAGE = "Database FINANCE_DB doesn't exist, or role ANALYST can't see it. Check the name, or ask for USAGE on the database for your role.";
let movedA = false;  // Settings pointed analytics at another account, under the same key
let held = null;  // while an array, snowflake_objects answers wait here until released
function objects(p) {
  if (held) return new Promise((answer) => held.push(() => answer(objectsNow(p))));
  return objectsNow(p);
}
function objectsNow(p) {
  if (p.connection === A && movedA) return p.kind === "databases" ? page(["NORTH_DB"]) : page(["RAW"]);
  if (p.connection === B) return p.kind === "databases" ? page(["FIN_DB", "AUDIT_DB"]) : page(["LEDGER"]);
  if (p.kind === "databases") return page(["SALES_DB", "FINANCE_DB", "SNOWFLAKE_SAMPLE_DATA"]);
  if (p.kind === "schemas") return p.database === "FINANCE_DB" ? { ok: false, error: NO_USAGE, items: [] } : page(["PUBLIC", "STAGING"]);
  if (p.kind === "tables") return page(["ORDERS", "CUSTOMERS"], "CUSTOMERS");
  return page(["V_ORDERS_DAILY"]);
}
const col = (name, type, extra = {}) => ({ name, type: type.type || type, precision: type.precision, scale: type.scale, nullable: false, comment: "", ...extra });
function object(p) {
  if (p.view) {
    return { ok: true, kind: "view", object: { name: p.name, owner: "ANALYST", secure: false, materialized: false,
      text: "SELECT ORDER_DATE, COUNT(*) AS ORDERS, SUM(AMOUNT) AS AMOUNT\nFROM SALES_DB.PUBLIC.ORDERS GROUP BY ORDER_DATE" },
    columns: { items: [col("ORDER_DATE", "DATE"), col("ORDERS", { type: "FIXED", precision: 18, scale: 0 }), col("AMOUNT", { type: "FIXED", precision: 24, scale: 2 })], total: 3, next: null } };
  }
  return { ok: true, kind: "table", object: { name: p.name, kind: "TABLE", rows: 48213904, bytes: 3328599654, owner: "SYSADMIN", created_on: "2025-03-14 10:00:00", cluster_by: "(ORDER_DATE)" },
    columns: { items: [col("ORDER_ID", { type: "FIXED", precision: 38, scale: 0 }), col("CUSTOMER_ID", { type: "FIXED", precision: 38, scale: 0 }), col("ORDER_DATE", "DATE"),
      col("AMOUNT", { type: "FIXED", precision: 12, scale: 2 }, { nullable: true, comment: "Gross, in USD" })], total: 9, next: 4 } };
}
const ABOUT = { account: "contoso-xy12345", role: "ANALYST", database: "SALES_DB" };
const WH = { name: "ANALYTICS_WH", state: "suspended", size: "X-Small", auto_suspend: 600 };
let wh = WH;   // what SHOW WAREHOUSES says, in the needs_confirm answer
const at = (mins) => new Date(Date.now() - mins * 60000).toISOString();
// Built when a read is answered, so the times are minutes before that read, not before the file loaded.
const QUERIES = () => [
  { query_id: "01b2c3d4-0000-aaaa-0000-000000000001", status: "success", text: "SELECT ORDER_DATE, SUM(AMOUNT) FROM ORDERS GROUP BY 1", duration_ms: 2400,
    warehouse: "ANALYTICS_WH", warehouse_size: "X-Small", rows: 731, role: "ANALYST", database: "SALES_DB", schema: "PUBLIC", started: at(3), error_code: "", error: "" },
  { query_id: "01b2c3d4-0000-aaaa-0000-000000000002", status: "failed_with_error", text: "SELECT * FROM CUSTOMER WHERE REGION = 'EMEA'", duration_ms: 200,
    warehouse: "ANALYTICS_WH", warehouse_size: "X-Small", rows: 0, role: "ANALYST", database: "SALES_DB", schema: "PUBLIC", started: at(7),
    error_code: "002003", error: "SQL compilation error: Object 'CUSTOMER' does not exist or not authorized." },
  { query_id: "01b2c3d4-0000-aaaa-0000-000000000003", status: "running", text: "CREATE TABLE STAGING.ORDERS_COPY AS SELECT * FROM ORDERS", duration_ms: null,
    warehouse: "LOAD_WH", warehouse_size: "Medium", rows: null, role: "ANALYST", database: "SALES_DB", schema: "STAGING", started: at(21), error_code: "", error: "" },
];
const CREDIT_ROWS = [
  { date: "2026-11-22", warehouse: "ANALYTICS_WH", credits: 4.41, credits_compute: 4.1, credits_cloud_services: 0.31 },
  { date: "2026-11-22", warehouse: "LOAD_WH", credits: 12.88, credits_compute: 12, credits_cloud_services: 0.88 },
  { date: "2026-11-21", warehouse: "ANALYTICS_WH", credits: 4.12, credits_compute: 3.85, credits_cloud_services: 0.27 },
];

let app;
const shown = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings", "cost_report", "optimize_status"],
    mocks: {
      readiness_check: () => [],
      engine_profiles: PROFILES,
      engine_connections: () => ({ connections: [] }),
      databricks_billing_last: () => ({}),
      snowflake_objects: objects,
      snowflake_object: object,
      snowflake_history: (p) => (p.confirmed ? { ...ABOUT, schema: "snowflake-history@1", ok: true, warehouse: "ANALYTICS_WH", hours: p.hours, queries: QUERIES(),
        read_at: new Date().toISOString() } : { ...ABOUT, needs_confirm: true, warehouse: wh }),
      snowflake_credits: (p) => (p.confirmed ? { ...ABOUT, ok: true, warehouse: "ANALYTICS_WH", days: 30, unit: "snowflake_credits",
        source: "SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY", latency_hours: 3, cloud_services_latency_hours: 6, rows: CREDIT_ROWS, more: false, dropped: 0,
        read_at: new Date().toISOString() } : { ...ABOUT, needs_confirm: true, warehouse: wh }),
    },
  });
  await shown().waitForFunction(() => typeof go === "function" && typeof renderSnowflakeObjects === "function" && !!document.querySelector(".rail-item"));
  await shown().evaluate(() => { try { localStorage.removeItem("kf.snowflake.history.noask"); } catch { /* none kept */ } });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

// The view scrolls inside the window, so the window grows to the page's height for the picture.
async function shot(name) {
  if (!SHOTS) return;
  const extra = await shown().evaluate(() => Math.max(0, ...[...document.querySelectorAll("*")]
    .filter((el) => /auto|scroll/.test(getComputedStyle(el).overflowY)).map((el) => el.scrollHeight - el.clientHeight)));
  await shown().setViewportSize({ width: 1280, height: Math.ceil(1000 + extra + 8) });
  await shown().screenshot({ path: path.join(SHOTS, name) });
  await shown().setViewportSize({ width: 1280, height: 1000 });
}
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);
const node = (name) => shown().locator(".sf-tree .sf-node-btn", { hasText: new RegExp(`^(▸ |▾ )?${name}$`) });

async function openObjects() {
  await shown().evaluate(() => { sfState.conns = null; Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null, notice: null, filter: "" }); go("snowflake_objects"); });
  await shown().locator(".sf-tree, .sf-none").first().waitFor({ timeout: 10000 });
}

// ---------- Workspaces > Snowflake (3a to 3d) ----------

test("3a: a table's rows, size, owner, clustering and columns, read with SHOW and no warehouse", { skip }, async () => {
  app.calls.length = 0;
  await openObjects();
  assert.match(await shown().locator('.page [aria-label="Workspaces views"] [role="tab"][aria-selected="true"]').textContent(), /^Snowflake.*Preview/);
  assert.strictEqual(await shown().locator('select[aria-label="Connection"] option:checked').textContent(), "analytics (contoso-xy12345)");
  assert.strictEqual(await shown().locator('input[aria-label="Filter"]').getAttribute("placeholder"), "Starts with (case sensitive)");
  assert.match(await shown().locator(".sf-note").textContent(), /^Read with SHOW as role ANALYST\. No warehouse is used, so nothing resumes and no credits are used\.$/);
  await node("SALES_DB").click();
  await node("PUBLIC").click();
  await node("ORDERS").click();
  const d = shown().locator(".sf-detail");
  await d.locator("table").waitFor();
  assert.match(await d.locator("h2").textContent(), /^SALES_DB\.PUBLIC\.ORDERS$/);
  assert.deepStrictEqual(await d.locator("dl dt, dl dd").allTextContents(),
    ["Rows", "48,213,904", "Size", "3.1 GB", "Owner", "SYSADMIN", "Created", "2025-03-14", "Clustered by", "(ORDER_DATE)"]);
  assert.match(await d.locator("h3").first().textContent(), /^Columns \(9\)$/);
  const rows = await d.locator("tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].map((c) => c.textContent)));
  assert.deepStrictEqual(rows.slice(0, 4), [["ORDER_ID", "NUMBER(38,0)", "No", ""], ["CUSTOMER_ID", "NUMBER(38,0)", "No", ""],
    ["ORDER_DATE", "DATE", "No", ""], ["AMOUNT", "NUMBER(12,2)", "Yes", "Gross, in USD"]]);
  assert.match(rows[4][0], /^… 5 more/);
  // WR-1091 (Preview): Open in SQL editor and Preview rows on the connection's warehouse; nothing runs until a click.
  assert.deepStrictEqual(await d.locator(".sf-btns button").allTextContents(), ["Open in SQL editor", "Copy name", "Copy a SELECT"]);
  assert.deepStrictEqual(await d.locator(".sql-platform-preview button").allTextContents(), ["Preview rows"]);
  assert.match(await shown().locator(".sf-tree").textContent(), /Tables2\+.*ORDERS.*CUSTOMERS.*More….*Views1.*V_ORDERS_DAILY/);
  assert.ok(!app.calls.some((c) => /snowflake_(history|credits)/.test(c.method)), "nothing ran on a warehouse");
  await shot("3a-sf-table.png");
});

test("3b: a view's owner, definition and columns", { skip }, async () => {
  await node("V_ORDERS_DAILY").click();
  const d = shown().locator(".sf-detail");
  await d.locator("pre").waitFor();
  assert.match(await d.locator("h2").textContent(), /^SALES_DB\.PUBLIC\.V_ORDERS_DAILY$/);
  assert.deepStrictEqual(await d.locator("dl dt, dl dd").allTextContents(), ["Owner", "ANALYST", "Secure", "No"]);
  assert.match(await d.locator("pre").textContent(), /^SELECT ORDER_DATE, COUNT\(\*\) AS ORDERS/);
  assert.deepStrictEqual(await d.locator("tbody tr").allTextContents(), ["ORDER_DATEDATE", "ORDERSNUMBER(18,0)", "AMOUNTNUMBER(24,2)"]);
  assert.deepStrictEqual(calls("snowflake_object").at(-1), { connection: "profile:team:analytics", database: "SALES_DB", schema: "PUBLIC", name: "V_ORDERS_DAILY", view: true });
  await shot("3b-sf-view.png");
});

test("3c: a database the role can't see says what to ask for", { skip }, async () => {
  await node("FINANCE_DB").click();
  const d = shown().locator(".sf-detail");
  await d.locator(".sf-status").waitFor();
  assert.strictEqual(await d.locator(".sf-status").textContent(), `Not visible${NO_USAGE}`);
  await shot("3c-sf-no-usage.png");
});

test("the filter is the engine's prefix, for tables and views", { skip }, async () => {
  await openObjects();
  await shown().locator('input[aria-label="Filter"]').fill("OR");
  await shown().locator('input[aria-label="Filter"]').press("Enter");
  await node("SALES_DB").click();
  await node("PUBLIC").click();
  await node("ORDERS").waitFor();
  // ORDERS may already be on screen from an earlier test, so wait for the prefixed call itself.
  const prefixed = () => calls("snowflake_objects").some((p) => p.kind === "tables" && p.prefix === "OR");
  for (const end = Date.now() + 10000; !prefixed() && Date.now() < end;) await shown().waitForTimeout(50);
  assert.ok(prefixed(), "the tables call carries the filter as its prefix");
  assert.ok(calls("snowflake_objects").filter((p) => p.kind === "schemas").every((p) => p.prefix === ""));
});

test("a page redraw while the databases are read still shows them, and keeps what's typed in the filter", { skip }, async () => {
  // The databases answer waits until the app has drawn the page again, so it arrives for a page that
  // isn't on screen any more (CI 11-30 and 12-01: Reading databases… stayed, or the typed filter was lost).
  held = [];
  await shown().evaluate(() => { sfState.conns = null; Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null, notice: null, filter: "" }); go("snowflake_objects"); });
  while (!held.length) await shown().waitForTimeout(20);
  await shown().evaluate(() => render());
  const release = held;
  held = null;
  release.forEach((answer) => answer());
  await node("SALES_DB").waitFor();
  await shown().locator('input[aria-label="Filter"]').fill("CU");
  await shown().evaluate(() => render());
  assert.strictEqual(await shown().locator('input[aria-label="Filter"]').inputValue(), "CU", "the typed filter is still there");
  await shown().locator('input[aria-label="Filter"]').press("Enter");
  await node("SALES_DB").click();
  await node("PUBLIC").click();
  await node("CUSTOMERS").waitFor();
  assert.ok(calls("snowflake_objects").some((p) => p.kind === "tables" && p.prefix === "CU"));
  assert.deepStrictEqual(app.errors, []);
});

test("3d: no Snowflake connection says so and opens Connections", { skip }, async () => {
  profiles = [];
  await openObjects();
  const card = shown().locator(".sf-none");
  assert.strictEqual(await card.locator(".sf-status").textContent(), "Not set upThere's no Snowflake connection on this PC yet. Add one in Settings > Connections.");
  await shot("3d-sf-no-connection.png");
  await card.getByRole("button", { name: "Open Connections" }).click();
  await shown().waitForFunction(() => state.view === "settings" && state.settingsTab === "connections");
  profiles = [SF];
  await shown().evaluate(() => { sfState.conns = null; });
});

test("Workspaces > Snowflake has no serious axe findings", { skip: noAxe }, async () => {
  await openObjects();
  await node("SALES_DB").click();
  await node("PUBLIC").click();
  await node("ORDERS").click();
  await shown().locator(".sf-detail table").waitFor();
  assert.deepStrictEqual(await axeFindings(shown(), "#view .sf-objects"), []);
});

// ---------- Monitor > Snowflake (4a to 4d) ----------

async function openHistory() {
  await shown().evaluate(() => { Object.assign(sfState.history, { read: null, error: "", query: null, hours: 24 }); monitorPage.panel = "snowflake"; go("monitor"); });
  await shown().locator(".sf-history-card").waitFor({ timeout: 10000 });
}
const dialog = () => shown().locator("#dialog-root .dialog");

test("4a: the history isn't read until you ask, and says it uses credits", { skip }, async () => {
  app.calls.length = 0;
  await openHistory();
  assert.match(await shown().locator('.monitor-tabs [role="tab"][aria-selected="true"]').textContent(), /^Snowflake/);
  const card = shown().locator(".sf-history-card");
  assert.strictEqual(await card.locator("h2").textContent(), "Your queries");
  assert.deepStrictEqual(await card.locator('select[aria-label="Last"] option').allTextContents(), ["24 hours", "7 days"]);
  assert.strictEqual(await card.locator(".sf-status").textContent(),
    "Not readReading your history runs one query on ANALYTICS_WH, which uses credits. Choose Read history to see your queries.");
  assert.deepStrictEqual(calls("snowflake_history"), []);
  await shot("4a-history-not-read.png");
});

test("4b: Read history... names the warehouse, the account and the auto-suspend; Cancel runs nothing", { skip }, async () => {
  await shown().locator(".sf-history-card").getByRole("button", { name: "Read history..." }).click();
  await dialog().waitFor();
  const text = await dialog().textContent();
  assert.match(text, /Read your query history from Snowflake\?/);
  assert.match(text, /This runs one query on warehouse ANALYTICS_WH in contoso-xy12345, as role ANALYST\. If the warehouse is suspended, it resumes, and it uses credits until its own auto-suspend \(10 minutes\)\./);
  assert.match(text, /Reads INFORMATION_SCHEMA\.QUERY_HISTORY_BY_USER in SALES_DB: your own queries only\.Changes nothing in Snowflake\./);
  assert.match(text, /Don't ask again for this warehouse on this PC/);
  assert.deepStrictEqual(await dialog().locator("button").allTextContents().then((b) => b.filter((t) => /Cancel|Read history/.test(t))), ["Cancel", "Read history"]);
  await shot("4b-history-confirm.png");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  assert.deepStrictEqual(calls("snowflake_history"), [{ connection: "profile:team:analytics", hours: 24 }]);
});

test("the confirm has no serious axe findings", { skip: noAxe }, async () => {
  await shown().locator(".sf-history-card").getByRole("button", { name: "Read history..." }).click();
  await dialog().waitFor();
  assert.deepStrictEqual(await axeFindings(shown(), "#dialog-root .dialog"), []);
  await dialog().getByRole("button", { name: "Cancel" }).click();
});

test("4c: after the confirm, your queries newest first, a failed one flagged", { skip }, async () => {
  app.calls.length = 0;
  await shown().locator(".sf-history-card").getByRole("button", { name: "Read history..." }).click();
  await dialog().getByRole("button", { name: "Read history" }).click();
  await shown().locator(".sf-queries").waitFor();
  assert.deepStrictEqual(calls("snowflake_history"), [{ connection: "profile:team:analytics", hours: 24 }, { connection: "profile:team:analytics", hours: 24, confirmed: true, remembered: false }]);
  assert.match(await shown().locator(".sf-read-note").textContent(), /^Read Today \d\d:\d\d( [AP]M)? on ANALYTICS_WH, which uses Snowflake credits while it runs\.$/);
  assert.deepStrictEqual(await shown().locator(".sf-queries thead th").allTextContents(), ["Started", "Status", "Query", "Duration", "Warehouse", "Rows"]);
  const rows = await shown().locator(".sf-queries tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].slice(1).map((c) => c.textContent)));
  assert.deepStrictEqual(rows.slice(0, 3), [
    ["Succeeded", "SELECT ORDER_DATE, SUM(AMOUNT) FROM ORDERS GROUP BY 1", "2.4 s", "ANALYTICS_WH (X-Small)", "731"],
    ["Failed", "SELECT * FROM CUSTOMER WHERE REGION = 'EMEA'", "0.2 s", "ANALYTICS_WH (X-Small)", "·"],
    ["Running", "CREATE TABLE STAGING.ORDERS_COPY AS SELECT * FROM ORDERS", "21 min so far", "LOAD_WH (Medium)", "·"]]);
  assert.strictEqual(await shown().locator(".sf-queries tbody tr.flag").count(), 1);
  assert.match(rows[3][0] || (await shown().locator(".sf-queries tbody tr").last().textContent()),
    /Query text is cut at 500 characters, after anything that looks like a password or token is removed\./);
  assert.deepStrictEqual(await shown().locator(".sf-history-card .row button").allTextContents(), ["Read again..."]);
  await shot("4c-history-list.png");
});

test("4d: a failed query shows Snowflake's own error and the query", { skip: noAxe }, async () => {
  await shown().locator(".sf-queries tbody tr.flag").click();
  const q = shown().locator(".sf-query");
  await q.waitFor();
  assert.match(await q.locator("h2").textContent(), /^Query 01b2c3d4-0000-…$/);
  assert.strictEqual(await q.locator(".row .pill-s").textContent(), "Failed");
  const kv = await q.locator("dl dt, dl dd").allTextContents();
  assert.strictEqual(kv[0], "Started");
  // It started 7 minutes before the read: just after midnight that was yesterday, written as its date.
  if (/^Today /.test(kv[1])) assert.match(kv[1], /^Today \d\d:\d\d( [AP]M)?, 0\.2 s$/);
  else {
    assert.ok(await shown().evaluate(() => Date.now() - new Date().setHours(0, 0, 0, 0) < 30 * 60000), `${kv[1]}: not today, but it isn't just after midnight`);
    assert.match(kv[1], /^[A-Z][a-z]{2} \d{1,2}, \d{4}, \d{1,2}:\d\d( [AP]M)?, 0\.2 s$/);
  }
  assert.deepStrictEqual(kv.slice(2), ["Warehouse", "ANALYTICS_WH (X-Small)", "Role", "ANALYST", "Database", "SALES_DB.PUBLIC"]);
  assert.deepStrictEqual(await q.locator("h3").allTextContents(), ["Snowflake's error", "Query"]);
  assert.deepStrictEqual(await q.locator("pre").allTextContents(),
    ["002003: SQL compilation error: Object 'CUSTOMER' does not exist or not authorized.", "SELECT * FROM CUSTOMER WHERE REGION = 'EMEA'"]);
  await shot("4d-history-failed.png");
  if (axeSource) assert.deepStrictEqual(await axeFindings(shown(), "#view .sf-query"), []);
  await q.getByRole("button", { name: "Back to your queries" }).click();
  await shown().locator(".sf-queries").waitFor();
});

const NOASK = "kf.snowflake.history.noask";
const noAsk = () => shown().evaluate((k) => JSON.parse(localStorage.getItem(k) || "[]"), NOASK);
const UNCONFIRMED = { connection: "profile:team:analytics", hours: 24 };
const CONFIRMED = { ...UNCONFIRMED, confirmed: true, remembered: false };
const REMEMBERED = { ...UNCONFIRMED, confirmed: true, remembered: true };  // the audit line says "remembered choice"
async function readAgain() {
  app.calls.length = 0;
  await shown().locator(".sf-history-card").getByRole("button", { name: /^Read (again|history)\.\.\.$/ }).click();
  await shown().waitForFunction(() => !!document.querySelector("#dialog-root .dialog")
    || (!document.querySelector(".sf-history-card button[disabled]") && !!document.querySelector(".sf-queries")));
  await shown().waitForTimeout(200);
}

test("Don't ask again skips the confirm for that warehouse on this PC, only while it runs", { skip }, async () => {
  wh = WH;
  await openHistory();
  assert.strictEqual(await shown().locator(".sf-history-card").getByRole("button", { name: "Ask again before reading" }).count(), 0);
  await shown().locator(".sf-history-card").getByRole("button", { name: "Read history..." }).click();
  assert.strictEqual(await dialog().locator(".sf-why").count(), 0, "no reason line before the box is ticked");
  await dialog().locator('input[type="checkbox"]').check();
  await dialog().getByRole("button", { name: "Read history" }).click();
  await shown().locator(".sf-queries").waitFor();
  assert.deepStrictEqual(await noAsk(), ["contoso-xy12345/ANALYTICS_WH"]);  // pragma: allowlist secret

  // Running: the remembered choice reads at once, after the unconfirmed call that reads its state.
  wh = { ...WH, state: "started" };
  await readAgain();
  assert.strictEqual(await dialog().count(), 0, "no confirm while the warehouse runs");
  assert.deepStrictEqual(calls("snowflake_history"), [UNCONFIRMED, REMEMBERED]);

  // Suspended, suspending, or a state SHOW WAREHOUSES couldn't give: reading would resume it, so it asks.
  for (const w of [WH, { ...WH, state: "suspending" }, { name: "ANALYTICS_WH", error: "Warehouse ANALYTICS_WH doesn't exist, or the role can't use it." }]) {
    wh = w;
    await readAgain();
    assert.strictEqual(await dialog().count(), 1, `asks when the state is ${w.state || "unknown"}`);
    const why = await dialog().locator(".sf-why").allTextContents();
    assert.deepStrictEqual(why, w.state === "suspended" ? ["ANALYTICS_WH is suspended, so reading resumes it and uses credits. That's why you're asked even though you ticked Don't ask again."] : [],
      "the reason shows only for a suspended warehouse with the box ticked");
    await dialog().getByRole("button", { name: "Cancel" }).click();
    assert.deepStrictEqual(calls("snowflake_history"), [UNCONFIRMED], "nothing confirmed without the dialog");
  }
  wh = WH;
  await readAgain();
  await dialog().getByRole("button", { name: "Read history" }).click();
  await shown().waitForFunction(() => !document.querySelector(".sf-history-card button[disabled]"));
  assert.deepStrictEqual(calls("snowflake_history"), [UNCONFIRMED, CONFIRMED]);
  assert.deepStrictEqual(await noAsk(), ["contoso-xy12345/ANALYTICS_WH"], "kept once");  // pragma: allowlist secret
});

test("4e: Ask again before reading undoes Don't ask again for that warehouse", { skip: noAxe }, async () => {
  const card = shown().locator(".sf-history-card");
  const undo = card.getByRole("button", { name: "Ask again before reading" });
  assert.deepStrictEqual(await card.locator(".row button").allTextContents(), ["Read again...", "Ask again before reading"]);
  await shot("4e-history-ask-again.png");
  if (axeSource) assert.deepStrictEqual(await axeFindings(shown(), "#view .sf-history-card"), []);
  await undo.click();
  await shown().locator("#toast:not([hidden])").waitFor();
  assert.strictEqual(await shown().locator("#toast").textContent(), "KratosForge will ask before reading this warehouse's history again.");
  assert.deepStrictEqual(await noAsk(), []);
  assert.strictEqual(await undo.count(), 0);
  wh = { ...WH, state: "started" };
  await readAgain();
  assert.strictEqual(await dialog().count(), 1, "asks again, even while it runs");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  wh = WH;
});

test("Ask again before reading shows only for the warehouse that was ticked", { skip }, async () => {
  await shown().evaluate((k) => localStorage.setItem(k, JSON.stringify(["contoso-xy12345/OTHER_WH"])), NOASK);  // pragma: allowlist secret
  await openHistory();
  assert.strictEqual(await shown().locator(".sf-history-card").getByRole("button", { name: "Ask again before reading" }).count(), 0);
  await shown().evaluate((k) => localStorage.setItem(k, JSON.stringify(["CONTOSO-XY12345/analytics_wh"])), NOASK);  // pragma: allowlist secret
  await openHistory();
  await shown().locator(".sf-history-card").getByRole("button", { name: "Ask again before reading" }).click();
  assert.deepStrictEqual(await noAsk(), [], "names match as Snowflake's do, without case");
  await shown().evaluate((k) => localStorage.removeItem(k), NOASK);
});

// ---------- Optimize > Cost and savings > Snowflake credits (5a to 5c) ----------

async function openCredits() {
  await shown().evaluate(() => { Object.assign(sfState.credits, { read: null, error: "" }); optimizePage.tab = "cost"; go("optimize"); });
  await shown().locator(".sf-credits .sf-status, .sf-credits table").first().waitFor({ timeout: 15000 });
}

test("5a: credits aren't read until you ask; the section sits after the Databricks DBUs", { skip }, async () => {
  app.calls.length = 0;
  await openCredits();
  const card = shown().locator(".sf-credits");
  assert.ok(await shown().evaluate(() => {
    const dbx = document.querySelector(".dbx-cost"), sf = document.querySelector(".sf-credits");
    return !!dbx && !!(dbx.compareDocumentPosition(sf) & Node.DOCUMENT_POSITION_FOLLOWING);
  }), "after the Databricks section");
  assert.match(await card.locator(".row").first().textContent(), /^Snowflake creditsPreviewConnection.*Read credits\.\.\.$/);
  assert.strictEqual(await card.locator(".sf-read-note").textContent(),
    "Credits each warehouse used per day, from Snowflake's own metering. Reading them is a query, so it runs on a warehouse and uses credits itself.");
  assert.strictEqual(await card.locator(".sf-status").textContent(),
    "Not readRead the last 30 days to see credits per warehouse per day. This needs a role that can read SNOWFLAKE.ACCOUNT_USAGE.");
  assert.deepStrictEqual(calls("snowflake_credits"), []);
  await card.scrollIntoViewIfNeeded();
  await shot("5a-credits-not-read.png");
});

test("5b: Read credits... asks first, naming what it reads", { skip }, async () => {
  await shown().locator(".sf-credits").getByRole("button", { name: "Read credits..." }).click();
  await dialog().waitFor();
  const text = await dialog().textContent();
  assert.match(text, /Read 30 days of credits from Snowflake\?/);
  assert.match(text, /This runs one query on warehouse ANALYTICS_WH in contoso-xy12345, as role ANALYST\. If the warehouse is suspended, it resumes, and it uses credits until its own auto-suspend \(10 minutes\)\./);
  assert.match(text, /Reads SNOWFLAKE\.ACCOUNT_USAGE\.WAREHOUSE_METERING_HISTORY\.Changes nothing in Snowflake\./);
  assert.doesNotMatch(text, /Don't ask again/);
  await shot("5b-credits-confirm.png");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  assert.deepStrictEqual(calls("snowflake_credits"), [{ connection: "profile:team:analytics", days: 30 }]);
});

test("5c: after the confirm, credits per warehouse per day, Measured, and never money", { skip: noAxe }, async () => {
  await shown().locator(".sf-credits").getByRole("button", { name: "Read credits..." }).click();
  await dialog().getByRole("button", { name: "Read credits" }).click();
  const card = shown().locator(".sf-credits");
  await card.locator("table").waitFor();
  assert.deepStrictEqual(calls("snowflake_credits").at(-1), { connection: "profile:team:analytics", days: 30, confirmed: true });
  assert.deepStrictEqual(await card.locator("thead th").allTextContents(), ["Day", "Warehouse", "Compute", "Cloud services", "Credits used"]);
  const rows = await card.locator("tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].slice(1).map((c) => c.textContent)));
  assert.deepStrictEqual(rows, [["ANALYTICS_WH", "4.10", "0.31", "4.41"], ["LOAD_WH", "12.00", "0.88", "12.88"], ["ANALYTICS_WH", "3.85", "0.27", "4.12"]]);
  assert.match(await card.locator(".sf-measured").textContent(), /^MeasuredFrom SNOWFLAKE\.ACCOUNT_USAGE\.WAREHOUSE_METERING_HISTORY, read Today \d\d:\d\d( [AP]M)? on ANALYTICS_WH\. Days are UTC\. Snowflake's figures can lag by up to 3 hours, or 6 for cloud services\. Credits used are before Snowflake's daily cloud services adjustment, so they can be more than the credits billed\. No price is applied, so credits stay credits\.$/);
  assert.doesNotMatch(await card.textContent(), /\$|€|£|USD|EUR|saving|price per/i);
  await card.scrollIntoViewIfNeeded();
  await shot("5c-credits-read.png");
  if (axeSource) assert.deepStrictEqual(await axeFindings(shown(), "#view .sf-credits"), []);
});

test("credits always ask, even with Don't ask again ticked and the warehouse running", { skip }, async () => {
  await shown().evaluate((k) => localStorage.setItem(k, JSON.stringify(["contoso-xy12345/ANALYTICS_WH"])), NOASK);  // pragma: allowlist secret
  wh = { ...WH, state: "started" };
  app.calls.length = 0;
  await shown().locator(".sf-credits").getByRole("button", { name: /^Read (again|credits)\.\.\.$/ }).click();
  await dialog().waitFor();
  assert.doesNotMatch(await dialog().textContent(), /Don't ask again/);
  await dialog().getByRole("button", { name: "Cancel" }).click();
  assert.deepStrictEqual(calls("snowflake_credits"), [{ connection: "profile:team:analytics", days: 30 }]);
  wh = WH;
  await shown().evaluate((k) => localStorage.removeItem(k), NOASK);
});

// ---------- one connection shared by Workspaces, Monitor and Cost ----------

// The tree on Workspaces > Snowflake is read with A, SALES_DB open; the connection then changes on another page.
async function treeOnA() {
  profiles = [SF, FIN];
  await shown().evaluate((a) => { sfState.conns = null; sfUse(a); }, A);
  await openObjects();
  await node("SALES_DB").click();
  await node("PUBLIC").waitFor();
}
async function treeIsB() {
  await shown().evaluate(() => go("snowflake_objects"));
  await node("FIN_DB").waitFor({ timeout: 10000 });
  assert.doesNotMatch(await shown().locator(".sf-tree").textContent(), /SALES_DB|FINANCE_DB|PUBLIC/, "nothing of A's tree is drawn under B");
  await node("FIN_DB").click();
  await node("LEDGER").waitFor();
  const sent = calls("snowflake_objects");
  assert.ok(sent.length && sent.every((p) => p.connection === B), "every read after the change is on B");
  assert.ok(sent.every((p) => !["SALES_DB", "FINANCE_DB", "SNOWFLAKE_SAMPLE_DATA"].includes(p.database)), "none of A's names goes to B");
  assert.ok(sent.some((p) => p.kind === "schemas" && p.database === "FIN_DB"));
}
async function backToA() {
  profiles = [SF];
  await shown().evaluate((a) => { sfState.conns = null; sfUse(a); }, A);
}

test("a connection changed on Monitor reloads the Workspaces tree for it, and sends none of the last account's names", { skip }, async () => {
  await treeOnA();
  await openHistory();
  app.calls.length = 0;
  await shown().locator('select[aria-label="Snowflake connection"]').selectOption(B);
  await treeIsB();
  await backToA();
});

test("a connection changed on Cost reloads the Workspaces tree, and drops the last account's credits and history", { skip }, async () => {
  await treeOnA();
  await openHistory();
  await shown().locator(".sf-history-card").getByRole("button", { name: "Read history..." }).click();
  await dialog().getByRole("button", { name: "Read history" }).click();
  await shown().locator(".sf-queries").waitFor();
  await openCredits();
  await shown().locator(".sf-credits").getByRole("button", { name: "Read credits..." }).click();
  await dialog().getByRole("button", { name: "Read credits" }).click();
  await shown().locator(".sf-credits table").waitFor();
  app.calls.length = 0;
  await shown().locator('.sf-credits select[aria-label="Connection"]').selectOption(B);
  assert.strictEqual(await shown().locator(".sf-credits table").count(), 0, "A's credits aren't shown for B");
  assert.strictEqual(await shown().locator(".sf-credits").getByRole("button", { name: "Read credits..." }).count(), 1);
  await treeIsB();
  await shown().evaluate(() => { monitorPage.panel = "snowflake"; go("monitor"); });
  await shown().locator(".sf-history-card").waitFor();
  assert.strictEqual(await shown().locator(".sf-queries").count(), 0, "A's history isn't shown for B");
  assert.strictEqual(await shown().locator('select[aria-label="Snowflake connection"] option:checked').getAttribute("value"), B);
  await backToA();
});

test("a connection Settings points at another account under the same name reloads the tree, and sends none of the old names", { skip }, async () => {
  await treeOnA();
  // Settings > Connections: analytics now signs in to another account as another user.
  profiles = [{ ...SF, account: "northwind-zz11111", user: "DANA" }, FIN];
  movedA = true;
  app.calls.length = 0;
  await shown().evaluate(() => go("snowflake_objects"));
  await node("NORTH_DB").waitFor({ timeout: 10000 });
  assert.doesNotMatch(await shown().locator(".sf-tree").textContent(), /SALES_DB|FINANCE_DB|PUBLIC/);
  await node("NORTH_DB").click();
  await node("RAW").waitFor();
  const sent = calls("snowflake_objects");
  assert.ok(sent.every((p) => !["SALES_DB", "FINANCE_DB", "SNOWFLAKE_SAMPLE_DATA"].includes(p.database)), "none of the old account's names is sent");
  assert.strictEqual(await shown().locator('select[aria-label="Connection"] option:checked').textContent(), "analytics (northwind-zz11111)");
  movedA = false;
  await backToA();
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
