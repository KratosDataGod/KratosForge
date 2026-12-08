// Plans on the SQL pages (sqlplan.js), what the other tests leave unchecked: on the Warehouse page's
// estimated plan, rows Fabric didn't estimate, a table named once however often it appears, each
// operator's share of the cost (never below 0, nothing when the cost is 0), the cost taken from the
// top operator when the statement has none, the heaviest operator marked, the indent of each level, a
// copy that fails, and an answer that isn't a plan cut at 20,000 characters; on the lakehouse page's
// DuckDB plan, a step's indent, level, and hover text. The views are drawn into a box; what the
// person sees is checked.
// Mutation batch 787 (docs/quality/mutation/batch-787.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const box = () => page().locator("#t-box");

const NS = "http://schemas.microsoft.com/sqlserver/2004/07/showplan";
const showplan = (statements) => `<?xml version="1.0" encoding="utf-16"?><ShowPlanXML xmlns="${NS}" Version="1.564"><BatchSequence><Batch><Statements>${statements}</Statements></Batch></BatchSequence></ShowPlanXML>`;
const SALES = '<OutputList><ColumnReference Schema="[dbo]" Table="[sales]" Column="id"/></OutputList><TableScan><Object Schema="[dbo]" Table="[sales]"/><Object Schema="[dbo]" Table="[sales]"/></TableScan>';
const PLAN = showplan(
  // 1: no statement cost; the top operator's is 10. The scan has no row estimate, the seek one that isn't a number.
  '<StmtSimple StatementText="SELECT 1" StatementEstRows="100"><QueryPlan>'
  + '<RelOp PhysicalOp="Hash Match" LogicalOp="Inner Join" EstimateRows="100" EstimatedTotalSubtreeCost="10"><Hash>'
  + `<RelOp PhysicalOp="Table Scan" LogicalOp="Table Scan" EstimatedTotalSubtreeCost="8">${SALES}</RelOp>`
  + '<RelOp PhysicalOp="Index Seek" LogicalOp="Index Seek" EstimateRows="unknown" EstimatedTotalSubtreeCost="1"/>'
  + "</Hash></RelOp></QueryPlan></StmtSimple>"
  // 2: an operator whose input costs more than it does.
  + '<StmtSimple StatementText="SELECT 2" StatementEstRows="1" StatementSubTreeCost="4"><QueryPlan>'
  + '<RelOp PhysicalOp="Compute Scalar" LogicalOp="Compute Scalar" EstimateRows="1" EstimatedTotalSubtreeCost="2">'
  + '<RelOp PhysicalOp="Constant Scan" LogicalOp="Constant Scan" EstimateRows="1" EstimatedTotalSubtreeCost="3"/></RelOp>'
  + "</QueryPlan></StmtSimple>"
  // 3: nothing costs anything.
  + '<StmtSimple StatementText="SELECT 3" StatementEstRows="1" StatementSubTreeCost="0"><QueryPlan>'
  + '<RelOp PhysicalOp="Constant Scan" LogicalOp="Constant Scan" EstimateRows="1" EstimatedTotalSubtreeCost="0"/>'
  + "</QueryPlan></StmtSimple>");

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {} });
});
after(async () => { await app?.close(); });
beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => { toastClose(); document.getElementById("t-box")?.remove(); });
  app.errors.length = 0;
});

const show = (fn, plan) => page().evaluate(([fn, plan]) => {
  const b = document.createElement("div"); b.id = "t-box"; document.body.prepend(b);
  b.append(fn === "local" ? sqlLocalPlanView(plan, { busy: false, ask: () => {} }) : sqlPlanView(plan));
}, [fn, plan]);

// Each operator of a statement: name, object, rows, share, heavy, indent.
const ops = (k) => box().locator(".sql-plan-stmt").nth(k).locator(".sql-plan-op").evaluateAll((els) => els.map((el) => {
  const name = el.querySelector(".sql-plan-name").cloneNode(true);
  name.querySelectorAll(".sr-only, .muted-text").forEach((x) => x.remove());
  return [name.textContent, el.querySelector(".sql-plan-object").textContent, el.querySelector(".sql-plan-rows").textContent,
    el.querySelector(".sql-plan-cost").textContent, el.classList.contains("heavy"), el.style.paddingLeft];
}));

test("the estimated plan shows rows, tables, shares, the heaviest operator and each level's indent", { skip }, async () => {
  await show("wh", { xml: PLAN, at: Date.now() });
  assert.deepStrictEqual(await box().locator(".sql-plan-stmt-head").allInnerTexts(),
    ["Statement 1 · 100 rows · cost 10", "Statement 2 · 1 rows · cost 4", "Statement 3 · 1 rows · cost 0"]);
  assert.deepStrictEqual(await ops(0), [
    ["Hash Match", "", "100 rows", "10%", false, "12px"],
    ["Table Scan", "dbo.sales", "? rows", "80%", true, "30px"],
    ["Index Seek", "", "? rows", "10%", false, "30px"],
  ]);
  assert.deepStrictEqual(await ops(1), [
    ["Compute Scalar", "", "1 rows", "0%", false, "12px"],
    ["Constant Scan", "", "1 rows", "75%", true, "30px"],
  ]);
  assert.deepStrictEqual(await ops(2), [["Constant Scan", "", "1 rows", "", false, "12px"]]);
  assert.deepStrictEqual(app.errors, []);
});

test("a copy of the XML that fails says so as an error", { skip }, async () => {
  await page().evaluate(() => {
    Object.defineProperty(navigator, "clipboard", { value: { writeText: () => Promise.reject(new Error("denied")) }, configurable: true });
  });
  await show("wh", { xml: PLAN, at: Date.now() });
  await box().getByRole("button", { name: "Copy XML" }).click();
  const t = page().locator("#toast");
  await t.getByText("Could not copy the XML.").waitFor();
  assert.strictEqual(await t.getAttribute("role"), "alert");
});

test("an answer that isn't a plan is shown up to 20,000 characters", { skip }, async () => {
  await show("wh", { xml: `<html>${"x".repeat(25000)}</html>`, at: Date.now() });
  assert.strictEqual((await box().locator(".sql-plan-xml").textContent()).length, 20000);
});

test("DuckDB's steps are indented by level, say their level, and show their details on hover", { skip }, async () => {
  await show("local", { at: Date.now(), more_steps: 0, steps: [
    { depth: 0, name: "PROJECTION", rows: null },
    { depth: 1, name: "SEQ_SCAN", rows: 4200, details: { Table: "sales" } },
  ] });
  const steps = box().locator(".sql-plan-op");
  assert.deepStrictEqual(await steps.evaluateAll((els) => els.map((el) => el.style.paddingLeft)), ["12px", "30px"]);
  assert.strictEqual(await steps.nth(1).locator(".sr-only").textContent(), "Level 2: ");
  assert.strictEqual(await steps.nth(0).getAttribute("title"), null);
  assert.strictEqual(await steps.nth(1).getAttribute("title"), "Table: sales");
  const obj = steps.nth(1).locator(".sql-plan-object");
  const detail = await obj.textContent();
  assert.ok(detail, "the step has a detail");
  assert.strictEqual(await obj.getAttribute("title"), detail);
  assert.deepStrictEqual(app.errors, []);
});
