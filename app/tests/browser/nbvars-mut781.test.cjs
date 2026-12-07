// The Variables pane's table (nbvars.js), what the other tests leave unchecked: sizing by memory when a
// size is 0, the footer's count and total, a row's size and its hover text, the arrow on the sorted
// column, a fresh list of variables read again from the kernel, a list shown whole, and the hover
// text on a value that couldn't be read. The table is drawn into a box with the kernel's replies
// mocked; what the person sees is checked.
// Mutation batch 781 (docs/quality/mutation/batch-781.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const ROWS = [
  { name: "big", type: "int", size: "", memory: 100, value: "1", expandable: false },
  { name: "nums", type: "list", size: "2", memory: 50, value: "[1, 2]", expandable: true },
  { name: "slow", type: "str", size: "", memory: null, value: "?", expandable: false },
];
const DETAIL = {
  nums: () => ({ name: "nums", items: [{ key: "0", type: "int", value: "1" }, { key: "1", type: "int", value: "2" }], total: 2 }),
};

let app;
const page = () => app.page;
const box = () => page().locator("#t-box");
const draw = (rows) => page().evaluate((r) => {
  document.getElementById("t-box")?.remove();
  const b = document.createElement("div"); b.id = "t-box"; document.body.append(b);
  b.append(variableTable(r));
}, rows);
const names = () => box().locator("tbody tr:not(.vars-detail) td.name").allInnerTexts();
const row = (name) => box().locator("table.vars:not(.inner) > tbody > tr", { has: page().locator("td.name", { hasText: name }) });

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: { kernel_variable_detail: (p) => DETAIL[p.name]() } });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    Object.assign(nbVars, { filter: "", sort: "name", desc: false, rows: null });
    nbVars.open.clear(); nbVars.detail.clear();
  });
  app.calls.length = 0;
  app.errors.length = 0;
});

test("the footer counts the variables and adds up their memory", { skip }, async () => {
  await draw(ROWS);
  assert.strictEqual(await box().locator(".vars-foot").innerText(), "3 variables, about 150 B in memory");
  await draw(ROWS.slice(0, 2));
  assert.strictEqual(await box().locator(".vars-foot").innerText(), "2 variables, about 150 B in memory");
  await draw(ROWS.slice(0, 1));
  assert.strictEqual(await box().locator(".vars-foot").innerText(), "1 variable, about 100 B in memory");
});

test("a row with no size shows its memory, with hover text only when the memory is known", { skip }, async () => {
  await draw(ROWS);
  const big = row("big").locator("td").nth(2);
  assert.strictEqual(await big.innerText(), "100 B");
  assert.strictEqual(await big.getAttribute("title"), "About 100 B in memory");
  const nums = row("nums").locator("td").nth(2);
  assert.strictEqual(await nums.innerText(), "2");
  assert.strictEqual(await nums.getAttribute("title"), "About 50 B in memory");
  assert.strictEqual(await row("slow").locator("td").nth(2).getAttribute("title"), "");
});

test("a value that couldn't be read says so on hover; others have no hover text", { skip }, async () => {
  await draw(ROWS);
  assert.strictEqual(await row("slow").locator("td").nth(3).getAttribute("title"), "This value couldn't be read in time, so it isn't shown.");
  assert.strictEqual(await row("big").locator("td").nth(3).getAttribute("title"), null);
});

test("only the sorted column carries an arrow", { skip }, async () => {
  await draw(ROWS);
  assert.deepStrictEqual(await box().locator("thead th").allInnerTexts(), ["Name ▴", "Type", "Size", "Value"]);
  await box().getByRole("button", { name: /^Size/ }).click();
  assert.deepStrictEqual(await box().locator("thead th").allInnerTexts(), ["Name", "Type", "Size ▴", "Value"]);
});

test("sorting by size puts a size of 0 after a size of 1, whatever order they came in", { skip }, async () => {
  const zero = { name: "a", type: "int", size: "", memory: 0, value: "0", expandable: false };
  const one = { name: "z", type: "int", size: "", memory: 1, value: "1", expandable: false };
  for (const rows of [[zero, one], [one, zero]]) {
    await page().evaluate(() => Object.assign(nbVars, { sort: "name", desc: false }));
    await draw(rows);
    await box().getByRole("button", { name: /^Size/ }).click();
    assert.deepStrictEqual(await names(), ["z", "a"]);
  }
});

test("the open chevron is a small 12 pixel icon", { skip }, async () => {
  await draw(ROWS);
  const bb = await row("nums").locator("button.vars-open svg").boundingBox();
  assert.strictEqual(bb.width, 12);
});

test("a list shown whole has no 'Showing the first' note", { skip }, async () => {
  await draw(ROWS);
  await box().getByRole("button", { name: "Open nums" }).click();
  await box().locator(".vars-detail td.name", { hasText: "1" }).waitFor();
  assert.strictEqual(await box().locator(".vars-detail").getByText(/Showing the first/).count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("new values from the kernel are read again when a variable is opened", { skip }, async () => {
  await draw(ROWS);
  await box().getByRole("button", { name: "Open nums" }).click();
  await box().locator(".vars-detail td.name", { hasText: "1" }).waitFor();
  await box().getByRole("button", { name: "Close nums" }).click();
  await box().locator(".vars-detail").waitFor({ state: "detached" });
  await draw(structuredClone(ROWS));
  await box().getByRole("button", { name: "Open nums" }).click();
  await box().locator(".vars-detail td.name", { hasText: "1" }).waitFor();
  assert.strictEqual(app.calls.filter((c) => c.method === "kernel_variable_detail").length, 2);
  assert.deepStrictEqual(app.errors, []);
});
