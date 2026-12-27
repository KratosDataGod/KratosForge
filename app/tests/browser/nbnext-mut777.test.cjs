// The notebook's next-step line after a run (nbnext.js) beyond nbnext-coverage.test.cjs: one error
// and two warnings are counted in the right words, a notebook with unsaved changes is offered Save,
// and the line's Close button is a 14 px icon. The functions the buttons call are recorded instead of run.
// Mutation batch 777 (docs/quality/mutation/batch-777.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CELLS = [{ type: "code", cell_id: "c1", source: "a = 1", meta: {} }, { type: "code", cell_id: "c2", source: "b = 2", meta: {} }];
const SPIED = ["openValidate", "saveNotebook"];

let app;
const page = () => app.page;
const line = () => page().locator(".nb-next");

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { save_notebook: () => ({ saved: true }) } });
  await page().evaluate(() => { state.settings = { ...(state.settings || {}), show_preview: { value: true } }; });
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(([cells, spied]) => {
    loadIntoState({ name: "Next", cells: structuredClone(cells) });
    state.kernel = "idle";
    go("notebook");
    window.__done = [];
    window.__real = window.__real || {};
    for (const n of spied) {
      window.__real[n] ||= window[n];
      window[n] = (...a) => { window.__done.push([n, ...a.map((x) => x?.name || x)]); };
    }
  }, [CELLS, SPIED]);
  app.errors.length = 0;
});

const afterRun = (extra) => page().evaluate((extra) => {
  const nb = state.notebook;
  Object.assign(nb, extra);
  nb.lastRun = { whole: true, ran: 2, of: 2, seconds: 1 };
  refreshNbNextLine(nb);
}, extra);

test("one error and two warnings are counted in the right words", { skip }, async () => {
  await afterRun({ validate: { record: { counts: { error: 1, warning: 2 } } } });
  await line().waitFor();
  assert.strictEqual(await line().locator('[data-recommendation="notebook.findings"]').innerText(), "Validate found 1 error and 2 warnings.");
});

test("a notebook with unsaved changes is offered Save after the run", { skip }, async () => {
  await afterRun({ dirty: true });
  await line().waitFor();
  assert.strictEqual(await line().locator('[data-recommendation="notebook.unsaved"]').innerText(), "It has unsaved changes.");
  await line().getByRole("button", { name: "Save the notebook" }).click();
  assert.deepStrictEqual(await page().evaluate(() => window.__done), [["saveNotebook"]]);
  assert.deepStrictEqual(app.errors, []);
});

test("the line's Close button is a 14 px icon", { skip }, async () => {
  await afterRun({});
  await line().waitFor();
  const box = await line().getByRole("button", { name: "Close" }).locator("svg").boundingBox();
  assert.deepStrictEqual([box.width, box.height], [14, 14]);
});
