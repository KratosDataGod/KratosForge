// IntelliSense in Python cells (nbintel.js) beyond nbintel-coverage.test.cjs: where the cards sit (the
// signature help 4 px above the line, a hover card that would run off the bottom shown above it, one near the
// right edge kept 8 px in), signature help when the cursor moves into a call without
// typing and none for a notebook that runs in Fabric, Esc still leaving the cell after a hover card has
// been shown, an error on the first line underlined there, and a best-practice rule the governance
// settings require underlined even after someone dismissed it. kernel_inspect, notebook_syntax and the
// governance and learn calls are mocked.
// Mutation batch 776 (docs/quality/mutation/batch-776.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
let syntax = () => [];
let practiceSettings = {};
const page = () => app.page;

const HOVER = { name: "load", kind: "function", signature: "(path)", doc: "Read the rows.", from: 0 };
const CALL = { name: "load", params: ["path", "limit=10"], active: 0, returns: "list", doc: "" };
// As the kernel answers: signature help only while the code before the cursor has a call still open.
const inCall = (code) => code.split("(").length > code.split(")").length;

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    save_notebook: () => ({ saved: true }),
    kernel_inspect: (p) => (p.call ? (inCall(p.code) ? CALL : null) : { ...HOVER, from: Math.max(0, p.code.indexOf("load")) }),
    notebook_syntax: (p) => syntax(p),
    governance_practice_settings: () => ({ settings: practiceSettings }),
    learn_dismissals: () => [{ rule_id: "NB099", scope: "never" }],
    learn_rule_guides: () => ({}),
    learn_team_notes: () => ({ notes: {} }),
  } });
  await page().evaluate(() => { state.settings = { ...(state.settings || {}), show_preview: { value: true } }; });
});
after(async () => { await app?.close(); });
beforeEach(async () => {
  if (skip) return;
  syntax = () => [];
  practiceSettings = {};
  await page().setViewportSize({ width: 1280, height: 720 });
  await page().mouse.move(1, 1);
  await page().evaluate(() => intelHide());
  app.errors.length = 0;
});

const load = (sources, extra = {}) => page().evaluate(([sources, extra]) => {
  loadIntoState({ name: `Intel ${Math.random().toString(36).slice(2, 7)}`, cells: sources.map((source, i) => ({ type: "code", cell_id: `c${i}`, source, meta: {} })) });
  Object.assign(state.notebook, extra);
  go("notebook");
}, [sources, extra]).then(() => page().locator(".cell .cm-content").first().waitFor());

// The window point over the nth character of `text` in cell i.
const pointAt = (i, text, k = 1) => page().evaluate(([i, text, k]) => {
  const v = editors.get(state.notebook.cells[i].id);
  const c = v.coordsAtPos(v.state.doc.toString().indexOf(text) + k);
  return { x: c.left + 1, y: (c.top + c.bottom) / 2 };
}, [i, text, k]);
const hoverCard = () => page().locator(".nb-intel.hover:not([hidden])");
const callCard = () => page().locator(".nb-intel.call:not([hidden])");

test("signature help sits 4 px above the cursor's line", { skip }, async () => {
  await load(["x = 1\ny = 2\nrows = load(", "z = 3"]);
  await page().locator(".cell .cm-content").first().click();
  await page().keyboard.press("Control+End");
  await callCard().waitFor();
  const [bottom, lineTop] = await page().evaluate(() => {
    const view = editors.get(state.notebook.cells[0].id);
    return [document.querySelector(".nb-intel.call").getBoundingClientRect().bottom, view.coordsAtPos(view.state.selection.main.head).top];
  });
  assert.ok(Math.abs(lineTop - 4 - bottom) < 0.5, `the card's bottom ${bottom} is 4 px above the line's top ${lineTop}`);
});

test("moving the cursor into a call without typing shows its signature help", { skip }, async () => {
  await load(["rows = load(path)\nx = 1"]);
  const before = app.calls.length;
  await page().evaluate(() => {
    const view = editors.get(state.notebook.cells[0].id);
    view.focus();
    view.dispatch({ selection: { anchor: view.state.doc.length } });
  });
  // At the end, outside the call: the kernel is asked and there is no help to show.
  await page().waitForFunction(() => document.activeElement.closest(".cm-editor"));
  for (const end = Date.now() + 10000; !app.calls.slice(before).some((c) => c.method === "kernel_inspect" && c.params.code.endsWith("x = 1"));) {
    if (Date.now() > end) throw new Error("signature help never asked");
    await page().evaluate(() => new Promise((r) => requestAnimationFrame(r)));
  }
  assert.strictEqual(await callCard().count(), 0);
  await page().evaluate(() => editors.get(state.notebook.cells[0].id).dispatch({ selection: { anchor: "rows = load(".length } }));
  await callCard().waitFor();
  assert.match(await callCard().innerText(), /load\(path, limit=10\) -> list/);
});

test("a notebook that runs in Fabric shows no signature help and doesn't ask the kernel", { skip }, async () => {
  await load(["x = 1"], { compute: "fabric" });
  await page().locator(".cell .cm-content").first().click();
  await page().keyboard.press("End");
  const before = app.calls.length;
  await page().keyboard.type("\nrows = load(");
  await page().waitForFunction(() => editors.get(state.notebook.cells[0].id).state.doc.toString().includes("rows = load("));
  // The syntax check asks 700 ms after the last change; signature help would have asked at 180 ms.
  for (const end = Date.now() + 10000; !app.calls.slice(before).some((c) => c.method === "notebook_syntax" && c.params.source.includes("load("));) {
    if (Date.now() > end) throw new Error("the syntax check never ran");
    await page().evaluate(() => new Promise((r) => requestAnimationFrame(r)));
  }
  assert.strictEqual(app.calls.slice(before).filter((c) => c.method === "kernel_inspect").length, 0);
  assert.strictEqual(await callCard().count(), 0);
});

test("after a hover card was shown and closed, Esc still takes the cell to command mode", { skip }, async () => {
  await load(["rows = load(path)"]);
  const at = await pointAt(0, "load");
  await page().mouse.move(at.x, at.y);
  await hoverCard().waitFor();
  await page().keyboard.press("Escape");
  await hoverCard().waitFor({ state: "detached" });
  await page().mouse.move(1, 1);
  await page().locator(".cell .cm-content").first().click();
  await page().keyboard.press("End");
  await page().keyboard.type(" ");
  await page().waitForFunction(() => editors.get(state.notebook.cells[0].id).state.doc.toString() === "rows = load(path) ");
  await page().keyboard.press("Escape");
  await page().waitForFunction(() => !document.activeElement.closest(".cm-editor"));
});

test("a hover card that would run off the bottom of the window shows above the name", { skip }, async () => {
  await load(["rows = load(path)"]);
  const at = await pointAt(0, "load");
  await page().mouse.move(at.x, at.y);
  await hoverCard().waitFor();
  const nameAt = () => page().evaluate(() => {
    const view = editors.get(state.notebook.cells[0].id);
    const c = view.coordsAtPos(view.state.doc.toString().indexOf("load"));
    return [document.querySelector(".nb-intel.hover").getBoundingClientRect().height, c.bottom, c.top];
  });
  const [cardH, lineBottom] = await nameAt();
  await page().mouse.move(1, 1);
  await hoverCard().waitFor({ state: "detached" });
  // A window just too short for the card below the line (with its 8 px margin): 4 px short.
  await page().setViewportSize({ width: 1280, height: Math.ceil(lineBottom + 4 + cardH + 8 - 4) });
  await page().mouse.move(at.x, at.y);
  await hoverCard().waitFor();
  const top = await page().evaluate(() => document.querySelector(".nb-intel.hover").getBoundingClientRect().top);
  const [, , lineTop] = await nameAt();
  assert.ok(Math.abs(top - Math.max(8, lineTop - cardH - 4)) < 0.5, `the card is above the line (top ${top})`);
});

test("a hover card for a name near the right edge stays 8 px inside the window", { skip }, async () => {
  const long = `${"padding_".repeat(40)}x = load(path)`;
  await load([long]);
  // Scroll the long line so "load" sits near the editor's right edge.
  await page().evaluate(() => {
    const view = editors.get(state.notebook.cells[0].id);
    const at = view.coordsAtPos(view.state.doc.toString().indexOf("load"));
    const right = view.scrollDOM.getBoundingClientRect().right;
    view.scrollDOM.scrollLeft += at.left - (right - 60);
  });
  await page().waitForFunction(() => editors.get(state.notebook.cells[0].id).scrollDOM.scrollLeft > 0);
  const at = await pointAt(0, "load(path)");
  await page().mouse.move(at.x, at.y);
  await hoverCard().waitFor();
  const [right, width, nameLeft, cardW] = await page().evaluate(() => {
    const r = document.querySelector(".nb-intel.hover").getBoundingClientRect();
    const view = editors.get(state.notebook.cells[0].id);
    return [r.right, window.innerWidth, view.coordsAtPos(view.state.doc.toString().indexOf("load")).left, r.width];
  });
  assert.ok(nameLeft + cardW > width - 8, "the card wouldn't fit where the name starts");
  assert.ok(Math.abs(right - (width - 8)) < 0.5, `the card's right edge ${right} is 8 px inside the window (${width})`);
});

test("a syntax error on the first line is underlined on the first line", { skip }, async () => {
  syntax = () => [{ line: 1, col: 0, end_line: 1, end_col: 4, message: "invalid syntax" }];
  await load(["oops = = 1\nfine = 2"]);
  const mark = page().locator(".cell .cm-lintRange-error").first();
  await mark.waitFor({ timeout: 5000 });
  assert.strictEqual(await mark.innerText(), "oops");
});

const RULE = { line: 1, col: 0, end_line: 1, end_col: 4, message: "Rule NB099", severity: "warning", source: "Best practices", rule_id: "NB099" };

test("a dismissed best-practice rule the governance settings require is still underlined", { skip }, async () => {
  practiceSettings = { NB099: { enabled: true } };
  syntax = ({ settings }) => [{ ...RULE, message: `Rule NB099 (${settings?.NB099?.enabled ? "required" : "not set"})` }];
  await load(["rows = 1"]);
  const mark = page().locator(".cell .cm-lintRange-warning").first();
  await mark.waitFor({ timeout: 5000 });
  assert.strictEqual(await mark.innerText(), "rows");
  const sent = app.calls.filter((c) => c.method === "notebook_syntax").at(-1).params.settings;
  assert.deepStrictEqual(sent, { NB099: { enabled: true } });
});

test("the Best practices panel's own settings are the ones the underline uses", { skip }, async () => {
  syntax = () => [RULE];
  await load(["rows = 1"], { practices: { settings: { NB099: { enabled: true } } } });
  const mark = page().locator(".cell .cm-lintRange-warning").first();
  await mark.waitFor({ timeout: 5000 });
  const sent = app.calls.filter((c) => c.method === "notebook_syntax").at(-1).params.settings;
  assert.deepStrictEqual(sent, { NB099: { enabled: true } });
});
