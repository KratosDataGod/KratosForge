// OPT-005: Optimize > Overview's dashboard (app/ui/optimize.js optimizeDashboard). Work done in the
// last 30 days, then savings grouped by classification: never added together, Measured and Estimated
// say why they're empty instead of 0, Potential and Unknown are counts, and a figure opens its
// evidence. Without the dashboard read the page still lists the findings.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, startupReads, axeSource, axeFindings } = require("./harness.cjs");
// axe covers dialogs (#1673, ui.test.cjs): the evidence case below runs axe while it is open.
// axe covers dialogs: optimize.js:optimizeSavingEvidence

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
let app;
const page = () => app.page;
const copy = (x) => JSON.parse(JSON.stringify(x));

const CONN = { workspace_id: "w1", workspace_name: "Platform", lakehouse_id: "lh", lakehouse_name: "FabricDesktop_Central", schemas: true, schema_version: 4, access: "write" };
const WORK = { days: 30, open_findings: 27, open_by_rule: [{ name: "small_files", count: 9 }, { name: "needs_vacuum", count: 6 }, { name: "empty", count: 7 }, { name: "access", count: 5 }],
  fixed: 41, fixed_by_kind: [{ name: "optimize", count: 38 }, { name: "vacuum", count: 3 }], dismissed: 5, installations: 6, last_analysis: new Date().toISOString() };
const EMPTY = { days: 30, open_findings: 0, open_by_rule: [], fixed: 0, fixed_by_kind: [], dismissed: 0, installations: 0, last_analysis: null };
const TODAY = { work: WORK, savings: { measured: { rows: 0, totals: [], evidence: [] }, estimated: { rows: 0, totals: [], evidence: [] },
  potential: { recommendations: 14 }, unknown: { fixes: 22 } } };
const ev = (id, value, method) => ({ savings_id: id, workload_key: id, category: "measured_cu", metric: "fabric_job_cu", unit: "cu_hours", value, method,
  confidence: "high", assumptions: "the same notebook code revision", baseline_runs: 2, compared_runs: 2, period_start: "2026-12-12T00:00:00Z", period_end: "2026-12-17T00:00:00Z" });
const MEASURED = { work: WORK, savings: {
  measured: { rows: 2, totals: [{ unit: "cu_hours", value: 3.1 }], evidence: [ev("daily_sales_load", 0.42, "Fabric job CU, measured"), ev("orders_refresh", 2.68, "Fabric job CU, measured")] },
  estimated: { rows: 9, totals: [{ unit: "cu_hours", value: 11.8 }], evidence: [] }, potential: { recommendations: 14 }, unknown: { fixes: 19 } } };

let dash = TODAY;
let dashFails = false;
const mocks = {
  list_workspaces: () => [{ id: "w1", displayName: "Platform" }],
  xray: () => ({ result: null }),
  optimize_status: () => ({ allowed: true, default_name: "FabricDesktop_Central", active: copy(CONN), connections: [copy(CONN)], outbox: null }),
  optimize_findings: () => [],
  optimize_recommendations: () => [],
  optimize_dashboard: () => { if (dashFails) throw new Error("OSError: the lakehouse couldn't be read"); return copy(dash); },
};

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["app_settings", "save_app_settings", "cost_report"], mocks });
  await app.page.waitForFunction(() => typeof renderOptimize === "function" && !!state.settings);
  await startupReads(app);
  app.errors.length = 0;
});
after(async () => { await app?.close(); });
beforeEach(async () => {
  if (skip) return;
  dash = TODAY; dashFails = false;
  await page().evaluate(() => { closeDialog(); go("home"); });
});

async function overview() {
  await page().evaluate(() => { optimizePage.tab = "overview"; go("optimize"); });
  await page().waitForSelector(".page.optimize .opt-savings, .page.optimize .cmp-stats");
}
const tiles = () => page().locator(".opt-work .cmp-stat").evaluateAll((els) => els.map((e) => e.innerText.replace(/\s+/g, " ").trim()));
const groups = () => page().locator(".opt-saving").evaluateAll((els) => els.map((e) => e.innerText.replace(/\s+/g, " ").trim()));

test("today, with no baseline: work done, and Measured and Estimated say why they're empty, never 0", { skip }, async () => {
  await overview();
  assert.deepStrictEqual((await tiles()).slice(0, 3), ["27 Open findings 9 small files · 6 needs vacuum · 12 other", "41 Fixed 38 optimize · 3 vacuum", "5 Dismissed each with a reason"]);
  assert.match((await tiles())[3], /^6 Installations reporting last analysis just now$/);
  assert.deepStrictEqual(await groups(), [
    "Measured Not measured yet Needs a measured Fabric CU baseline and a measured run to compare with. How to start a baseline",
    "Estimated Not estimated yet Needs measured Fabric runs of the same workload to calibrate from. How to start a baseline",
    "Potential 14 recommendations not yet applied. Not a saving until applied and measured.",
    "Unknown 22 fixes with no baseline. Their effect isn't known."]);
  assert.match(await page().locator(".opt-savings").innerText(), /Figures in different groups are never added together\./);
  assert.strictEqual(await page().locator(".opt-savings button", { hasText: "Evidence" }).count(), 0);
});

test("with measured rows each group shows its own figure, and Evidence opens the rows behind it", { skip: noAxe }, async () => {
  dash = MEASURED;
  await overview();
  const g = await groups();
  assert.strictEqual(g[0], "Measured 3.1 CU h From 2 measured rows. Evidence");
  assert.strictEqual(g[1], "Estimated 11.8 CU h Calibrated, from 9 rows. Evidence");
  assert.doesNotMatch(await page().locator(".opt-savings").innerText(), /14\.9|total/i, "groups are never added together");
  await page().locator(".opt-saving.measured button", { hasText: "Evidence" }).click();
  await page().waitForFunction(() => document.querySelector(".dialog")?.getAttribute("aria-label") === "Measured: 3.1 CU h");
  const rows = await page().locator(".dialog tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].map((c) => c.textContent)));
  assert.strictEqual(rows.length, 2);
  assert.deepStrictEqual(rows[0].slice(0, 4), ["daily_sales_load", "0.42 CU h", "Fabric job CU, measured", "2, 2"]);
  assert.strictEqual(rows[0][5], "the same notebook code revision");
  assert.deepStrictEqual(await axeFindings(page(), ".dialog"), [], "evidence dialog");
  await page().locator(".dialog .dialog-actions button", { hasText: "Close" }).click();
});

test("rows left out of a figure are said, a demoted row and percentages are explained, and percent-only reads row by row", { skip }, async () => {
  const pct = { ...ev("orders_refresh", 40, "Fabric job duration"), unit: "percent" };
  const demoted = { ...ev("daily_sales_load", 0.5, "Fabric job CU"), baseline_runs: null, stored_as: "measured" };
  dash = { work: WORK, savings: {
    measured: { rows: 1, totals: [], evidence: [pct], left_out: { corrected: 1, older: 2 } },
    estimated: { rows: 1, totals: [{ unit: "cu_hours", value: 0.5 }], evidence: [demoted], left_out: { corrected: 0, older: 0 } },
    potential: { recommendations: 0 }, unknown: { fixes: 0 } } };
  await overview();
  const g = await groups();
  assert.strictEqual(g[0], "Measured Percentages, shown row by row From 1 measured row. Left out: 1 corrected or reversed, 2 replaced by a later measurement. Evidence");
  assert.strictEqual(g[1], "Estimated 0.5 CU h Calibrated, from 1 row. Evidence");
  await page().locator(".opt-saving.measured button", { hasText: "Evidence" }).click();
  await page().waitForFunction(() => document.querySelector(".dialog")?.getAttribute("aria-label") === "Measured: percentages, shown row by row");
  assert.match(await page().locator(".dialog").innerText(), /Percentages are shown on their rows and never added up\./);
  await page().locator(".dialog .dialog-actions button", { hasText: "Close" }).click();
  await page().locator(".opt-saving.estimated button", { hasText: "Evidence" }).click();
  assert.match(await page().locator(".dialog").innerText(), /Rows marked Measured that lack a baseline or compared runs are shown here as Estimated\./);
  await page().locator(".dialog .dialog-actions button", { hasText: "Close" }).click();
});

test("an empty lakehouse shows zeros for work and no breakdowns", { skip }, async () => {
  dash = { ...TODAY, work: EMPTY, savings: { ...TODAY.savings, potential: { recommendations: 0 }, unknown: { fixes: 0 } } };
  await overview();
  assert.deepStrictEqual(await tiles(), ["0 Open findings", "0 Fixed", "0 Dismissed", "0 Installations reporting"]);
});

test("when the dashboard can't be read, the old tiles and the findings list still show", { skip }, async () => {
  dashFails = true;
  await overview();
  assert.strictEqual(await page().locator(".opt-savings").count(), 0);
  assert.match(await page().locator(".page.optimize .cmp-stats").innerText(), /Problems found/);
});

test("axe finds nothing serious on the dashboard", { skip: noAxe }, async () => {
  dash = MEASURED;
  await overview();
  assert.deepStrictEqual(await axeFindings(page(), ".optimize-body"), []);
});
