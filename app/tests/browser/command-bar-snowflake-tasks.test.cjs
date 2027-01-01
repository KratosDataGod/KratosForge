// PB-149 follow-up (find-lists.js): Find (Ctrl+K) also finds the Snowflake tasks listed in Monitor > Snowflake >
// Tasks, by name, labelled Snowflake. Typing sends nothing; Enter opens the task's row there; Read lists again
// sends the same SHOW TASKS; a connection that now signs in as another role drops the list. The engine calls are
// fakes here: nothing reaches Snowflake.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SF = { id: "analytics", platform: "snowflake", account: "contoso-xy12345", method: "keypair", role: "ANALYST", warehouse_id: "ANALYST_WH",
  catalog: "ANALYTICS", label: "", key: "", host: "", cli: "", cluster_id: "", schema: "" };
const CONN = "profile:team:analytics";
let world = {};
const PROFILES = () => ({ active: "team", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [],
  connections: [{ ...SF, role: world.role || "ANALYST" }] }],
databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });
const task = (schema, name) => ({ database: "ANALYTICS", schema, name, schedule: "60 MINUTE", state: "started", warehouse: "TRANSFORM_WH", after: [], owner: "SYSADMIN" });
const TASKS = () => (world.tasksFail ? { ok: false, items: [], error: "Snowflake didn't answer." }
  : { ok: true, role: "ANALYST", more: false, items: [task("FINANCE", "CLOSE_DAY"), task("SALES", world.renamed ? "LOAD_ORDERS_V2" : "LOAD_ORDERS"),
    task("SALES", "MERGE_CUSTOMERS")] });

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
      engine_profiles: PROFILES,
      engine_connections: () => ({ connections: [] }),
      snowflake_tasks: TASKS,
      snowflake_history: () => ({ needs_confirm: true, warehouse: { name: "ANALYST_WH", state: "started", size: "X-Small", auto_suspend: 300 } }),
    },
  });
  await page().waitForFunction(() => typeof findHits === "function" && typeof sfMonDraw === "function" && !!document.querySelector(".rail-item")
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
// Open Monitor > Snowflake > Tasks, as a person would, so its list is read.
async function readTasks() {
  await page().evaluate(() => { findLists.lists.clear(); sfMonForget(); Object.assign(sfState.monitor, { view: "queries" }); monitorPage.panel = "snowflake"; go("monitor"); });
  await page().locator(".sf-mon-tabs").waitFor({ timeout: 10000 });
  await page().locator(".sf-mon-tabs").getByRole("tab", { name: "Tasks" }).click();
  await page().locator(".sf-tasks tbody tr").first().waitFor();
}

test("tasks listed in Monitor > Snowflake > Tasks are found by name, labelled Snowflake, and typing sends nothing", { skip }, async () => {
  await readTasks();
  await page().evaluate(() => go("home"));
  app.calls.length = 0;
  await find("load_ord");
  const all = await rows();
  assert.ok(all.includes("ANALYTICS.SALES.LOAD_ORDERSTask · ANALYST roleSnowflake"), all.join(" | "));
  assert.ok(!all.some((r) => /CLOSE_DAY|MERGE_CUSTOMERS/.test(r)), "only names that match");
  assert.ok((await page().locator("#palette .palette-group").allTextContents()).includes("Snowflake"));
  assert.strictEqual(await page().locator("#palette .palette-row", { hasText: "LOAD_ORDERS" }).count(), 0, "a task has no second action");
  assert.deepStrictEqual(app.calls.filter((c) => /^snowflake_/.test(c.method)), [], "typing sends nothing to Snowflake");
  // The task's schema finds it too, below a name match.
  await page().locator("#palette input").fill("finance");
  assert.ok((await rows()).includes("ANALYTICS.FINANCE.CLOSE_DAYTask · ANALYST roleSnowflake"));
  await close();
});

test("the Snowflake chip keeps the tasks", { skip }, async () => {
  await readTasks();
  await page().evaluate(() => go("home"));
  await find("merge");
  await page().locator("#palette .palette-scopes .chip", { hasText: "Snowflake" }).click();
  assert.deepStrictEqual(await rows(), ["ANALYTICS.SALES.MERGE_CUSTOMERSTask · ANALYST roleSnowflake"]);
  await close();
});

test("Enter opens Monitor > Snowflake > Tasks with the task's row marked and focused", { skip }, async () => {
  await readTasks();
  await page().evaluate(() => go("home"));
  await find("MERGE_CUSTOMERS");
  const at = await page().evaluate(() => paletteItems(document.querySelector("#palette input").value).findIndex((i) => i.label === "ANALYTICS.SALES.MERGE_CUSTOMERS"));
  assert.ok(at >= 0);
  for (let i = 0; i < at; i++) await page().keyboard.press("ArrowDown");
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => state.view === "monitor" && document.activeElement?.dataset?.task === "ANALYTICS.SALES.MERGE_CUSTOMERS");
  assert.strictEqual(await page().evaluate(() => monitorPage.panel), "snowflake");
  assert.strictEqual(await page().locator(".sf-mon-tabs [aria-selected=true]").textContent(), "Tasks");
  assert.deepStrictEqual(await page().locator(".sf-tasks tr.picked").evaluateAll((trs) => trs.map((tr) => tr.dataset.task)), ["ANALYTICS.SALES.MERGE_CUSTOMERS"]);
});

test("a task opened from another page reads the list first when it isn't read yet, and one no longer listed is said so", { skip }, async () => {
  await readTasks();
  await page().evaluate(() => { sfMonForget(); go("home"); });
  world.renamed = true;
  app.calls.length = 0;
  await find("LOAD_ORDERS");
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => state.view === "monitor" && document.querySelector(".sf-tasks tbody tr"));
  assert.deepStrictEqual(calls("snowflake_tasks"), [{ connection: CONN }]);
  await page().waitForFunction(() => /isn't in the tasks list any more/.test(document.getElementById("announce")?.textContent || ""));
  assert.strictEqual(await page().locator(".sf-tasks tr.picked").count(), 0);
});

test("Read lists again sends the same SHOW TASKS, keeps the list when it fails, and finds a renamed task", { skip }, async () => {
  await readTasks();
  await page().evaluate(() => go("home"));
  world.tasksFail = true;
  app.calls.length = 0;
  await find("load");
  await page().locator("#palette .palette-foot button", { hasText: "Read lists again" }).click();
  await page().waitForFunction(() => !findLists.reading);
  assert.deepStrictEqual(calls("snowflake_tasks"), [{ connection: CONN }], "the same read, with no other parameters");
  assert.ok((await rows()).includes("ANALYTICS.SALES.LOAD_ORDERSTask · ANALYST roleSnowflake"), "a list that fails keeps what was read");
  world.tasksFail = false;
  world.renamed = true;
  await page().locator("#palette .palette-foot button", { hasText: "Read lists again" }).click();
  await page().waitForFunction(() => !findLists.reading);
  await page().locator("#palette input").fill("load_orders_v2");
  assert.ok((await rows()).includes("ANALYTICS.SALES.LOAD_ORDERS_V2Task · ANALYST roleSnowflake"));
  await close();
});

test("a connection that now signs in as another role drops the tasks it read", { skip }, async () => {
  await readTasks();
  world.role = "SYSADMIN";
  await page().evaluate(async () => { await sfConnections(true); go("home"); });
  await find("load_orders");
  assert.ok(!(await rows()).some((r) => /LOAD_ORDERS/.test(r)));
  await close();
});
