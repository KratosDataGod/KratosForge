// Parameters and widgets bar against the real engine: the bar lists the parameter cell's values
// and the Databricks widgets, keeps a changed value with the notebook, and a run on this PC uses
// it while the cell's code stays as it was. No lakehouse is attached, so nothing reaches OneLake.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";

const CELLS = [
  { type: "code", cell_id: "p1", source: 'run_date = "2026-01-01"\nregion = "West"\nmax_rows = 100000\nfull_load = False', meta: { tags: ["parameters"] } },
  { type: "code", cell_id: "w1", source: 'dbutils.widgets.dropdown("env", "dev", ["dev", "test", "prod"], "Environment")\n'
    + 'dbutils.widgets.multiselect("regions", "East,West", ["East", "West", "North"], "Regions")', meta: {} },
  { type: "code", cell_id: "u1", source: 'print(run_date, max_rows, full_load, dbutils.widgets.get("env"), dbutils.widgets.get("regions"))', meta: {} },
];

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1440, height: 900 },
    engine: ["save_notebook", "notebook_inputs", "notebook_inputs_set", "start_cell", "poll_cell", "kernel_variables"],
  });
  await page().evaluate(async (cells) => {
    await rpc("save_notebook", { name: "Daily sales", cells });
    loadIntoState({ name: "Daily sales", cells });
    go("notebook");
  }, CELLS);
});

after(async () => { if (app) await app.close(); });

test("the bar lists parameters and widgets with their values from the code", { skip }, async () => {
  const bar = page().locator(".nb-inputs");
  await bar.getByText("Parameters and widgets").waitFor();
  assert.strictEqual(await bar.getByLabel(/^run_date/).inputValue(), "2026-01-01");
  assert.strictEqual(await bar.getByLabel(/^Environment/).inputValue(), "dev");
  assert.match(await bar.innerText(), /From the parameter cell \(cell 1\)/);
  assert.doesNotMatch(await bar.innerText(), /Preview/);
});

test("a changed value is kept and used by the run, and the code doesn't change", { skip }, async () => {
  const bar = page().locator(".nb-inputs");
  await bar.getByLabel(/^run_date/).fill("2026-10-19");
  await bar.getByLabel(/^run_date/).press("Enter");
  await bar.getByText(/Set here: run_date = 2026-10-19/).waitFor();
  await bar.getByLabel(/^full_load/).selectOption("True");
  await bar.getByLabel(/^Environment/).selectOption("prod");
  await bar.getByRole("checkbox", { name: "East" }).uncheck();
  await bar.getByText(/regions = West/).waitFor();
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "notebook-inputs-bar.png") });
  await page().evaluate(() => runCells(state.notebook.cells));
  await page().locator(".cell").nth(2).getByText("2026-10-19 100000 True prod West").waitFor({ timeout: 60000 });
  assert.strictEqual(await page().evaluate(() => state.notebook.cells[0].source.split("\n")[0]), 'run_date = "2026-01-01"');
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "notebook-inputs-run.png") });
});

test("a bad value says what's wrong, and Reset puts back the code's values", { skip }, async () => {
  const bar = page().locator(".nb-inputs");
  await bar.getByLabel(/^max_rows/).fill("lots");
  await bar.getByLabel(/^max_rows/).press("Enter");
  await bar.getByRole("alert").getByText("Type a whole number.").waitFor();
  await bar.getByRole("button", { name: "Reset to code" }).click();
  await page().waitForFunction(() => !document.querySelector(".nb-inputs [role=alert]"));
  assert.strictEqual(await bar.getByLabel(/^run_date/).inputValue(), "2026-01-01");
  assert.strictEqual(await bar.getByLabel(/^Environment/).inputValue(), "dev");
});

test("two quick changes and an immediate run keep both values, even when saving is slow", { skip }, async () => {
  const bar = page().locator(".nb-inputs");
  // Each save takes a while, as on a busy PC: the second change starts before the first has saved.
  await page().evaluate(() => {
    window.__fdCallFast = window.__fdCall;  // harness.cjs: every engine call goes through it
    window.__fdCall = async (method, params) => {
      if (method === "notebook_inputs_set") await new Promise((r) => setTimeout(r, 400));
      return window.__fdCallFast(method, params);
    };
  });
  try {
    await bar.getByLabel(/^full_load/).selectOption("True");
    await bar.getByLabel(/^Environment/).selectOption("test");
    await page().evaluate(() => runCells(state.notebook.cells));
    await page().locator(".cell").nth(2).getByText("2026-01-01 100000 True test East,West").waitFor({ timeout: 60000 });
    const kept = await page().evaluate(() => [state.nbInputs.parameters.find((p) => p.name === "full_load").value,
      state.nbInputs.widgets.find((w) => w.name === "env").value]);
    assert.deepStrictEqual(kept, ["True", "test"]);
  } finally {
    await page().evaluate(() => { window.__fdCall = window.__fdCallFast; });
  }
});

test("a save that fails partway doesn't stop later saves or runs", { skip }, async () => {
  const bar = page().locator(".nb-inputs");
  // Drawing the bar after the first save throws once; the queue has to carry on past it.
  await page().evaluate(() => {
    window.renderInputsReal = renderInputs;
    window.renderInputs = () => { window.renderInputs = window.renderInputsReal; throw new Error("draw failed"); };
  });
  await bar.getByLabel(/^Environment/).selectOption("prod");
  await page().locator("#toast", { hasText: "Could not keep the value" }).waitFor();
  await page().waitForFunction(() => renderInputs === window.renderInputsReal);
  await bar.getByLabel(/^full_load/).selectOption("False");
  await page().evaluate(() => runCells(state.notebook.cells));
  await page().locator(".cell").nth(2).getByText("2026-01-01 100000 False prod East,West").waitFor({ timeout: 60000 });
  assert.deepStrictEqual(app.errors, []);
});
