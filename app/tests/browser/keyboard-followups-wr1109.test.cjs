// WR-1109: two keyboard follow-ups from the Stable gate accessibility pass (see harness.cjs for how to run it).
// - Monitor > Runs: a filter (Environment, Where it ran, Problems first) redraws the page, and the control
//   that was pressed keeps focus, so a keyboard user isn't sent back to the top. A run row that opens
//   something is read by a name (activity, status, where, when and what Enter does), not as a bare "row".
// - Prove: opening the pane puts focus on it, so a screen reader reads "Prove this notebook"; closing it
//   puts focus back on the Prove button.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;
const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
const LAKEHOUSE = { name: "SalesLH", workspace_id: "ws-1", lakehouse_id: "lh-1", workspace_name: "Contoso Sales" };
const RUNS = [
  { run_id: "r1", entity: "silver.orders", env: "dev", status: "failed", started_at: ago(3600), seconds: 12, rows_written: 0, error: "Key column order_id has nulls" },
  { run_id: "r2", entity: "gold.daily_sales", env: "dev", status: "ok", started_at: ago(7200), seconds: 30, rows_written: 1200 },
];
const CHECK = { check: { ok: true, blockers: [], engine: "python", limits: [], warnings: [], notes: [] }, environment: { modules: [] },
  plan: { pc: "Runs every code cell in a fresh kernel on this PC.", fabric: "Publishes a copy and runs it there.", inputs: "", outputs: "", identity: "" } };

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    history: () => [], meta_runs_all: () => ({ runs: RUNS, unavailable: {} }), fabric_runs: () => [], pc_schedule_runs: () => [],
    save_notebook: () => ({ saved: true }),
    prove_check: () => CHECK, prove_rules_get: () => ({}), prove_list: () => [], risk_check: () => ({ result: "pass", can_proceed: true, findings: [] }),
  } });
  await page().waitForSelector("#rail-main .rail-item");
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

const active = () => page().evaluate(() => {
  const e = document.activeElement;
  return e && e !== document.body ? { fkey: e.dataset.fkey || null, name: (e.getAttribute("aria-label") || e.textContent || "").trim(), tag: e.tagName } : null;
});

async function openRuns() {
  await page().evaluate(() => { Object.assign(monitorPage, { panel: "runs", env: "all", where: "any", problemsFirst: true }); go("monitor"); });
  await page().locator(".page.monitor tr.click", { hasText: "silver.orders" }).waitFor();
}

test("a Monitor filter pressed from the keyboard keeps focus after the page redraws", { skip }, async () => {
  await openRuns();
  for (const [group, label, fkey] of [["Where it ran", "This PC", "seg:where:local"], ["Environment", "Dev", "seg:env:dev"],
    ["Where it ran", "Anywhere", "seg:where:any"], ["Environment", "All", "seg:env:all"]]) {
    await page().getByRole("group", { name: group }).getByRole("button", { name: label, exact: true }).focus();
    await page().keyboard.press("Enter");
    await page().waitForFunction((k) => document.activeElement?.dataset?.fkey === k
      && document.activeElement.getAttribute("aria-pressed") === "true", fkey);
  }
  const box = page().getByRole("checkbox", { name: "Problems first" });
  await box.focus();
  await page().keyboard.press("Space");
  await page().waitForFunction(() => document.activeElement?.dataset?.fkey === "problems-first" && !document.activeElement.checked);
  await page().keyboard.press("Space");
  await page().waitForFunction(() => document.activeElement?.dataset?.fkey === "problems-first" && document.activeElement.checked);
  // The page switcher: going to another page and back to Runs keeps focus on the button pressed.
  const pages = page().getByRole("group", { name: "KratosForge pages" });
  const other = (await pages.getByRole("button").allTextContents()).map((t) => t.trim()).find((t) => !t.startsWith("Runs"));
  assert.ok(other, "the Monitor page switcher has a second page");
  for (const label of [other, "Runs"]) {
    await pages.getByRole("button", { name: label }).focus();
    await page().keyboard.press("Enter");
    await page().waitForFunction((l) => document.activeElement?.dataset?.fkey?.startsWith("page:")
      && document.activeElement.textContent.trim() === l && document.activeElement.getAttribute("aria-pressed") === "true", label);
  }
  assert.deepStrictEqual(app.errors, []);
});

test("a run row that opens Details is read by its activity, status, where and when, and what Enter does", { skip }, async () => {
  await openRuns();
  const row = page().locator(".page.monitor tr.click", { hasText: "silver.orders" });
  const name = await row.getAttribute("aria-label");
  assert.match(name, /^silver\.orders: Failed, .+, .+\. Enter opens its details\.$/);
  await row.focus();
  assert.strictEqual((await active()).tag, "TR");
  // Every focusable row has a name; a row with nothing to open isn't named (its cells read as they are).
  const unnamed = await page().evaluate(() => [...document.querySelectorAll(".page.monitor tbody tr.click")].filter((tr) => !tr.getAttribute("aria-label")).length);
  assert.strictEqual(unnamed, 0);
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".page.monitor"), []);
});

test("Prove opens with focus on its pane and closes with focus back on the Prove button", { skip }, async () => {
  await page().evaluate((lh) => {
    loadIntoState({ name: "Daily sales", cells: [{ type: "code", cell_id: "a", source: "x = 1", meta: {} }], lakehouse: lh });
    state.user = "chris@contoso.com";
    state.ribbonTab = "run";
    go("notebook");
  }, LAKEHOUSE);
  const button = page().locator("[data-prove-toggle]");
  await button.focus();
  await page().keyboard.press("Enter");
  await page().locator(".provepane").getByText("Ready to prove", { exact: false }).waitFor();
  assert.strictEqual((await active()).name, "Prove this notebook");
  await page().locator(".provepane").getByRole("button", { name: "Close" }).first().focus();
  await page().keyboard.press("Enter");
  await page().locator(".provepane").waitFor({ state: "detached" });
  await page().waitForFunction(() => document.activeElement?.matches("[data-prove-toggle]"));
  assert.deepStrictEqual(app.errors, []);
});
