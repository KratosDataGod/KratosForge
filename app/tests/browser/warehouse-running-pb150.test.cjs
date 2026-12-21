// Running now on the warehouse's Monitoring tab (PB-150, WR-1142): the list, the own-only note, the empty
// state, this app's own row, Stop with its danger confirm, and Stop in Prod with the warehouse's name typed.
// Every engine call is mocked: nothing reaches Fabric.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const calls = (m) => app.calls.filter((c) => c.method === m).map((c) => c.params);

const WS = "11111111-2222-3333-4444-555555555555";
const WH_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
const WH = { kind: "warehouse", workspace_id: WS, workspace_name: "kf_tenant_test", item_id: WH_ID, name: "SalesWH" };
const r = (session, who, more = {}) => ({ session, request: 1, started: null, elapsed_ms: 9000, status: "running", blocked_by: 0,
  wait_type: "", open_transactions: 0, who, mine: false, this_app: false, from: "Power BI", query: "SELECT 1", query_cut: false, blocking: 0, ...more });
const ROWS = [
  r(71, "dana@contoso.com", { elapsed_ms: 2892000, blocking: 2, open_transactions: 1, from: "Fabric query editor", query: "UPDATE dbo.FactSales SET Amount = Amount * 1.1" }),
  r(83, "etl@contoso.com", { status: "blocked", blocked_by: 71, from: "Pipeline" }),
  r(90, "sam@contoso.com", { status: "blocked", blocked_by: 71 }),
  r(95, "me@contoso.com", { mine: true, this_app: true, from: "KratosForge" }),
];

let running, stop;
before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    sql_queries_list: () => ({ places: [], queries: [] }),
    wh_monitoring_status: () => ({ workspace_id: WS, monitored: false, database: null, querysets: {}, problems: [], build_allowed: true, auto: false }),
    wh_running: () => running(),
    wh_running_stop: (p) => stop(p),
  } });
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  running = () => ({ warehouse: "SalesWH", everyone: true, prod: false, updated: new Date().toISOString(), rows: ROWS });
  stop = (p) => ({ session: p.session, stopped: true, warehouse: "SalesWH" });
  await page().evaluate(() => {
    sqlPage.whMonitor = null; sqlPage.whMonitorShown = false;
    const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
    go("home");
  });
});

const mon = () => page().locator(".wh-mon");
const openRunning = async () => {
  await page().evaluate((ref) => openWarehouseQuery(ref), WH);
  await page().waitForSelector(".warehouse-page");
  await page().getByRole("button", { name: "Monitoring", exact: true }).click();
  await mon().getByRole("button", { name: "See what's running now" }).click();
  await mon().getByText(/running|Nothing running/).first().waitFor();
};
const toastSays = (text) => page().waitForFunction((t) => document.getElementById("toast").textContent === t, text);

test("an Admin sees everyone's queries, who blocks whom, and this app's own row offers Cancel in editor", { skip }, async () => {
  await openRunning();
  await mon().getByText("4 queries running").waitFor();
  const cells = await mon().locator(".wh-mon-table tbody tr").first().locator("td").allInnerTexts();
  assert.deepStrictEqual(cells.slice(0, 3), ["71", "dana@contoso.com", "48 min 12 s"]);
  assert.match(cells[3], /Holding a lock · 2 waiting/);
  await mon().getByText("Waiting on session 71").first().waitFor();
  assert.strictEqual(await mon().getByRole("button", { name: /^Stop session/ }).count(), 3, "no Stop on this app's own row");
  await mon().getByRole("button", { name: "Cancel in editor" }).click();
  await page().waitForFunction(() => !sqlPage.whMonitorShown);
});

test("someone who isn't an Admin is told once, and gets no Stop", { skip }, async () => {
  running = () => ({ warehouse: "SalesWH", everyone: false, prod: false, updated: "", rows: [ROWS[3]] });
  await openRunning();
  await mon().getByText("You see only your own queries here. A workspace Admin sees everyone's and can stop them.").waitFor();
  assert.strictEqual(await mon().getByRole("button", { name: /^Stop session/ }).count(), 0);
});

test("nothing running points to the completed-query views", { skip }, async () => {
  running = () => ({ warehouse: "SalesWH", everyone: true, prod: false, updated: "", rows: [] });
  await openRunning();
  await mon().getByText("No queries are running on SalesWH right now. Slowest queries and Failures show what ran before.").waitFor();
});

test("Stop asks first, Keep it running stops nothing, and the stop names the person and rolls back", { skip }, async () => {
  await openRunning();
  await mon().getByRole("button", { name: "Stop session 71" }).click();
  const dlg = page().getByRole("dialog");
  await dlg.getByText("This stops everything dana@contoso.com is running in session 71 on SalesWH, and rolls back the work it hasn't committed.").waitFor();
  await dlg.getByText(/Waiting on it: 2 queries \(sessions 83 and 90\)/).waitFor();
  await dlg.getByRole("button", { name: "Keep it running" }).click();
  assert.deepStrictEqual(calls("wh_running_stop"), []);
  await mon().getByRole("button", { name: "Stop session 71" }).click();
  await page().getByRole("dialog").getByRole("button", { name: "Stop session 71" }).click();
  await toastSays("Session 71 was stopped. Its uncommitted changes are being rolled back.");
  const sent = calls("wh_running_stop").at(-1);
  assert.deepStrictEqual({ session: sent.session, who: sent.who, confirm: sent.confirm, confirm_name: sent.confirm_name },
    { session: 71, who: "dana@contoso.com", confirm: true, confirm_name: "" });
});

test("in Prod the warehouse's name must be typed before Stop is enabled", { skip }, async () => {
  running = () => ({ warehouse: "SalesWH", everyone: true, prod: true, updated: "", rows: ROWS });
  await openRunning();
  await mon().getByRole("button", { name: "Stop session 71" }).click();
  const dlg = page().getByRole("dialog");
  await dlg.getByText("Stop session 71 in a Prod workspace?").waitFor();
  const go = dlg.getByRole("button", { name: "Stop session 71" });
  assert.ok(await go.isDisabled());
  await dlg.getByRole("textbox").fill("saleswh");
  assert.ok(await go.isDisabled(), "the name is matched exactly");
  await dlg.getByRole("textbox").fill("SalesWH");
  await go.click();
  await toastSays("Session 71 was stopped. Its uncommitted changes are being rolled back.");
  assert.strictEqual(calls("wh_running_stop").at(-1).confirm_name, "SalesWH");
});

test("with warehouse changes turned off, the list still shows and says why there's no Stop", { skip }, async () => {
  const off = "Stopping a session changes the warehouse, and warehouse changes are turned off in Settings > SQL by your organization. Ask IT if you need to stop sessions.";
  running = () => ({ warehouse: "SalesWH", everyone: true, prod: false, stop_allowed: false, stop_off: off, updated: "", rows: ROWS });
  await openRunning();
  await mon().getByText(off).waitFor();
  await mon().getByText("4 queries running").waitFor();
  assert.strictEqual(await mon().getByRole("button", { name: /^Stop session/ }).count(), 0);
});
