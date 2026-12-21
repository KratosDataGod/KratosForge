// Saved and shared queries (sqlqueries.js), what the other tests leave unchecked: the Queries tab while
// the list is read, its filter kept across a redraw, the warehouse a query came from shown only when
// it is another one, its 14 pixel icons, a refused delete said as an error, Save writing back to the
// tab's file with its own title, description and warehouse, a failed save said as an error, the Save
// dialog's fields filled from the tab's file and their limits, the places read before it opens, and
// Save held while it saves. The saved-query calls are mocked; nothing runs.
// Mutation batch 788 (docs/quality/mutation/batch-788.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const WH = { kind: "warehouse", workspace_id: "ws1", workspace_name: "Sales Dev", item_id: "wh1", name: "WH_Gold" };
const PLACES = [{ id: "mine", label: "My queries" }, { id: "git:sales", label: "sales-sql" }];
const QUERIES = [
  { place: "git:sales", place_label: "sales-sql", name: "Top customers.sql", title: "Top customers", description: "For the weekly call", warehouse: "WH_Gold", sql: "SELECT 1" },
  { place: "git:sales", place_label: "sales-sql", name: "Prod check.sql", title: "Prod check", description: "", warehouse: "WH_Prod", sql: "SELECT 2" },
  { place: "mine", place_label: "My queries", name: "Loose.sql", title: "Loose", description: "", warehouse: "", sql: "SELECT 3" },
];
const FILE = { place: "git:sales", place_label: "sales-sql", name: "Top customers.sql", title: "Top customers", description: "For the weekly call", warehouse: "", version: "v1" };
// A test sets these: a promise that holds the list or a save back, and whether a save fails.
const db = { holdList: null, holdSave: null, saveFails: false };

let app;
const page = () => app.page;
const box = () => page().locator("#q-box");
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    sql_queries_list: async () => { if (db.holdList) await db.holdList; return { queries: QUERIES, places: PLACES, notes: [] }; },
    sql_query_delete: () => { throw new Error("The file is open in another program."); },
    sql_query_save: async ({ place, title }) => {
      if (db.holdSave) await db.holdSave;
      if (db.saveFails) throw new Error("The file changed since it was opened.");
      return { place, name: `${title}.sql`, version: "v2" };
    },
  } });
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  Object.assign(db, { holdList: null, holdSave: null, saveFails: false });
  await page().evaluate(() => {
    closeDialog(); closeDialog(); toastClose();
    document.getElementById("q-box")?.remove();
    sqlPage.whQueryFilter = "";
    sqlPage.whRedraw = null;
    Object.assign(sqlQueries, { state: "idle", queries: [], places: [{ id: "mine", label: "My queries" }], notes: [], error: "" });
  });
  app.calls.length = 0;
  app.errors.length = 0;
});

const showQueries = (filter = "") => page().evaluate(([wh, filter]) => {
  sqlPage.whQueryFilter = filter;
  const b = document.createElement("div"); b.id = "q-box"; document.body.prepend(b);
  const draw = () => b.replaceChildren(whQueries(wh, { open: () => {} }).el);
  sqlPage.whRedraw = draw;
  draw();
}, [WH, filter]);

test("while the list is read the tab says so, without its filter", { skip }, async () => {
  let release;
  db.holdList = new Promise((r) => { release = r; });
  await showQueries();
  await box().getByText("Reading saved queries...").waitFor();
  assert.ok(await box().getByLabel("Filter queries").isHidden());
  release();
  await box().locator(".wh-q-row", { hasText: "Top customers" }).waitFor();
  assert.ok(await box().getByLabel("Filter queries").isVisible());
});

test("the filter is kept across a redraw; only another warehouse is named; icons are 14 pixels", { skip }, async () => {
  await page().evaluate(() => sqlLoadQueries());
  await showQueries("o");
  assert.strictEqual(await box().getByLabel("Filter queries").inputValue(), "o");
  await box().locator(".wh-q-row", { hasText: "Loose" }).waitFor();
  assert.deepStrictEqual(await box().locator(".wh-q-from").allInnerTexts(), ["WH_Prod"]);
  const bb = await box().locator(".wh-q-row", { hasText: "Loose" }).locator("svg").boundingBox();
  assert.strictEqual(bb.width, 14);
});

test("a refused delete is said as an error", { skip }, async () => {
  await page().evaluate(() => sqlLoadQueries());
  await showQueries();
  await box().getByRole("button", { name: "Delete Loose" }).click();
  await page().getByRole("dialog", { name: "Delete saved query" }).getByRole("button", { name: "Delete" }).click();
  const t = page().locator("#toast");
  await t.getByText("Couldn't delete the query: The file is open in another program.").waitFor();
  assert.strictEqual(await t.getAttribute("role"), "alert");
});

test("Save writes back to the tab's file with its own title, description and warehouse", { skip }, async () => {
  const out = await page().evaluate(([wh, file]) => saveSqlQuery(wh, { name: "Query 3", sql: "SELECT 9", file }, false), [WH, FILE]);
  assert.deepStrictEqual(calls("sql_query_save"), [{ place: "git:sales", title: "Top customers", sql: "SELECT 9", warehouse: "",
    description: "For the weekly call", name: "Top customers.sql", expect: "v1" }]);
  assert.deepStrictEqual(out, { ...FILE, version: "v2" });
  assert.strictEqual(await page().locator("#toast").textContent(), "Saved Top customers to sales-sql.");
  const mine = await page().evaluate(([wh, file]) => saveSqlQuery(wh, { name: "Query 3", sql: "SELECT 9", file: { ...file, place: "mine" } }, false), [WH, FILE]);
  assert.strictEqual(mine.version, "v2");
  assert.strictEqual(await page().locator("#toast").textContent(), "Saved Top customers to My queries.");
});

test("a save that fails is said as an error", { skip }, async () => {
  db.saveFails = true;
  const out = await page().evaluate(([wh, file]) => saveSqlQuery(wh, { name: "Query 3", sql: "SELECT 9", file }, false), [WH, FILE]);
  assert.strictEqual(out, null);
  const t = page().locator("#toast");
  assert.strictEqual(await t.textContent(), "Couldn't save the query: The file changed since it was opened.");
  assert.strictEqual(await t.getAttribute("role"), "alert");
});

test("Save as new fills its fields from the tab's file, within their limits, with the places read first", { skip }, async () => {
  await page().evaluate(([wh, file]) => { window.__saved = saveSqlQuery(wh, { name: "Query 3", sql: "SELECT 9", file }, true); }, [WH, FILE]);
  const d = page().getByRole("dialog", { name: "Save query" });
  await d.waitFor();
  assert.strictEqual(await d.getByLabel("Name").inputValue(), "Top customers");
  assert.strictEqual(await d.getByLabel("Description").inputValue(), "For the weekly call");
  assert.strictEqual(await d.getByLabel("Name").getAttribute("maxlength"), "100");
  assert.strictEqual(await d.getByLabel("Description").getAttribute("maxlength"), "200");
  assert.deepStrictEqual(await d.getByLabel("Save to").locator("option").allInnerTexts(), ["My queries (this PC)", "sales-sql (Git: sql-queries folder)"]);
  await d.getByRole("button", { name: "Cancel" }).click();
  assert.strictEqual(await page().evaluate(() => window.__saved), null);
});

test("Save on a new tab names it after the tab, and is held while it saves", { skip }, async () => {
  let release;
  db.holdSave = new Promise((r) => { release = r; });
  await page().evaluate((wh) => { window.__saved = saveSqlQuery(wh, { name: "Query 3", sql: "SELECT 9" }, false); }, WH);
  const d = page().getByRole("dialog", { name: "Save query" });
  await d.waitFor();
  assert.strictEqual(await d.getByLabel("Name").inputValue(), "Query 3");
  assert.strictEqual(await d.getByLabel("Description").inputValue(), "");
  const save = d.getByRole("button", { name: "Save" });
  await save.click();
  assert.ok(await save.isDisabled(), "held while it saves");
  release();
  await d.waitFor({ state: "detached" });
  assert.strictEqual((await page().evaluate(() => window.__saved)).title, "Query 3");
});
