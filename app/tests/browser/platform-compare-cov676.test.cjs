// Optimize > Cost and savings: Compare platforms for one workload (platform-compare.js), the paths
// platform-compare.test leaves out: no workload run yet, a comparison that can't be read, changing the
// workload and the run window and Refresh, linking a Databricks job or a Snowflake tag when none is
// linked, two linked jobs each with its own Unlink, and reading billing or query history when the
// warehouse check refuses, fails or the confirmed read fails. The engine's answers start from
// platform-compare-fixtures.json (made by savings/compare.py) and are changed only where a test says.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");
const FIXTURES = require("./platform-compare-fixtures.json");

const skip = !playwright && "Playwright is not installed";
let app;
let answer = () => structuredClone(FIXTURES.three);
let billing = () => ({ ok: true, runs: [] });
let history = () => ({ ok: true, queries: [] });
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);
const section = () => page().locator("#view .xcmp");
const card = (p) => section().locator(`.plat[data-platform="${p}"]`);
const toast = () => page().locator("#toast");

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1480, height: 1200 },
    engine: ["app_settings", "cost_report", "optimize_status"],
    mocks: {
      readiness_check: () => [],
      engine_profiles: () => ({ profiles: [], active: "" }),
      engine_connections: () => ({ connections: [] }),
      databricks_billing_last: () => ({}),
      compare_platforms: (p) => answer(p),
      compare_link: () => ({ links: { databricks: [], snowflake: [] } }),
      compare_unlink: () => ({ links: { databricks: [], snowflake: [] } }),
      databricks_billing: (p) => billing(p),
      snowflake_query_credits: (p) => history(p),
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof platformCompareSection === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  answer = () => structuredClone(FIXTURES.three);
  billing = () => ({ ok: true, runs: [] });
  history = () => ({ ok: true, queries: [] });
  app.errors.length = 0;
});

async function until(check, what) {
  for (const end = Date.now() + 5000; !(await check());) {
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await new Promise((r) => setTimeout(r, 25));
  }
}

async function show(ready = ".xcmp-grid") {
  await page().evaluate(() => {
    const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
    Object.assign(platformCompare, { workload: "", days: 30, pricing: "", reading: "" });
    optimizePage.tab = "cost"; go("home"); go("optimize");
  });
  await section().locator(ready).first().waitFor({ timeout: 10000 });
}

test("with no workload run yet it says how to get one; a comparison that can't be read says why", { skip }, async () => {
  answer = () => ({ ...structuredClone(FIXTURES.three), workload: "" });
  await show("text=No workload has run yet.");
  assert.strictEqual(await section().locator("p.muted-text:not(.xcmp-sub)").innerText(),
    "No workload has run yet. Run a table of your metadata project on this PC or in Fabric, and it shows here.");
  assert.strictEqual(await section().getByLabel("Workload").count(), 0);
  answer = () => { throw new Error("The run history couldn't be read: the store is locked."); };
  await section().getByRole("button", { name: "Refresh" }).click();
  await section().getByText(/the store is locked/).waitFor();
  assert.strictEqual(await section().locator(".xcmp-grid").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("changing the workload or the runs reads the comparison again with them", { skip }, async () => {
  await show();
  const n = calls("compare_platforms").length;
  await section().getByLabel("Workload").selectOption("meta:customer_dedupe");
  await until(() => calls("compare_platforms").length > n, "the read for the new workload");
  assert.strictEqual(calls("compare_platforms").at(-1).workload, "meta:customer_dedupe");
  await section().locator(".xcmp-grid").waitFor();
  await section().getByLabel("Runs").selectOption("7");
  await until(() => calls("compare_platforms").at(-1).days === 7, "the read for 7 days");
  assert.deepStrictEqual(app.errors, []);
});

test("with nothing linked, a Databricks job and a Snowflake tag can be linked from their cards", { skip }, async () => {
  answer = () => {
    const r = structuredClone(FIXTURES.three);
    r.links = { databricks: [], snowflake: [] };
    for (const c of r.comparison.cards) if (c.platform === "databricks" || c.platform === "snowflake") c.status = "not_linked";
    return r;
  };
  await show();
  const dbx = card("databricks");
  assert.strictEqual(await dbx.locator(".xcmp-read").count(), 0, "nothing to read until a job is linked");
  assert.strictEqual(await dbx.getByRole("button", { name: /^Unlink/ }).count(), 0);
  await dbx.getByLabel("Databricks job id").fill(" 9001 ");
  await dbx.getByLabel("Job name").fill(" nightly ");
  await dbx.getByRole("button", { name: "Link job" }).click();
  await until(() => calls("compare_link").length === 1, "the job link");
  assert.deepStrictEqual(calls("compare_link")[0], { workload: "meta:daily_sales", platform: "databricks", ref: "9001", name: "nightly" });
  await section().locator(".xcmp-grid").waitFor();
  const sf = card("snowflake");
  assert.strictEqual(await sf.getByLabel("Job name").count(), 0, "a tag has no name");
  assert.strictEqual(await sf.getByLabel("Snowflake query tag").getAttribute("placeholder"), "Query tag, such as kf:daily-sales");
  await sf.getByLabel("Snowflake query tag").fill("kf:nightly");
  await sf.getByRole("button", { name: "Link tag" }).click();
  await until(() => calls("compare_link").length === 2, "the tag link");
  assert.deepStrictEqual(calls("compare_link")[1], { workload: "meta:daily_sales", platform: "snowflake", ref: "kf:nightly", name: "" });
  assert.deepStrictEqual(app.errors, []);
});

test("with two linked jobs, each has its own Unlink, named for the job", { skip }, async () => {
  answer = () => {
    const r = structuredClone(FIXTURES.three);
    r.links.databricks.push({ job_id: "9002" });
    r.links.snowflake.push("kf:second");
    return r;
  };
  await show();
  assert.deepStrictEqual(await card("databricks").locator(".xcmp-unlink").allInnerTexts(), ["Unlink job 8841", "Unlink job 9002"]);
  assert.deepStrictEqual(await card("snowflake").locator(".xcmp-unlink").allInnerTexts(), ["Unlink tag kf:daily-sales", "Unlink tag kf:second"]);
  await card("snowflake").getByRole("button", { name: "Unlink tag kf:second" }).click();
  await until(() => calls("compare_unlink").length === 1, "the unlink");
  assert.deepStrictEqual(calls("compare_unlink")[0], { workload: "meta:daily_sales", platform: "snowflake", ref: "kf:second" });
  await toast().getByText("Unlinked tag kf:second from this workload.").waitFor();
  assert.deepStrictEqual(app.errors, []);
});

test("a read the warehouse check refuses, or can't make, says why and runs nothing", { skip }, async () => {
  await show();
  billing = () => ({ refused: true, error: "Remote compute is off for this connection." });
  await card("databricks").getByRole("button", { name: "Read again…" }).click();
  await toast().getByText("Billing wasn't read: Remote compute is off for this connection.").waitFor();
  history = () => ({ ok: false, error: "The warehouse REPORTING_XS doesn't exist." });
  await card("snowflake").getByRole("button", { name: "Read again…" }).click();
  await toast().getByText("Query history wasn't read: The warehouse REPORTING_XS doesn't exist.").waitFor();
  assert.ok([...calls("databricks_billing"), ...calls("snowflake_query_credits")].every((p) => !p.confirmed), "nothing confirmed, nothing run");
  assert.strictEqual(await page().locator("#dialog-root .dialog").count(), 0, "no confirm");
  assert.deepStrictEqual(app.errors, []);
});

test("a confirmed read that fails says why, and a warehouse with no name is named by its id", { skip }, async () => {
  await show();
  history = (p) => (p.confirmed ? { ok: false, error: "Statement reached its timeout of 60 seconds." }
    : { needs_confirm: true, warehouse: { id: "REPORTING_XS" } });
  await card("snowflake").getByRole("button", { name: "Read again…" }).click();
  const dialog = page().locator("#dialog-root .dialog");
  assert.match(await dialog.innerText(), /Read query history on REPORTING_XS\?/);
  await dialog.getByRole("button", { name: "Run the query" }).click();
  await toast().getByText("Query history wasn't read: Statement reached its timeout of 60 seconds.").waitFor();
  assert.strictEqual(await page().evaluate(() => platformCompare.reading), "");
  await section().locator(".xcmp-grid").waitFor();
  assert.strictEqual(await card("snowflake").locator(".xcmp-read button").innerText(), "Read again…", "the button is back");
  assert.deepStrictEqual(app.errors, []);
});
