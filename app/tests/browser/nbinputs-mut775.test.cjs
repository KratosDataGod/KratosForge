// The Parameters and Widgets bar (nbinputs.js) beyond notebook-inputs.test.cjs, against the real
// engine: a True/False parameter's box shows the code's value, each row names its kind (a parameter's
// type, a widget's kind), only a value changed in the bar is marked as changed, a notebook with
// parameters and no widgets gets the bar, one with neither gets none, and Reset to code is offered
// only when there is something to reset.
// Mutation batch 775 (docs/quality/mutation/batch-775.md).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CELLS = [
  { type: "code", cell_id: "p1", source: 'region = "West"\nfull_load = False\ndry_run = True', meta: { tags: ["parameters"] } },
  { type: "code", cell_id: "w1", source: 'dbutils.widgets.dropdown("env", "dev", ["dev", "test", "prod"], "Environment")', meta: {} },
];

let app;
const page = () => app.page;
const bar = () => page().locator(".nb-inputs");
const row = (id) => bar().locator(".nb-input").filter({ has: page().locator(`#${id}`) });

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["save_notebook", "notebook_inputs", "notebook_inputs_set"] });
  await page().evaluate(async (cells) => {
    await rpc("save_notebook", { name: "Kinds", cells });
    await rpc("notebook_inputs_set", { name: "Kinds", cells, values: { parameters: {}, widgets: {} } });
    state.nbInputsCollapsed = false;
    loadIntoState({ name: "Kinds", cells });
    go("notebook");
  }, CELLS);
  await bar().waitFor();
});
after(async () => { await app?.close(); });

test("a True/False parameter's box shows the value the code gives it", { skip }, async () => {
  assert.strictEqual(await bar().locator("#nbin-parameters-full_load").inputValue(), "False");
  assert.strictEqual(await bar().locator("#nbin-parameters-dry_run").inputValue(), "True");
});

test("each row names its kind: the parameter's type, the widget's kind", { skip }, async () => {
  assert.strictEqual(await row("nbin-parameters-full_load").locator(".nb-input-kind").textContent(), "bool");
  assert.strictEqual(await row("nbin-parameters-region").locator(".nb-input-kind").textContent(), "str");
  assert.strictEqual(await row("nbin-widgets-env").locator(".nb-input-kind").textContent(), "dropdown");
});

test("only a value changed in the bar is marked as changed, and only then can Reset put it back", { skip }, async () => {
  const reset = bar().getByRole("button", { name: "Reset to code" });
  assert.strictEqual(await reset.isDisabled(), true, "nothing to reset yet");
  assert.doesNotMatch(await bar().innerText(), /Set here:/);
  for (const id of ["nbin-parameters-region", "nbin-parameters-full_load", "nbin-widgets-env"]) {
    assert.doesNotMatch(await row(id).getAttribute("class"), /\bchanged\b/, id);
  }
  await bar().locator("#nbin-widgets-env").selectOption("prod");
  await bar().getByText("Set here: env = prod.").waitFor();
  assert.match(await row("nbin-widgets-env").getAttribute("class"), /\bchanged\b/);
  assert.doesNotMatch(await row("nbin-parameters-region").getAttribute("class"), /\bchanged\b/);
  assert.strictEqual(await reset.isDisabled(), false);
  await reset.click();
  await page().waitForFunction(() => !document.querySelector(".nb-inputs").innerText.includes("Set here:"));
  assert.strictEqual(await bar().locator("#nbin-widgets-env").inputValue(), "dev");
  assert.strictEqual(await reset.isDisabled(), true);
});

test("the Hide parameters chevron is a 14 px icon, like the bar's other small buttons", { skip }, async () => {
  const box = await bar().getByRole("button", { name: "Hide parameters" }).locator("svg").boundingBox();
  assert.deepStrictEqual([box.width, box.height], [14, 14]);
});

const open = (name, cells) => page().evaluate(async ({ name, cells }) => {
  await rpc("save_notebook", { name, cells });
  loadIntoState({ name, cells });
  go("notebook");
}, { name, cells });
const fetched = (name) => page().waitForFunction((n) => state.nbInputs?.notebook === n, name);

test("a notebook with a parameter cell and no widgets gets a Parameters bar", { skip }, async () => {
  await open("Params only", [{ type: "code", cell_id: "p", source: 'region = "West"', meta: { tags: ["parameters"] } }]);
  await fetched("Params only");
  await bar().waitFor();
  assert.strictEqual(await bar().locator(".nb-inputs-head b").first().evaluate((b) => b.firstChild.textContent), "Parameters");
  assert.strictEqual(await bar().locator("#nbin-parameters-region").inputValue(), "West");
});

test("a notebook with no parameters or widgets has no bar, and nothing goes wrong", { skip }, async () => {
  await open("Plain", [{ type: "code", cell_id: "c", source: "x = 1", meta: {} }]);
  await fetched("Plain");
  await page().locator('[data-cell]').first().waitFor();
  assert.strictEqual(await page().locator(".nb-inputs").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});
