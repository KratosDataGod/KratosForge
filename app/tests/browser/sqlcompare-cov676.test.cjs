// Compare data (sqlcompare.js), the paths sql-compare.test leaves out: the pure helpers' edge cases, the
// notes on columns only one side has or that changed type, a row repeated in a whole-row compare, paging
// back, a tolerance that isn't a number and removing one, a keyed row only A has, a side that changes
// something or ends without an error, a compare that fails, and Export when its result was cleaned up or
// it has notes. The runs and compares are mocked, so each answer is exactly what the engine could send.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, sqlRunMocks } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const LH = { workspace_id: "ws1", lakehouse_id: "lh1", name: "Sales" };
const COMMON = [{ name: "order_id", kind: "integer", number: true }, { name: "amount", kind: "number", number: true },
  { name: "status", kind: "string", number: false }];

let answer = null;  // what sql_compare answers next, from its params
let exportAnswer = null;  // what sql_compare_export answers next
let startAs = null;  // (params, status) -> the status sql_start answers instead, or null

before(async () => {
  if (skip) return;
  const runs = sqlRunMocks(() => ({ columns: [{ name: "order_id", type: "int64" }], rows: [[1]] }));
  app = await openApp({
    engine: ["sql_format", "sql_analyze", "sql_queries_list"],
    mocks: { ...runs,
      sql_start: (p) => { const st = runs.sql_start(p); return startAs ? startAs(p, st) : st; },
      list_tables: () => ({ dbo: ["orders", "orders_rebuilt"] }),
      table_columns: () => [{ name: "order_id", type: "bigint" }, { name: "amount", type: "double" }, { name: "status", type: "string" }],
      sql_compare: (p) => answer(p),
      sql_compare_export: () => exportAnswer(),
    },
  });
});
after(async () => { await app?.close(); });

const dialog = () => page().getByRole("dialog", { name: "Compare data" });
const go = () => page().locator(".dialog-actions").getByRole("button", { name: "Compare" });
const closeButton = () => page().locator(".dialog-actions").getByRole("button", { name: "Close" });
const compares = () => app.calls.filter((c) => c.method === "sql_compare").map((c) => c.params);
async function openDialog() {
  await page().evaluate((lh) => openSqlQuery(lh), LH);
  await page().waitForSelector(".sql-edit .cm-editor");
  await page().getByRole("button", { name: "Compare data" }).click();
  await dialog().getByLabel("A: table").waitFor();
  return dialog();
}
async function until(check, what) {
  for (const end = Date.now() + 5000; !(await check());) {
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await new Promise((r) => setTimeout(r, 25));
  }
}
const base = (p, extra) => ({ result: "differs", level: "complete", method: "whole rows", keys: [], seconds: 12.4, rows: { a: 1, b: 3 },
  common: COMMON, columns: { only_a: [], only_b: [], types: [] }, limitations: [], status: p.status, offset: p.offset,
  counts: { same: 0, only_a: 1, only_b: 2, changed: null }, listed: 3, examples: [], ...extra });

test("the helpers: empty sides, a query's label, an endpoint's confirm, ids, decimal text and the showing line", { skip }, async () => {
  const got = await page().evaluate(() => ({
    emptyTable: sqlCompareSideQuery({ kind: "table", name: "" }),
    queryLabel: sqlCompareSideLabel({ kind: "query", sql: "SELECT 1" }, "B"),
    noCatalog: sqlCompareWarehouseTables(null, (s, n) => `${s}.${n}`),
    viewHasNoKey: sqlCompareWarehouseTables({ objects: [{ schema: "dbo", name: "v", type: "V" }, { schema: "dbo", name: "p", type: "P" }] }, (s, n) => `[${s}].[${n}]`),
    endpoint: sqlCompareFabricConfirm({ kind: "endpoint", name: "LH_Gold" }).text,
    noTiles: sqlCompareTiles({}),
    noSeconds: sqlCompareVerdict({ result: "same", rows: { a: 1, b: 1 }, level: "complete" }).text,
    ids: ["CustomerID", "customerId", "order id", "identity"].map(sqlCompareIsId),
    cells: [sqlCompareCell("1234567.50", { number: true }), sqlCompareCell("-1234", { number: true }), sqlCompareCell("12a", { number: true }),
      sqlCompareCell("1234.5", {}), sqlCompareCell(undefined), sqlCompareCell(7, { raw: true })],
    scale: [sqlCompareScale("10.250"), sqlCompareScale("x.5"), sqlCompareScale(null)],
    showing: [sqlCompareShowing({ listed: 0 }), sqlCompareShowing({ listed: 0, status: "only_b" }),
      sqlCompareShowing({ listed: 1, status: "only_a", examples: [{}] }), sqlCompareShowing({ listed: 120, offset: 50, examples: new Array(50).fill({}) })],
  }));
  assert.deepStrictEqual(got, {
    emptyTable: "", queryLabel: "B: query", noCatalog: [], viewHasNoKey: [{ name: "[dbo].[v]", columns: [], keys: [] }],
    endpoint: "Compare runs A, then B, on the SQL analytics endpoint. Both only read, and both use capacity. Nothing is changed.",
    noTiles: [], noSeconds: "1 row in A, 1 in B. Compared on this PC. Both only read, so nothing was changed.",
    ids: [true, true, true, false],
    cells: ["1,234,567.50", "-1,234", "12a", "1234.5", "", "7"],
    scale: [3, 0, 0],
    showing: ["", "No rows only in B.", "Showing 1 of 1 row only in A.", "Showing 51–100 of 120 rows that differ."],
  });
  assert.deepStrictEqual(app.errors, []);
});

test("notes name the columns only one side has and those whose type changed; a repeated row shows ×n; Previous pages back", { skip }, async () => {
  const d = await openDialog();
  answer = (p) => base(p, {
    columns: { only_a: ["region"], only_b: ["channel", "promo"], types: ["amount"] }, note: "Rows were matched as whole rows.",
    limitations: ["Map columns are compared as text."], listed: 120,
    examples: [{ status: "only_b", row: { order_id: 7, amount: 1, status: "new" }, times: 3 }] });
  await go().click();
  await d.locator(".sql-compare-verdict").getByText("Differs").waitFor();
  assert.match(await d.locator(".sql-compare-verdict").innerText(), /Compared on this PC in 12 s\./);
  assert.deepStrictEqual(await d.locator(".sql-compare-notes li").allInnerTexts(), ["Only in A: region.", "Only in B: channel and promo.",
    "Different types: amount.", "Rows were matched as whole rows.", "Map columns are compared as text."]);
  assert.strictEqual(await d.locator(".sql-compare-table tbody td").first().innerText(), "only in B ×3");
  await d.getByRole("button", { name: "Next" }).click();
  await until(() => compares().at(-1).offset === 50, "the second page");
  await d.getByRole("button", { name: "Previous" }).click();
  await until(() => compares().at(-1).offset === 0, "back to the first page");
  await closeButton().click();
  assert.deepStrictEqual(app.errors, []);
});

test("a tolerance must be 0 or more; a tolerance's chip removes it; a keyed row only A has says B has none", { skip }, async () => {
  const d = await openDialog();
  answer = (p) => base(p, { method: "keyed", keys: ["order_id"], counts: { same: 0, only_a: 1, only_b: 0, changed: 0 }, listed: 1,
    examples: [{ status: "only_a", key: { order_id: 9 } }] });
  await d.getByLabel("Add a key column").selectOption("order_id");
  await go().click();
  await d.locator(".sql-compare-verdict").waitFor();
  await d.getByRole("button", { name: "Show all columns" }).click();
  const row = d.locator(".sql-compare-table tbody tr").first();
  assert.deepStrictEqual(await row.locator("td").allInnerTexts(), ["9", "only in A", "No row in B with this key"]);

  const n = compares().length;
  await d.getByLabel("Number column").selectOption("amount");
  await d.getByLabel("Within").fill("-1");
  await d.getByRole("button", { name: "Add", exact: true }).click();
  await page().locator("#toast").getByText("Type a tolerance of 0 or more, like 0.01, then press Add.").waitFor();
  assert.strictEqual(compares().length, n, "nothing is compared");
  await d.getByLabel("Within").fill("0.5");
  await d.getByRole("button", { name: "Add", exact: true }).click();
  await d.getByRole("button", { name: "Remove the tolerance on amount" }).click();
  await until(() => compares().length === n + 2 && JSON.stringify(compares().at(-1).tolerance) === "{}", "the compare without the tolerance");
  await closeButton().click();
  assert.deepStrictEqual(app.errors, []);
});

test("a side that changes something is refused; a side that ends without an error says how it ended", { skip }, async () => {
  const d = await openDialog();
  answer = (p) => base(p);
  startAs = (p, st) => (p.query === "SELECT * FROM orders_rebuilt" ? { ...st, refused: true } : st);
  try {
    await go().click();
    await d.getByRole("alert").getByText("B changes something, and Compare data only reads. Pick a table or a query that only reads.").waitFor();
    startAs = (p, st) => (p.query === "SELECT * FROM orders" ? { ...st, state: "failed", error: "" } : st);
    await go().click();
    await d.getByRole("alert").getByText("A didn't finish. The query failed. Fix A, then press Compare.").waitFor();
  } finally { startAs = null; }
  await closeButton().click();
  assert.deepStrictEqual(app.errors, []);
});

test("a compare that fails says why; Export says when its result was cleaned up, and adds its notes", { skip }, async () => {
  const d = await openDialog();
  answer = (p) => base(p, { examples: [{ status: "only_a", row: { order_id: 1 } }] });
  await go().click();
  await d.locator(".sql-compare-verdict").waitFor();

  exportAnswer = () => ({ rerun_needed: true, message: "This result was cleaned up. Compare again to export." });
  await d.getByRole("button", { name: "Export" }).click();
  await page().locator("#toast").getByText("This result was cleaned up. Compare again to export.").waitFor();
  exportAnswer = () => ({ name: "Sales compare.csv", rows: 1, notes: ["Map columns are saved as text."] });
  await d.getByRole("button", { name: "Export" }).click();
  await page().locator("#toast").getByText("Saved 1 row that differ to Sales compare.csv in Downloads. Map columns are saved as text.").waitFor();

  answer = () => { throw new Error("The results couldn't be read: the spill folder is full."); };
  await d.getByRole("button", { name: /2\s*Only in B/ }).click();
  await d.getByRole("alert").getByText(/the spill folder is full/).waitFor();
  await closeButton().click();
  assert.deepStrictEqual(app.errors, []);
});
