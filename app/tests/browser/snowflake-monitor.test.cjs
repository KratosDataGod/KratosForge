// Monitor > Snowflake > Tasks, Dynamic tables and Loads (Preview sfMonitor; mockup ux/platform-parity-next
// screens 2a to 2e): the lists come from SHOW with no confirm, each history waits for a confirm that names
// the warehouse, and nothing on the page runs, resumes, suspends or refreshes. The engine calls are fakes.
// axe covers dialogs: snowflake.js:sfConfirm
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const SHOTS = process.env.SCREENSHOT_DIR;
const SF = { id: "analytics", platform: "snowflake", account: "contoso-xy12345", method: "keypair", role: "ANALYST", warehouse_id: "ANALYST_WH",
  catalog: "ANALYTICS", label: "", key: "", host: "", cli: "", cluster_id: "", schema: "" };
const PROFILES = () => ({ active: "default", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [], connections: [SF] }],
  databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });
const CONN = "profile:team:analytics";
const ABOUT = { account: "contoso-xy12345", role: "ANALYST", database: "ANALYTICS" };
const WH = { name: "ANALYST_WH", state: "started", size: "X-Small", auto_suspend: 300 };
const ago = (mins) => new Date(Date.now() - mins * 60000).toISOString();
const soon = (mins) => new Date(Date.now() + mins * 60000).toISOString();

const TASKS = { ok: true, role: "ANALYST", more: false, items: [
  { database: "ANALYTICS", schema: "FINANCE", name: "CLOSE_DAY", schedule: "USING CRON 0 2 * * * America/Chicago", state: "suspended", warehouse: "TRANSFORM_WH", after: [], owner: "SYSADMIN" },
  { database: "ANALYTICS", schema: "SALES", name: "LOAD_ORDERS", schedule: "60 MINUTE", state: "started", warehouse: "TRANSFORM_WH", after: [], owner: "SYSADMIN" },
  { database: "ANALYTICS", schema: "SALES", name: "MERGE_<b>CUSTOMERS</b>", schedule: "", state: "started", warehouse: "", after: ["ANALYTICS.SALES.LOAD_ORDERS"], owner: "SYSADMIN" },
] };
const RUNS = () => [
  { database: "ANALYTICS", schema: "SALES", name: "LOAD_ORDERS", state: "scheduled", error_code: "", error: "", scheduled: soon(50), started: "", completed: "" },
  { database: "ANALYTICS", schema: "SALES", name: "LOAD_ORDERS", state: "failed", error_code: "100038", error: "Numeric value 'N/A' is not recognized",
    scheduled: ago(70), started: ago(70), completed: ago(69.3) },
  { database: "ANALYTICS", schema: "SALES", name: "MERGE_<b>CUSTOMERS</b>", state: "skipped", error_code: "", error: "", scheduled: ago(69), started: "", completed: "" },
  { database: "ANALYTICS", schema: "SALES", name: "LOAD_ORDERS", state: "succeeded", error_code: "", error: "", scheduled: ago(130), started: ago(130), completed: ago(129) },
];
const DYNAMIC = () => ({ ok: true, role: "ANALYST", more: false, items: [
  { database: "ANALYTICS", schema: "SALES", name: "CUSTOMER_360", target_lag: "DOWNSTREAM", refresh_mode: "Full", scheduling_state: "running", warehouse: "TRANSFORM_WH",
    data_timestamp: ago(101), rows: 1200, owner: "SYSADMIN" },
  { database: "ANALYTICS", schema: "SALES", name: "DAILY_REVENUE", target_lag: "1 hour", refresh_mode: "Incremental", scheduling_state: "running", warehouse: "TRANSFORM_WH",
    data_timestamp: ago(22), rows: 30, owner: "SYSADMIN" },
] });
const REFRESHES = () => [
  { database: "ANALYTICS", schema: "SALES", name: "CUSTOMER_360", state: "failed", error_code: "UPSTREAM_FAILED", error: "Insufficient privileges on SALES.CUSTOMERS",
    data_timestamp: ago(101), started: ago(101), completed: ago(100) },
  { database: "ANALYTICS", schema: "SALES", name: "DAILY_REVENUE", state: "succeeded", error_code: "", error: "", data_timestamp: ago(22), started: ago(22), completed: ago(21) },
];
const FILES = () => [
  { file: "s3://landing/orders_2026-12-20_1100.csv", loaded: ago(60), rows: 1881, parsed: 4020, errors: 2139, status: "Partially loaded",
    error: "Numeric value 'N/A' is not recognized", error_line: 1882, error_column: "AMOUNT" },
  { file: "s3://landing/orders_2026-12-20_1000.csv", loaded: ago(120), rows: 3994, parsed: 3994, errors: 0, status: "Loaded", error: "", error_line: null, error_column: "" },
];
const confirmed = (p, body) => (p.confirmed ? { ...ABOUT, ok: true, warehouse: "ANALYST_WH", hours: p.hours, read_at: new Date().toISOString(), ...body }
  : { ...ABOUT, needs_confirm: true, warehouse: WH });

let app;
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);
const dialog = () => page().locator("#dialog-root .dialog");
const card = () => page().locator(".sf-mon-card");

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      engine_profiles: PROFILES,
      engine_connections: () => ({ connections: [] }),
      snowflake_tasks: () => TASKS,
      snowflake_dynamic_tables: DYNAMIC,
      snowflake_task_runs: (p) => confirmed(p, { runs: RUNS() }),
      snowflake_refreshes: (p) => confirmed(p, { runs: REFRESHES() }),
      snowflake_loads: (p) => confirmed(p, { table: p.table, files: FILES() }),
      snowflake_history: (p) => confirmed(p, { queries: [] }),
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof sfMonDraw === "function" && !!document.querySelector(".rail-item"));
  await page().evaluate(() => { try { localStorage.removeItem("kf.snowflake.history.noask"); } catch { /* none kept */ } });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function shot(name) {
  await page().locator("#dialog-root .dialog").waitFor({ state: "detached" }).catch(() => {});
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, name), fullPage: true });
}
async function openView(label) {
  await page().evaluate(() => { monitorPage.panel = "snowflake"; go("monitor"); });
  await page().locator(".sf-mon-tabs").waitFor({ timeout: 10000 });
  await page().locator(".sf-mon-tabs").getByRole("tab", { name: label }).click();
}

test("Queries, Tasks, Dynamic tables and Loads sit in one tablist, and arrow keys move along it", { skip }, async () => {
  await openView("Queries");
  await page().locator(".sf-history").waitFor();
  const tabs = page().locator(".sf-mon-tabs [role=tab]");
  assert.deepStrictEqual(await tabs.allTextContents(), ["Queries", "Tasks", "Dynamic tables", "Loads"]);
  assert.deepStrictEqual(await tabs.evaluateAll((t) => t.map((x) => x.tabIndex)), [0, -1, -1, -1]);
  await tabs.first().focus();
  await page().keyboard.press("ArrowRight");
  await page().waitForFunction(() => document.activeElement?.textContent === "Tasks" && document.activeElement.getAttribute("aria-selected") === "true");
  await page().keyboard.press("ArrowLeft");
  await page().waitForFunction(() => document.activeElement?.textContent === "Queries" && document.activeElement.getAttribute("aria-selected") === "true");
  assert.deepStrictEqual(await tabs.evaluateAll((t) => t.map((x) => x.tabIndex)), [0, -1, -1, -1]);
});

test("2a: tasks come from SHOW with no confirm, and their runs aren't read until you ask", { skip }, async () => {
  await page().evaluate(() => sfMonForget());
  app.calls.length = 0;
  await openView("Tasks");
  await card().locator(".sf-tasks").waitFor();
  assert.deepStrictEqual(calls("snowflake_tasks"), [{ connection: CONN }]);
  assert.deepStrictEqual(calls("snowflake_task_runs"), []);
  assert.match(await card().locator(".sf-note").textContent(),
    /^Tasks come from SHOW TASKS, which needs no running warehouse\. Their runs come from TASK_HISTORY, one SELECT on ANALYST_WH, sent only when you ask\.$/);
  assert.deepStrictEqual(await card().locator(".sf-tasks thead th").allTextContents(), ["Task", "Schedule", "State", "Runs on", "Last run", "Next run"]);
  const rows = await card().locator(".sf-tasks tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].map((c) => c.textContent)));
  assert.deepStrictEqual(rows, [
    ["ANALYTICS.FINANCE.CLOSE_DAY", "CRON 0 2 * * * America/Chicago", "Suspended", "TRANSFORM_WH", "Not read", "—"],
    ["ANALYTICS.SALES.LOAD_ORDERS", "Every 60 min", "Started", "TRANSFORM_WH", "Not read", "Not read"],
    ["ANALYTICS.SALES.MERGE_<b>CUSTOMERS</b>", "After LOAD_ORDERS", "Started", "Serverless", "Not read", "After LOAD_ORDERS"],
  ], "Snowflake's text stays text");
  for (const verb of ["Execute", "Resume", "Suspend", "Run now"]) {
    assert.strictEqual(await page().getByRole("button", { name: new RegExp(`^${verb}`) }).count(), 0, `no ${verb}`);
  }
  await shot("2a-built-tasks.png");
});

test("2b: Read run history… names the warehouse and TASK_HISTORY; Cancel reads nothing", { skip }, async () => {
  app.calls.length = 0;
  await card().getByRole("button", { name: "Read run history…" }).click();
  await dialog().waitFor();
  const text = await dialog().textContent();
  assert.match(text, /Read task run history on ANALYST_WH\?/);
  assert.match(text, /This runs one query on warehouse ANALYST_WH in contoso-xy12345, as role ANALYST\./);
  assert.match(text, /Sends one SELECT on TASK_HISTORY in ANALYTICS, for the last 24 hours\.KratosForge sends only queries that read\./);
  await shot("2b-built-confirm.png");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  assert.deepStrictEqual(calls("snowflake_task_runs"), [{ connection: CONN, hours: 24 }]);
});

test("the confirm has no serious axe findings", { skip: noAxe }, async () => {
  await card().getByRole("button", { name: "Read run history…" }).click();
  await dialog().waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#dialog-root .dialog"), []);
  await dialog().getByRole("button", { name: "Cancel" }).click();
});

test("2c: after the confirm, each task's last and next run, and a run's error on a click", { skip }, async () => {
  app.calls.length = 0;
  await card().getByRole("button", { name: "Read run history…" }).click();
  await dialog().getByRole("button", { name: "Read history" }).click();
  await card().locator(".sf-read-note").waitFor();
  assert.strictEqual(await page().evaluate(() => document.activeElement.dataset.fkey), "sf-read-tasks", "focus stays on the read button through the read");
  assert.deepStrictEqual(calls("snowflake_task_runs"), [{ connection: CONN, hours: 24 }, { connection: CONN, hours: 24, confirmed: true, remembered: false }]);
  const cells = await card().locator(".sf-tasks tbody tr").evaluateAll((trs) => trs.map((tr) => [tr.cells[4].textContent, tr.cells[5].textContent]));
  assert.match(cells[0][0], /^No run in that time$/);
  assert.match(cells[1][0], /^Failed /);
  assert.notStrictEqual(cells[1][1], "Not read");
  assert.match(cells[2][0], /^Skipped /);
  assert.match(await card().locator(".sf-read-note").textContent(), /^Runs of the last 24 hours · read on ANALYST_WH today at \d/);
  await card().locator(".sf-tasks tbody tr").nth(1).locator(".sf-run").click();
  const detail = card().locator(".sf-run-detail");
  assert.match(await detail.locator("h3").textContent(), /^LOAD_ORDERS · run at /);
  assert.strictEqual(await page().evaluate(() => document.activeElement.tagName), "H3", "focus moves to the run");
  assert.match(await detail.textContent(), /Failed after 42 s · error 100038Numeric value 'N\/A' is not recognized/);
  await shot("2c-built-runs.png");
});

test("2d: dynamic tables with how far behind they are, and a failed refresh says why", { skip }, async () => {
  app.calls.length = 0;
  await openView("Dynamic tables");
  await card().locator(".sf-dynamic").waitFor();
  assert.deepStrictEqual(calls("snowflake_dynamic_tables"), [{ connection: CONN }]);
  assert.deepStrictEqual(await card().locator(".sf-dynamic thead th").allTextContents(),
    ["Dynamic table", "Target lag", "Behind now", "Refresh mode", "Scheduling", "Last refresh"]);
  const rows = await card().locator(".sf-dynamic tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].slice(0, 5).map((c) => c.textContent)));
  assert.deepStrictEqual(rows, [["ANALYTICS.SALES.CUSTOMER_360", "DOWNSTREAM", "1 h 41 min", "Full", "Running"],
    ["ANALYTICS.SALES.DAILY_REVENUE", "1 hour", "22 min", "Incremental", "Running"]]);
  await card().getByRole("button", { name: "Read refresh history…" }).click();
  assert.match(await dialog().textContent(), /Read refresh history on ANALYST_WH\?[\s\S]*DYNAMIC_TABLE_REFRESH_HISTORY/);
  await dialog().getByRole("button", { name: "Read history" }).click();
  await card().locator(".sf-dt-warn").waitFor();
  assert.strictEqual(await card().locator(".sf-dt-warn").textContent(),
    "CUSTOMER_360 is 1 h 41 min behind. Its last refresh failed: Insufficient privileges on SALES.CUSTOMERS");
  await shot("2d-built-dynamic.png");
});

test("2e: Loads reads COPY_HISTORY for the table you name, after the confirm", { skip }, async () => {
  app.calls.length = 0;
  await openView("Loads");
  await card().locator(".sf-loads-pick").waitFor();
  await card().getByRole("button", { name: "Read loads…" }).click();
  assert.match(await card().locator(".sf-status").textContent(), /Name the table to read its loads, as DATABASE\.SCHEMA\.TABLE\./);
  assert.deepStrictEqual(calls("snowflake_loads"), [], "nothing sent without a table");
  assert.deepStrictEqual(await page().evaluate(() => [document.activeElement.getAttribute("aria-invalid"), document.activeElement.getAttribute("aria-describedby")]),
    ["true", "sf-loads-error sf-loads-hint"], "focus goes to the table, which names the error");
  await card().getByRole("textbox", { name: "Table" }).fill("ANALYTICS.RAW.ORDERS_LANDING");
  await card().getByRole("combobox", { name: "Since" }).selectOption("167");
  await card().getByRole("button", { name: "Read loads…" }).click();
  assert.match(await dialog().textContent(), /Read load history on ANALYST_WH\?[\s\S]*Sends one SELECT on COPY_HISTORY in ANALYTICS for ANALYTICS\.RAW\.ORDERS_LANDING, for the last 7 days\./);
  await dialog().getByRole("button", { name: "Read history" }).click();
  await card().locator(".sf-loads").waitFor();
  assert.deepStrictEqual(calls("snowflake_loads").at(-1), { connection: CONN, hours: 167, table: "ANALYTICS.RAW.ORDERS_LANDING", confirmed: true, remembered: false });
  const rows = await card().locator(".sf-loads tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].filter((_, i) => i !== 1).map((c) => c.textContent)));
  assert.deepStrictEqual(rows, [
    ["orders_2026-12-20_1100.csv", "1,881 of 4,020", "2,139", "Partly loaded", "Numeric value 'N/A' is not recognized (line 1882)"],
    ["orders_2026-12-20_1000.csv", "3,994", "0", "Loaded", ""],
  ]);
  await shot("2e-built-loads.png");
});

// A policy that turns untried features off hides all of Monitor > Snowflake; without this feature id, the panel is queries only.
test("without the sfMonitor feature, Monitor > Snowflake shows only your queries", { skip }, async () => {
  await page().evaluate(() => { window.__sfMon = PREVIEW_FEATURES.sfMonitor; delete PREVIEW_FEATURES.sfMonitor; monitorPage.panel = "snowflake"; go("monitor"); });
  try {
    await page().locator(".sf-history").waitFor();
    assert.strictEqual(await page().locator(".sf-mon-tabs").count(), 0);
  } finally {
    await page().evaluate(() => { PREVIEW_FEATURES.sfMonitor = window.__sfMon; });
  }
});

test("with no Snowflake connection, every view keeps the tabs and says Not set up", { skip }, async () => {
  await page().evaluate(() => { window.__sfConns = sfConnections; sfConnections = async () => []; });
  try {
    for (const label of ["Tasks", "Queries", "Dynamic tables"]) {
      await openView(label);
      await page().locator(".sf-monitor .sf-none").waitFor();
      assert.deepStrictEqual(await page().locator(".sf-mon-tabs [role=tab]").allTextContents(), ["Queries", "Tasks", "Dynamic tables", "Loads"], label);
      assert.match(await page().locator(".sf-monitor .sf-none").textContent(), /Not set up/);
    }
  } finally {
    await page().evaluate(() => { sfConnections = window.__sfConns; sfState.monitor.view = "queries"; });
  }
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
