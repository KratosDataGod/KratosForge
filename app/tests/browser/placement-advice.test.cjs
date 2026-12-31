// The where-to-run advice chip beside the notebook's Runs on (prove.js, OPT-013): placement_advice's
// headline on the chip, its reasons and evidence in a dialog, and nothing sent that changes Runs on.
// axe covers dialogs: prove.js:showPlacementAdvice
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CAVEAT = "Advice only: nothing changes until you change Runs on. A run on this PC still reads and writes OneLake, which uses capacity.";
const ADVICE = {
  pc: { notebook: "nb", revision: "7c1e0000aaaa", place: "pc", headline: "Run it on this PC", enforced: false, caveat: CAVEAT,
    next_step: null, reasons: [
      { kind: "compatibility", text: "No cell stops it on this PC or in Fabric.", evidence: { side: "both" } },
      { kind: "proof", text: "Same results on this PC and in Fabric.", evidence: { receipt_id: "r1" } },
      { kind: "cu", text: "The proof's Fabric run used 0.42 CU hours of Fabric job compute (measured).", evidence: { receipt_id: "r1" } },
    ] },
  unknown: { notebook: "nb", revision: "0b1d", place: "unknown", headline: "Not enough evidence to choose", enforced: false, caveat: CAVEAT,
    next_step: "Prove the notebook to compare its results and time on this PC and in Fabric.",
    reasons: [{ kind: "proof", text: "No proof yet: Prove hasn't run this notebook on this PC and in Fabric.", evidence: {} }] },
};
let answer;
let app;
const page = () => app.page;
const sent = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    placement_advice: () => { if (answer instanceof Error) throw answer; return answer; },
    save_notebook: () => ({ saved: true }),
    notebook_dependencies: () => ({ cells: [] }),
  } });
});
after(async () => { await app?.close(); });
beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => closeDialog());
  app.calls.length = 0;
  app.errors.length = 0;
});

async function open(name) {
  await page().evaluate((name) => {
    loadIntoState({ name, cells: [{ type: "code", cell_id: "a", source: "x = 1", meta: {} }], lakehouse: null });
    state.ribbonTab = "home";
    go("notebook");
  }, name);
}
const chip = () => page().locator(".placement-chip");

test("the chip shows the advice and its dialog the evidence; nothing changes Runs on", { skip }, async () => {
  answer = ADVICE.pc;
  await open("Advised");
  await chip().waitFor();
  assert.match(await chip().innerText(), /Advice: this PC/);
  await chip().click();
  const d = page().locator(".dialog");
  await d.getByText("Run it on this PC").waitFor();
  const text = await d.innerText();
  assert.match(text, /No cell stops it on this PC or in Fabric\./);
  assert.match(text, /0\.42 CU hours of Fabric job compute \(measured\)/);
  assert.ok(text.includes(CAVEAT));
  assert.strictEqual(await d.getByRole("button", { name: "Open the proof" }).count(), 1);
  assert.strictEqual(await d.getByRole("button", { name: "See the measurement" }).count(), 1);
  assert.strictEqual(await d.getByRole("button", { name: "Prove it…" }).count(), 0);
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".dialog"), [], "axe on the advice dialog");
  await d.locator("button.outline", { hasText: "Close" }).click();
  assert.deepStrictEqual(sent("placement_advice").map((p) => p.name), ["Advised", "Advised"], "read on open, and again on click");
  const changes = app.calls.filter((c) => !["placement_advice", "save_notebook", "notebook_dependencies"].includes(c.method)
    && /set|save|compute|engine/.test(c.method));
  assert.deepStrictEqual(changes, [], "the advice never changes where it runs");
  assert.deepStrictEqual(app.errors, []);
});

test("not enough evidence offers Prove it… and the next step", { skip }, async () => {
  answer = ADVICE.unknown;
  await open("Unproved");
  await chip().waitFor();
  assert.match(await chip().innerText(), /Advice: not enough evidence/);
  await chip().click();
  const d = page().locator(".dialog");
  await d.getByText("Not enough evidence to choose").waitFor();
  assert.match(await d.innerText(), /Next: Prove the notebook to compare/);
  assert.strictEqual(await d.getByRole("button", { name: "Prove it…" }).count(), 1);
});

test("a notebook the engine can't advise on shows no chip", { skip }, async () => {
  answer = new Error("LookupError: no notebook");
  await open("Unsaved");
  await page().waitForFunction(() => state.notebook?.placement === null);
  assert.strictEqual(await chip().count(), 0);
  assert.deepStrictEqual(app.errors, []);
});
