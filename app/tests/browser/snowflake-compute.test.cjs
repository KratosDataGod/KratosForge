// Workspaces > Snowflake > Compute (Preview, snowflake.js), from the approved mockup ux/platform-parity-next screen
// 1: the warehouses the connection's role sees, from SHOW WAREHOUSES (snowflake_warehouses), which uses no warehouse.
// Read only: no start, stop or resize. The engine call is a fake here: nothing reaches Snowflake.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, animationsDone } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const conn = (x) => ({ label: "", key: "", host: "", account: "", method: "", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "", role: "", ...x });
const SF = conn({ id: "acme", label: "acme", platform: "snowflake", account: "acme-dev", method: "keypair", role: "ANALYST", warehouse_id: "ANALYST_WH" });
const PROFILES = () => ({ active: "team", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [], connections: [SF] }],
  databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });
const wh = (x) => ({ state: "suspended", size: "Medium", type: "Standard", auto_suspend: 300, auto_resume: true, running: 0, queued: 0,
  min_clusters: 1, max_clusters: 1, scaling_policy: "Standard", resource_monitor: "", owner: "SYSADMIN", comment: "", credits_per_hour: 4, ...x });
const ITEMS = [
  wh({ name: "ANALYST_WH", state: "started", size: "X-Small", running: 1, credits_per_hour: 1 }),
  wh({ name: "LOAD_WH", state: "resuming", size: "Small", auto_suspend: 600, queued: 2, max_clusters: 3, owner: "LOADER",
    resource_monitor: "LOAD_MONTHLY", comment: "Nightly COPY INTO <b>from</b> the landing stage", credits_per_hour: 2 }),
  wh({ name: "ML_WH", type: "Snowpark-optimized", auto_resume: false, owner: "ML_ADMIN", credits_per_hour: null }),
  wh({ name: "TRANSFORM_WH", auto_suspend: 60 }),
];
let answer = () => ({ ok: true, role: "ANALYST", account: "acme-dev", connection_warehouse: "ANALYST_WH", items: ITEMS, more: false });

let app;
const page = () => app.page;
const calls = (m) => app.calls.filter((c) => c.method === m);

before(async () => {
  if (skip) return;
  app = await openApp({ viewport: { width: 1280, height: 900 },
    mocks: { readiness_check: () => [], engine_profiles: PROFILES, snowflake_warehouses: (p) => answer(p), snowflake_objects: () => ({ ok: true, items: [], next: "" }) } });
  await page().waitForFunction(() => typeof renderSnowflakeCompute === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

async function shot(name) {
  if (!SHOTS) return;
  await animationsDone(page());
  await page().screenshot({ path: path.join(SHOTS, name) });
}

test("Compute sits beside Objects and lists the role's warehouses from one read", { skip }, async () => {
  await page().evaluate(() => go("snowflake_objects"));
  await page().getByRole("tablist", { name: "Snowflake views" }).getByRole("tab", { name: /^Compute/ }).click();
  await page().locator(".sf-warehouses tbody tr").first().waitFor();
  assert.deepStrictEqual(calls("snowflake_warehouses").map((c) => c.params), [{ connection: "profile:team:acme" }]);
  assert.match(await page().locator(".sf-compute .sf-note").textContent(),
    /^Read with SHOW WAREHOUSES, which needs no running warehouse and uses no warehouse credits\. Nothing on this page starts, stops or resizes a warehouse\. Your role sees only the warehouses it has a privilege on\.$/);
  const heads = await page().locator(".sf-warehouses thead th").allTextContents();
  assert.deepStrictEqual(heads, ["Warehouse", "State", "Size", "Type", "Auto-suspend", "Auto-resume", "Queries now", "Owner", "Actions"]);
  const rows = await page().locator(".sf-warehouses tbody tr").allTextContents();
  assert.match(rows[0], /^ANALYST_WHStartedX-SmallStandardAfter 5 minOn1 running · 0 queuedSYSADMINOpen in SQL editor$/);
  assert.match(rows[1], /^LOAD_WHResumingSmallStandardAfter 10 minOn0 running · 2 queuedLOADER$/, "only the connection's warehouse opens in the SQL editor");
  assert.match(rows[2], /^ML_WHSuspendedMediumSnowpark-optimizedAfter 5 minOff—ML_ADMIN$/);
  assert.match(rows[3], /After 1 min/);
  assert.match(await page().locator(".sf-compute").textContent(), /4 warehouses · read /);
  for (const verb of ["Start", "Stop", "Resume", "Suspend", "Resize"]) {
    assert.strictEqual(await page().getByRole("button", { name: new RegExp(`^${verb}`) }).count(), 0, `no ${verb}`);
  }
  await shot("1a-built-compute.png");
});

test("a warehouse opens to its details, with the published rate only for a Standard warehouse", { skip }, async () => {
  await page().getByRole("button", { name: "LOAD_WH", exact: true }).click();
  const card = page().locator(".sf-compute .sf-detail");
  await card.locator("h2").waitFor();
  const kv = await card.locator(".sf-kv").textContent();
  assert.match(kv, /SizeSmall \(2 credits an hour per cluster while running, Snowflake's published rate\)/);
  assert.match(kv, /Clusters1 to 3, scaling policy Standard/);
  assert.match(kv, /Auto-suspendAfter 10 min idle/);
  assert.match(kv, /Auto-resumeOn\. A query sent to it starts it\./);
  assert.match(kv, /Resource monitorLOAD_MONTHLY/);
  assert.match(kv, /CommentNightly COPY INTO <b>from<\/b> the landing stage/, "Snowflake's text stays text");
  assert.match(await card.locator(".sf-wh-note").textContent(),
    /^Credits this warehouse used are on Optimize > Cost and savings > Snowflake credits\. To change its size or schedule, use Snowflake\. The SQL page runs on the connection's warehouse, ANALYST_WH\. To run on this one, pick it for the connection in Settings > Connections\.$/);
  await shot("1b-built-warehouse.png");
  await card.getByRole("button", { name: "Back to the list" }).click();
  await page().getByRole("button", { name: "ML_WH", exact: true }).click();
  assert.match(await page().locator(".sf-compute .sf-kv").textContent(), /SizeMedium(?!\s*\()/);
  assert.match(await page().locator(".sf-compute .sf-kv").textContent(), /Auto-resumeOff\. It runs only after someone resumes it\./);
  await page().getByRole("button", { name: "Back to the list" }).click();
});

test("Enter on a name focuses the warehouse's heading, and Back returns focus to that name", { skip }, async () => {
  await page().getByRole("button", { name: "LOAD_WH", exact: true }).focus();
  await page().keyboard.press("Enter");
  await page().locator(".sf-compute .sf-detail h2").waitFor();
  assert.deepStrictEqual(await page().evaluate(() => [document.activeElement.tagName, document.activeElement.textContent]), ["H2", "LOAD_WH"]);
  await page().getByRole("button", { name: "Back to the list" }).focus();
  await page().keyboard.press("Enter");
  await page().locator(".sf-warehouses").waitFor();
  assert.deepStrictEqual(await page().evaluate(() => [document.activeElement.className.includes("sf-wh-name"), document.activeElement.textContent]),
    [true, "LOAD_WH"]);
});

test("Open in SQL editor opens the SQL page on the connection's warehouse", { skip }, async () => {
  await page().locator(".sf-warehouses").getByRole("button", { name: "Open in SQL editor" }).click();
  await page().waitForFunction(() => state.view === "query" && sqlPage.ref?.kind === "snowflake" && sqlPage.ref.warehouse === "ANALYST_WH");
  assert.strictEqual(calls("platform_sql_start").length, 0, "nothing runs");
});

test("Refresh reads again; a role that sees none and a failed read say so", { skip }, async () => {
  await page().evaluate(() => go("snowflake_objects"));
  await page().locator(".sf-objects").first().waitFor();
  await page().evaluate(() => go("snowflake_compute"));  // the Snowflake tab remembers Compute
  await page().locator(".sf-warehouses").waitFor();
  answer = () => ({ ok: true, role: "ANALYST", items: [], more: false });
  await page().getByRole("button", { name: "Refresh" }).click();
  await page().getByText("None visible").waitFor();
  assert.match(await page().locator(".sf-compute .sf-status").textContent(), /Role ANALYST can't see any warehouse\. Ask your Snowflake admin for USAGE or MONITOR/);
  answer = () => ({ ok: false, items: [], error: "Snowflake refused the sign-in." });
  await page().getByRole("button", { name: "Refresh" }).click();
  await page().getByText("Not read").waitFor();
  assert.match(await page().locator(".sf-compute .sf-status").textContent(), /Snowflake refused the sign-in\./);
});

test("with preview features turned off by policy, there's no Compute view", { skip }, async () => {
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: false, source: "policy" } }; go("snowflake_compute"); });
  await page().waitForFunction(() => state.view !== "snowflake_compute");
  assert.strictEqual(await page().getByRole("tablist", { name: "Snowflake views" }).count(), 0);
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: true } }; });
});

test("no page errors", { skip }, async () => {
  assert.deepStrictEqual(app.errors, []);
});
