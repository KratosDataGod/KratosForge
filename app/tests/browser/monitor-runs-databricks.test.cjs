// Monitor > Runs lists Databricks job runs and Lakeflow pipeline updates (PB-144, WR-1101; Preview)
// beside this PC's and Fabric's runs, read only: on open and on Refresh, one connection at a time, so
// a connection whose sign-in has expired says so while the others' runs stay listed. A job run opens
// its tasks; repair and rerun are Databricks' own, reached with Open in Databricks.
// axe covers dialogs: dbx-monitor.js:dbxRunDialog
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const SHOTS = process.env.SCREENSHOT_DIR;
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const NOW = Date.now();
const ROWS = [
  { kind: "job", id: "11", job_id: "1", name: "nightly_sales", started: NOW - 3_600_000, took_s: 840, outcome: "failed",
    result: "Failed at task gold_kpis", trigger: "Periodic", compute: "Job cluster", url: `${HOST}/#job/1/run/11` },
  { kind: "pipeline", id: "u2", pipeline_id: "pl-1", name: "orders_cdc", started: NOW - 7_200_000, took_s: 0, outcome: "ok",
    result: "Succeeded", trigger: "User_Action", compute: "Serverless", url: "" },
  { kind: "job", id: "12", job_id: "2", name: "child_load", started: NOW - 1_800_000, took_s: 60, outcome: "ok",
    result: "Succeeded", trigger: "Run_Job_Task", compute: "Serverless", url: `${HOST}/#job/2/run/12` },
];
const DETAIL = { ...ROWS[0], parameters: { run_date: "2026-11-02" }, tasks: [
  { key: "bronze", run_id: "101", outcome: "ok", result: "Succeeded", took_s: 180, compute: "Job cluster", notebook: "/Repos/sales/bronze", error: "" },
  { key: "gold_kpis", run_id: "102", outcome: "failed", result: "Failed", took_s: 0, compute: "Job cluster", notebook: "/Repos/sales/gold_kpis",
    error: "AnalysisException: column revenue_usd cannot be resolved." }] };

let app;
const page = () => app.page;
const runRows = () => page().locator(".page.monitor table.list tbody tr");

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: ["app_settings"],
    mocks: {
      history: () => [], meta_runs_all: () => ({ runs: [] }), pc_schedule_runs: () => [], pipeline_runs: () => ({ runs: [] }),
      fabric_runs: () => [], fabric_pipeline_runs: () => ({ pending: false, runs: [] }),
      engine_connections: () => ({ cli_config: "x", connections: [
        { key: "cli:dev", label: "dev (Databricks CLI)", source: "cli", host: HOST },
        { key: "cli:prod", label: "prod (Databricks CLI)", source: "cli", host: HOST }] }),
      databricks_runs: (p) => p.connection === "cli:prod"
        ? { schema: "databricks-runs@1", host: HOST, signed_in: false, error: "Not signed in", jobs: { ok: false }, pipelines: { ok: false }, rows: [] }
        : { schema: "databricks-runs@1", host: HOST, signed_in: true, user: "dev@contoso.com", jobs: { ok: true }, pipelines: { ok: true }, rows: ROWS },
      databricks_run: () => DETAIL,
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof dbxMonitorRead === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
  await page().evaluate(() => { monitorPage.panel = "runs"; go("monitor"); });
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).waitFor({ timeout: 10000 });
});
after(async () => { if (app) await app.close(); });

test("Runs lists Databricks runs from every connection, mine for the last 24 hours", { skip }, async () => {
  const calls = app.calls.filter((c) => c.method === "databricks_runs").map((c) => c.params);
  assert.deepStrictEqual(calls.slice(0, 2).sort((a, b) => a.connection.localeCompare(b.connection)),
    [{ connection: "cli:dev", days: 1, mine: true }, { connection: "cli:prod", days: 1, mine: true }]);
  const texts = await runRows().allTextContents();
  assert.strictEqual(texts.length, 3, texts.join("\n"));
  const row = (name) => texts.find((t) => t.includes(name));
  assert.match(row("nightly_sales"), /^Failed.*Job run in Databricks · scheduled.*Failed at task gold_kpis.*No environment.*Databricks · dev \(Databricks CLI\).*14m 0s.*Details/);
  assert.match(row("orders_cdc"), /Lakeflow pipeline update in Databricks · started by hand.*Databricks · dev \(Databricks CLI\)/);
  assert.doesNotMatch(row("orders_cdc"), /Details/);
  assert.match(row("child_load"), /Job run in Databricks · started by a job/);
  // Reading never offers to change anything in Databricks.
  assert.strictEqual(await page().locator(".page.monitor button", { hasText: /^(Repair|Rerun|Cancel)/ }).count(), 0);
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "monitor-runs-databricks.png") });
});

test("an expired sign-in says so for its connection, and the others' runs stay listed", { skip }, async () => {
  const note = page().locator(".dbx-run-note", { hasText: "Databricks · prod (Databricks CLI): your sign-in has expired." });
  await note.waitFor();
  assert.match(await note.textContent(), /Sign in again with the Databricks CLI \(databricks auth login --profile prod\), then select Refresh\. Runs from your other connections are still listed\./);
  assert.match(await page().locator(".dbx-run-notes").textContent(), /Databricks runs are the ones you started in the last 24 hours\. Change what's shown/);
});

test("Where it ran and Connection narrow the list to one Databricks connection", { skip }, async () => {
  await page().locator(".seg button", { hasText: /^Databricks$/ }).click();
  await page().locator(".dbx-conn-slot select").waitFor();
  assert.deepStrictEqual(await page().locator(".dbx-conn-slot select option").allTextContents(),
    ["All connections", "Databricks · dev (Databricks CLI)", "Databricks · prod (Databricks CLI)"]);
  for (let i = 0; i < 40 && (await runRows().count()) !== 3; i++) await page().waitForTimeout(50);
  assert.strictEqual(await runRows().count(), 3);
  await page().locator(".dbx-conn-slot select").selectOption("cli:prod");
  await page().locator(".monitor-empty", { hasText: "Nothing matches these filters." }).waitFor();
  assert.strictEqual(await page().locator(".dbx-run-note").count(), 1);
  await page().locator(".dbx-conn-slot select").selectOption("cli:dev");
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).waitFor();
  assert.strictEqual(await page().locator(".dbx-run-note", { hasText: "prod" }).count(), 0);
});

test("arrow keys move through connections without losing focus, and each one filters the list", { skip }, async () => {
  const select = page().locator(".dbx-conn-slot select");
  const focused = () => page().evaluate(() => document.activeElement?.matches('.page.monitor .dbx-conn-slot select[aria-label="Connection"]') || false);
  await select.focus();
  assert.strictEqual(await select.inputValue(), "cli:dev");
  await page().keyboard.press("ArrowDown");
  await page().locator(".monitor-empty", { hasText: "Nothing matches these filters." }).waitFor();
  await page().locator(".dbx-run-note", { hasText: "prod" }).waitFor();
  await page().waitForFunction(() => document.activeElement?.matches(".page.monitor .dbx-conn-slot select"));
  assert.ok(await focused(), "focus stays on the Connection menu after the redraw");
  assert.strictEqual(await select.inputValue(), "cli:prod");
  await page().keyboard.press("ArrowUp");
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).waitFor();
  await page().waitForFunction(() => document.activeElement?.matches(".page.monitor .dbx-conn-slot select"));
  assert.ok(await focused());
  assert.strictEqual(await select.inputValue(), "cli:dev");
  assert.strictEqual(await page().locator(".dbx-run-note", { hasText: "prod" }).count(), 0);
});

test("filters redraw from the last read; only Refresh and opening Monitor again read Databricks", { skip }, async () => {
  const reads = () => ({ conns: app.calls.filter((c) => c.method === "engine_connections").length,
    runs: app.calls.filter((c) => c.method === "databricks_runs").length });
  const before = reads();
  for (const label of ["Fabric", "Anywhere", "Databricks", "This PC", "Anywhere"]) {
    await page().locator('.seg[aria-label="Where it ran"] button', { hasText: new RegExp(`^${label}$`) }).click();
    await page().locator('.seg[aria-label="Where it ran"] button[aria-pressed="true"]', { hasText: new RegExp(`^${label}$`) }).waitFor();
  }
  await page().locator(".dbx-conn-slot select").selectOption("all");
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).waitFor();
  await page().locator("label.check", { hasText: "Problems first" }).click();
  await page().locator("label.check", { hasText: "Problems first" }).click();
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).waitFor();
  await page().waitForTimeout(300);
  assert.deepStrictEqual(reads(), before, "no Databricks read on a filter change");
  await page().locator(".page.monitor button", { hasText: "Refresh" }).click();
  for (let i = 0; i < 60 && reads().runs < before.runs + 2; i++) await page().waitForTimeout(50);
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).waitFor();
  await page().waitForTimeout(300);
  assert.deepStrictEqual(reads(), { conns: before.conns + 1, runs: before.runs + 2 }, "Refresh reads each connection once");
  await page().evaluate(() => go("home"));
  await page().evaluate(() => go("monitor"));
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).waitFor();
  await page().waitForTimeout(300);
  assert.deepStrictEqual(reads(), { conns: before.conns + 2, runs: before.runs + 4 }, "opening Monitor again reads once more");
});

test("Monitor > Runs with Databricks rows has no serious axe findings", { skip: noAxe }, async () => {
  assert.deepStrictEqual(await axeFindings(page(), "#view .page.monitor"), []);
});

test("a job run's Details lists its tasks, and Open in Databricks opens its page", { skip }, async () => {
  await page().locator(".page.monitor tr", { hasText: "nightly_sales" }).click();
  await page().locator("#dialog-root .dbx-tasks li >> nth=1").waitFor();
  assert.deepStrictEqual(app.calls.find((c) => c.method === "databricks_run").params, { connection: "cli:dev", run_id: "11" });
  const dialog = await page().locator("#dialog-root").textContent();
  assert.match(dialog, /nightly_sales · Databricks · dev \(Databricks CLI\)/);
  assert.match(dialog, /gold_kpis.*AnalysisException: column revenue_usd cannot be resolved\./);
  assert.match(dialog, /To repair or rerun this job, open it in Databricks\. KratosForge only reads it here\./);
  assert.strictEqual(await page().locator("#dialog-root button", { hasText: /^(Repair|Rerun|Cancel)/ }).count(), 0);
  if (!noAxe) assert.deepStrictEqual(await axeFindings(page(), "#dialog-root"), []);
  await page().locator("#dialog-root button", { hasText: "Open in Databricks" }).click();
  await page().waitForFunction(() => window.__fdShellCalls.some((c) => c.cmd === "open_link"));
  assert.strictEqual(await page().evaluate(() => window.__fdShellCalls.find((c) => c.cmd === "open_link").args.url), `${HOST}/#job/1/run/11`);
  await page().locator("#dialog-root button", { hasText: "Close" }).click();
});

test("no page errors", { skip }, () => assert.deepStrictEqual(app.errors, []));
