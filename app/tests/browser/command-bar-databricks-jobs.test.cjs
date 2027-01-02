// PB-149 follow-up (find-lists.js): Find (Ctrl+K) also finds the Databricks jobs and Lakeflow pipelines whose runs
// Monitor > Databricks listed, by name, labelled Databricks. Typing sends nothing; Enter opens Monitor > Databricks
// with the newest run of that name marked; Read lists again sends the same runs read; a connection Settings points
// at another workspace drops the list. The engine calls are fakes here: nothing reaches Databricks.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const OTHER = "https://adb-6543210987654321.3.azuredatabricks.net";
const NOW = Date.now();
let world = {};
const run = (id, name, kind = "job", ago = 1) => ({ kind, id, job_id: kind === "job" ? "j" + name : "", name, started: NOW - ago * 3_600_000,
  took_s: 60, outcome: "ok", result: "Succeeded", trigger: "Periodic", compute: "Job cluster", creator: "dev@contoso.com", url: "" });
const ROWS = () => [run("31", "nightly_sales", "job", 1), run("u9", "orders_cdc", "pipeline", 2), run("30", "nightly_sales", "job", 3),
  run("29", world.renamed ? "weekly_rollup_v2" : "weekly_rollup", "job", 4)];
const RUNS = (p) => (world.runsFail ? { signed_in: true, error: "Databricks didn't answer.", rows: [] }
  : { schema: "databricks-runs@1", host: HOST, signed_in: true, days: p.days, user: "dev@contoso.com", jobs: { ok: true }, pipelines: { ok: true },
    rows: ROWS() });

let app;
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);
const bar = () => page().locator("#palette");
const rows = () => page().locator("#palette .palette-item").allTextContents();

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      list_notebooks: () => [],
      engine_connections: () => ({ cli_config: "x", connections: [{ key: "cli:dev", label: "dev (Databricks CLI)", source: "cli",
        host: world.host || HOST, method: "cli", cli: "dev", warehouse_id: "", cluster_id: "", catalog: "", schema: "", remote_compute: "ask" }] }),
      databricks_runs: RUNS,
      databricks_run: () => ({ ...run("31", "nightly_sales"), tasks: [], parameters: {} }),
    },
  });
  await page().waitForFunction(() => typeof findHits === "function" && typeof databricksRunsPanel === "function" && !!document.querySelector(".rail-item")
    && state.settings && "show_preview" in state.settings);
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  world = {};
  await page().evaluate(() => { document.getElementById("palette")?.remove(); closeDialog(); go("home"); });
});

async function find(text) {
  await page().keyboard.press("Control+k");
  await bar().waitFor();
  if (text) await page().keyboard.type(text);
}
async function close() {
  if (await bar().count()) await page().keyboard.press("Escape");
}
// Open Monitor > Databricks, as a person would, so its runs are read.
async function readRuns() {
  await page().evaluate(() => { findLists.lists.clear(); Object.assign(dbxMon, { days: 1, mine: true, kind: "all", reveal: null }); monitorPage.panel = "databricks"; go("monitor"); });
  await page().locator(".dbx-runs tbody tr").first().waitFor({ timeout: 10000 });
}

test("jobs and Lakeflow pipelines listed in Monitor > Databricks are found by name, labelled Databricks, and typing sends nothing", { skip }, async () => {
  await readRuns();
  await page().evaluate(() => go("home"));
  app.calls.length = 0;
  await find("nightly");
  const all = await rows();
  assert.deepStrictEqual(all.filter((r) => /nightly_sales/.test(r)), ["nightly_salesJob · devDatabricks"], "a job with two runs shows once");
  assert.ok(!all.some((r) => /orders_cdc|weekly_rollup/.test(r)), "only names that match");
  assert.ok((await page().locator("#palette .palette-group").allTextContents()).includes("Databricks: Jobs and pipelines"));
  assert.strictEqual(await page().locator("#palette .palette-row", { hasText: "nightly_sales" }).count(), 0, "a job has no second action");
  assert.deepStrictEqual(app.calls.filter((c) => /^databricks_/.test(c.method)), [], "typing sends nothing to Databricks");
  await page().locator("#palette input").fill("orders");
  assert.ok((await rows()).includes("orders_cdcLakeflow pipeline · devDatabricks"));
  await close();
});

test("the Databricks chip keeps the jobs, and the footer says when Databricks was read", { skip }, async () => {
  await readRuns();
  await page().evaluate(() => go("home"));
  await find("weekly");
  await page().locator("#palette .palette-scopes .chip", { hasText: "Databricks" }).click();
  assert.deepStrictEqual(await rows(), ["weekly_rollupJob · devDatabricks"]);
  assert.match(await page().locator("#palette .palette-foot").textContent(), /Databricks: just now.*Read lists again/);
  await close();
});

test("Enter opens Monitor > Databricks with the job's newest run marked and focused", { skip }, async () => {
  await readRuns();
  await page().evaluate(() => { Object.assign(dbxMon, { kind: "pipeline" }); go("home"); });
  await find("nightly_sales");
  const at = await page().evaluate(() => paletteItems(document.querySelector("#palette input").value).findIndex((i) => i.label === "nightly_sales"));
  assert.ok(at >= 0);
  for (let i = 0; i < at; i++) await page().keyboard.press("ArrowDown");
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => state.view === "monitor" && document.activeElement?.dataset?.runName === "nightly_sales");
  assert.strictEqual(await page().evaluate(() => monitorPage.panel), "databricks");
  assert.strictEqual(await page().evaluate(() => dbxMon.kind), "all", "a Show filter that would hide it is cleared");
  const picked = await page().locator(".dbx-runs tr.picked").evaluateAll((trs) => trs.map((tr) => tr.rowIndex));
  assert.deepStrictEqual(picked, [1], "the newest of its two runs, the first row");
});

test("a job opened from the 7-day list asks for 7 days, and one no longer listed is said so", { skip }, async () => {
  await readRuns();
  await page().locator('.seg[aria-label="Last"] button', { hasText: "7 days" }).click();
  for (let i = 0; i < 100 && !calls("databricks_runs").some((c) => c.days === 7); i++) await page().waitForTimeout(50);
  await page().waitForFunction(() => findLists.lists.has(JSON.stringify(["databricks", "cli:dev", { kind: "runs", days: 7, mine: true }])));
  await page().evaluate(() => { findLists.lists.delete(JSON.stringify(["databricks", "cli:dev", { kind: "runs", days: 1, mine: true }])); go("home"); });
  world.renamed = true;
  app.calls.length = 0;
  await find("weekly_rollup");
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => state.view === "monitor" && document.querySelector(".dbx-runs tbody tr"));
  assert.deepStrictEqual(calls("databricks_runs"), [{ connection: "cli:dev", days: 7, mine: true }]);
  await page().waitForFunction(() => /weekly_rollup isn't in the runs list any more/.test(document.getElementById("announce")?.textContent || ""));
  assert.strictEqual(await page().locator(".dbx-runs tr.picked").count(), 0);
});

test("Read lists again sends the same runs read, keeps the list when it fails, and finds a renamed job", { skip }, async () => {
  await readRuns();
  await page().evaluate(() => go("home"));
  world.runsFail = true;
  app.calls.length = 0;
  await find("weekly");
  await page().locator("#palette .palette-foot button", { hasText: "Read lists again" }).click();
  await page().waitForFunction(() => !findLists.reading);
  assert.deepStrictEqual(calls("databricks_runs"), [{ connection: "cli:dev", days: 1, mine: true }], "the same read, with no other parameters");
  assert.ok((await rows()).includes("weekly_rollupJob · devDatabricks"), "a list that fails keeps what was read");
  world.runsFail = false;
  world.renamed = true;
  await page().locator("#palette .palette-foot button", { hasText: "Read lists again" }).click();
  await page().waitForFunction(() => !findLists.reading);
  await page().locator("#palette input").fill("weekly_rollup_v2");
  assert.ok((await rows()).includes("weekly_rollup_v2Job · devDatabricks"));
  await close();
});

test("a connection Settings points at another workspace drops the jobs it read", { skip }, async () => {
  await readRuns();
  world.host = OTHER;
  await page().evaluate(() => { monitorPage.panel = "local"; go("home"); });
  // Catalog reads the connections again when it opens, as after a change on Settings > Connections.
  await page().evaluate(async () => { const d = await rpc("engine_connections"); ucState.conns = d.connections.filter((c) => c.host); });
  await find("nightly");
  assert.ok(!(await rows()).some((r) => /nightly_sales/.test(r)));
  await close();
});
