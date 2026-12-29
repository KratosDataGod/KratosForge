// SQL with no sign-in (WR-1094, sqllocal.js), from the approved mockup ux/platform-parity-next screen 8: Create >
// SQL query offers "On this PC · no sign-in" (files in a folder, or an empty scratch database), and the SQL page
// runs on that local data project with the real engine (local_* calls, sql_start target "local").
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { playwright, openApp, animationsDone } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const DATA = fs.mkdtempSync(path.join(os.tmpdir(), "kf-sales-"));
fs.writeFileSync(path.join(DATA, "orders.csv"), "id,customer_id,amount\n1,10,5.5\n2,11,7\n3,10,1.5\n");
fs.mkdirSync(path.join(DATA, "Sales"));
fs.writeFileSync(path.join(DATA, "Sales", "Customer.csv"), "id,region\n10,North\n11,South\n");
fs.writeFileSync(path.join(DATA, "notes.csv"), "Sales export, December\nPrepared by finance\na,b,c\n1,2,3\n4,5,6\n");
const BEFORE = fs.readdirSync(DATA, { recursive: true }).sort();

let app;
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method);
const dialog = () => page().getByRole("dialog");

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: { length: 1, includes: (m) => m !== "sign_in" && m !== "engine_profiles" },
    mocks: { engine_profiles: () => ({ active: "", profiles: [], databricks_cli: { found: false, profiles: [] }, snowflake_cli: { found: false, connections: [] } }) },
  });
  await page().waitForFunction(() => typeof newSqlQueryDialog === "function" && typeof sqlLocalGroup === "function" && !!document.querySelector(".rail-item"));
  await page().evaluate((dir) => {
    localStorage.removeItem("kf.sql.recent");
    localStorage.removeItem("kf.sql.local.folder");
    const real = window.__TAURI__.core.invoke;
    window.__TAURI__.core.invoke = async (cmd, args) => (cmd === "pick_folder" ? (window.__fdPicked = (window.__fdPicked || 0) + 1, dir) : real(cmd, args));
    state.user = null;
  }, DATA);
  app.errors.length = 0;
});
after(async () => { await app?.close(); fs.rmSync(DATA, { recursive: true, force: true }); });

async function shot(name) {
  if (!SHOTS) return;
  await animationsDone(page());
  await page().screenshot({ path: path.join(SHOTS, name) });
}
async function openTile() {
  await page().evaluate(() => go("create"));
  await page().locator(".tile", { hasText: "SQL query" }).click();
  await dialog().waitFor();
}
async function settled() {
  await page().waitForFunction(() => { const t = sqlPage.tabs[sqlPage.active]; return t && !t.running && (t.exec?.state === "completed" || t.error); }, null, { timeout: 60000 });
}
async function runSql(sql) {
  await page().evaluate((text) => {
    sqlPage.tabs[sqlPage.active].exec = null;
    const v = sqlPage.editor.view;
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: text }, selection: { anchor: text.length } });
  }, sql);
  await page().getByRole("button", { name: "Run", exact: true }).click();
}

test("signed out, the dialog offers files on this PC first, with no sign-in", { skip }, async () => {
  await openTile();
  const groups = await dialog().locator(".new-sql-group-head").allTextContents();
  assert.deepStrictEqual(groups.map((g) => g.trim()), ["On this PC · no sign-in", "Lakehouses · runs on this PC"]);
  const rows = await dialog().locator(".new-sql-choice").allTextContents();
  assert.deepStrictEqual(rows, ["Files in a folder Each CSV, Parquet, JSON or Delta file is a table", "Empty scratch database Try SQL with no tables yet"]);
  assert.ok(await dialog().locator(".new-sql-choice input").first().isChecked(), "files in a folder is picked");
  assert.match(await dialog().textContent(), /Sign in to query a Fabric lakehouse's tables\. Sign in/);
  assert.match(await dialog().textContent(), /Working with Databricks or Snowflake\? Add a connection in Settings > Connections/);
  assert.strictEqual(calls("local_create_project").length, 0, "nothing is made before Open");
  await dialog().getByRole("button", { name: "Choose folder…" }).click();
  await page().waitForFunction((dir) => document.querySelector(".new-sql-path")?.textContent === dir, DATA);
  for (const el of [dialog().locator(".new-sql-choice input").first(), dialog().getByRole("button", { name: "Choose folder…" })]) {
    assert.strictEqual(await el.getAttribute("aria-describedby"), "new-sql-path", "the chosen folder is read with it");
  }
  await page().waitForFunction((dir) => document.getElementById("announce")?.textContent === `Folder: ${dir}`, DATA);
  await shot("8a-built-signed-out.png");
});

test("Open SQL editor makes the folder's project and lists each file as a table, and what it couldn't read", { skip }, async () => {
  await dialog().getByRole("button", { name: "Open SQL editor" }).click();
  await page().waitForFunction(() => state.view === "query" && sqlPage.ref?.kind === "local");
  await page().waitForFunction(() => document.querySelectorAll(".sql-explorer .sql-table-row").length >= 2, null, { timeout: 60000 });
  assert.strictEqual(calls("local_create_project").length, 1);
  assert.strictEqual(calls("local_add_source")[0].params.path, DATA);
  assert.match(await page().locator(".sql-runs-on").textContent(), new RegExp(`Runs on: Files in ${DATA.replace(/[\\.]/g, "\\$&")} · this PC`));
  assert.strictEqual(await page().locator(".sql-local-pill").textContent(), "No sign-in · starts nothing in Fabric");
  const explorer = await page().locator(".sql-explorer").textContent();
  assert.match(explorer, /Tables from the folder/);
  assert.match(explorer, /orders/);
  assert.match(explorer, /Customer/);
  assert.match(explorer, /!notes\.csv/);
  assert.ok(await page().locator(".sql-explorer").getByRole("button", { name: "Change folder" }).isVisible());
  const warn = await page().locator(".sql-local-warn").first().textContent();
  assert.match(warn, /^notes\.csv .*After you change the file, choose Refresh\. The other files are tables as usual\.$/);
  assert.match(await page().locator(".sql-local-foot").textContent(),
    /^Reads the files where they are and never changes them\. Tables you create are kept in KratosForge's own folder on this PC, so they're there next time\. Carry it to a lakehouse later by switching Runs on\.$/);
  assert.deepStrictEqual(await page().locator(".sql-dialect option").allTextContents(), ["Spark SQL (Lakehouse)", "DuckDB (this PC)"],
    "only the dialects that run here");
  for (const gone of ["Save as table", "Open in notebook", "New notebook"]) {
    assert.strictEqual(await page().getByRole("button", { name: gone, exact: true }).count(), 0, gone);
  }
});

test("a query runs on this PC in the project, and the result shows", { skip }, async () => {
  await runSql("SELECT c.region, SUM(o.amount) AS revenue FROM orders o JOIN Sales.Customer c ON c.id = o.customer_id GROUP BY c.region ORDER BY revenue DESC");
  await settled();
  const start = calls("sql_start").at(-1).params;
  assert.strictEqual(start.target, "local");
  assert.strictEqual(start.project, await page().evaluate(() => sqlPage.ref.project));
  assert.strictEqual(start.dialect, "duckdb");
  assert.ok(!("lakehouse_ref" in start), "no lakehouse is involved");
  await page().locator(".sql-grid tbody tr").first().waitFor();
  const cells = await page().locator(".sql-grid tbody tr").allTextContents();
  assert.deepStrictEqual(cells.map((c) => c.replace(/^\d+/, "")).sort(), ["North7", "South7"]);
  await shot("8c-built-files.png");
});

test("a table made in SQL shows in the Explorer, and dropping it asks first", { skip }, async () => {
  await runSql("CREATE TABLE big_orders AS SELECT * FROM orders WHERE amount > 2");
  await settled();
  await page().waitForFunction(() => [...document.querySelectorAll(".sql-explorer .sql-table-row")].some((r) => r.textContent.includes("big_orders")), null, { timeout: 30000 });
  await runSql("DROP TABLE big_orders");
  const ask = dialog();
  await ask.waitFor();
  assert.match(await ask.textContent(), /Run statement 1\?.*never the files in the folder\. Nothing has run yet\./s);
  await ask.getByRole("button", { name: "Run it" }).click();
  await settled();
  assert.strictEqual(calls("sql_start").at(-1).params.confirm, true);
  await page().waitForFunction(() => ![...document.querySelectorAll(".sql-explorer .sql-table-row")].some((r) => r.textContent.includes("big_orders")), null, { timeout: 30000 });
  assert.deepStrictEqual(fs.readdirSync(DATA, { recursive: true }).sort(), BEFORE, "the folder's files are never changed");
});

test("the same folder opens the same project again", { skip }, async () => {
  const project = await page().evaluate(() => sqlPage.ref.project);
  await openTile();
  await dialog().getByRole("button", { name: "Open SQL editor" }).click();
  await page().waitForFunction((p) => state.view === "query" && sqlPage.ref?.project === p, project);
  assert.strictEqual(calls("local_create_project").length, 1, "no second project for the folder");
});

test("Runs on offers an empty scratch database, which lists only the tables made there", { skip }, async () => {
  await page().locator(".sql-runs-on").click();
  await page().getByRole("menuitem", { name: "Empty scratch database" }).click();
  await page().waitForFunction(() => sqlPage.ref?.kind === "local" && !sqlPage.ref.folder);
  assert.match(await page().locator(".sql-runs-on").textContent(), /Runs on: Scratch database · this PC/);
  await page().waitForFunction(() => /Tables you make here/.test(document.querySelector(".sql-explorer")?.textContent || ""));
  assert.strictEqual(await page().locator(".sql-explorer").getByRole("button", { name: "Change folder" }).count(), 0);
  assert.match(await page().locator(".sql-local-foot").textContent(), /^Tables you create are kept/);
  await runSql("SELECT 41 + 1 AS answer");
  await settled();
  await page().locator(".sql-grid tbody tr").first().waitFor();
  assert.match(await page().locator(".sql-grid tbody tr").first().textContent(), /42/);
  await shot("8e-built-scratch.png");
});

test("signed in, the group sits below lakehouses; with preview features turned off by policy it isn't offered", { skip }, async () => {
  await page().evaluate(() => { state.user = "dana@contoso.com"; });
  await openTile();
  const groups = await dialog().locator(".new-sql-group-head").allTextContents();
  assert.deepStrictEqual(groups.map((g) => g.trim()), ["Lakehouses · runs on this PC", "On this PC · no sign-in"]);
  assert.match(await dialog().locator(".new-sql-path").textContent(), new RegExp(DATA.replace(/[\\.]/g, "\\$&")), "the last folder is offered");
  await shot("8b-built-signed-in.png");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: false, source: "policy" } }; });
  await openTile();
  assert.strictEqual(await dialog().locator(".new-sql-group-head", { hasText: "On this PC" }).count(), 0);
  await dialog().getByRole("button", { name: /Close|Cancel/ }).first().click();
  await page().evaluate(() => { state.settings = { ...state.settings, show_preview: { value: true } }; });
});

test("no page errors", { skip }, async () => {
  assert.deepStrictEqual(app.errors, []);
});
