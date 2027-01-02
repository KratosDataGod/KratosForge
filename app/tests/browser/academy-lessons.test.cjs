// Learn lessons on Academy (academy.js and learn.js, WR-762, board 16 of the program mockups) with the real
// engine: Path's objective rows list the lessons that teach them, an exercise lists its Read first lessons, and
// a lesson opened from either shows where it came from, the next lesson of the list and a way back.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const ENGINE = ["app_settings", "save_app_settings", "academy_catalog", "academy_readiness", "academy_certifications",
  "academy_certification", "academy_exercise", "profile_get", "learn_catalog", "learn_module"];

let app;
const page = () => app.page;
const row = (id) => page().locator(".academy-table tbody tr").filter({ has: page().locator("td:first-child", { hasText: new RegExp(`^${id.replace(/\./g, "\\.")}$`) }) });

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [], academy_start: () => ({}) } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

async function openPath() {
  await page().evaluate(() => {
    Object.assign(academyPage, { open: null, tab: "path", pack: "dp-700", planned: null, left: false, open2: { 2: true } });
    go("academy");
  });
  await row("2.1.1").waitFor();
}

test("Path's objective rows list the lessons that teach them", { skip }, async () => {
  await openPath();
  const heads = await page().locator(".academy-table").first().locator("thead th").allTextContents();
  assert.deepStrictEqual(heads, ["ID", "Objective", "Best evidence", "Status", "Lessons", "Exercises"]);
  const cell = row("2.1.1").locator("td").nth(3);
  assert.deepStrictEqual(await cell.locator("a").allTextContents(),
    ["LM-12 Incremental loads: a watermark that misses nothing", "LM-21 Loads that are safe to run again"]);
  assert.match(await cell.textContent(), /20 min/);
  assert.match(await row("2.1.2").locator("td").nth(3).textContent(), /LAB-03 Build a star schema for a report Lab · 30 min/);
  assert.strictEqual((await row("2.1.3").locator("td").nth(3).textContent()).trim(), "None yet");
  assert.match(await page().locator(".academy-body").textContent(),
    /Lessons teach the skill\. They're practice, so finishing one doesn't count as evidence for the objective\. Passing an exercise does\./);
});

test("A lesson opened from Path shows the objective, the next lesson and a way back", { skip }, async () => {
  await openPath();
  await row("2.1.1").locator("a", { hasText: "LM-12" }).focus();
  await page().keyboard.press("Enter");
  await page().locator(".learn-module h1").waitFor();
  await page().waitForFunction(() => document.activeElement === document.querySelector(".learn-module h1"));
  assert.match(await page().locator(".learn-module .academy-crumb").textContent(), /^Academy · DP-700 · 2\.1\.1 \/ LM-12$/);
  assert.match(await page().locator(".learn-module .sub").textContent(), /Teaches DP-700 objective 2\.1\.1$/);
  const next = page().locator(".learn-module .head-actions button", { hasText: "Next:" });
  assert.strictEqual(await next.textContent(), "Next: LM-21 Loads that are safe to run again");
  await next.focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => /^LM-21 /.test(document.querySelector(".learn-module h1")?.textContent || "")
    && document.activeElement === document.querySelector(".learn-module h1"));   // the new lesson's heading is announced
  assert.strictEqual(await page().locator(".learn-module .head-actions button", { hasText: "Next:" }).count(), 0, "the last one has no next");
  await page().locator(".learn-module .head-actions button", { hasText: "Back to 2.1.1 on Path" }).focus();
  await page().keyboard.press("Enter");
  await row("2.1.1").waitFor();
  await page().waitForFunction(() => document.activeElement?.dataset.lesson === "2.1.1/LM-12");   // back on the link it left from
  assert.deepStrictEqual(await page().evaluate(() => [state.view, academyPage.tab, academyPage.pack, learnPage.from]), ["academy", "path", "dp-700", null]);
});

test("A lesson opened from Learn itself looks as it always did", { skip }, async () => {
  await page().evaluate(() => learnOpen("LM-12"));
  await page().locator(".learn-module h1").waitFor();
  assert.strictEqual(await page().locator(".learn-module .academy-crumb").count(), 0);
  assert.strictEqual(await page().locator(".learn-module .head-actions button", { hasText: "Leave" }).count(), 1);
  assert.doesNotMatch(await page().locator(".learn-module .sub").textContent(), /Teaches/);
});

test("An exercise lists its Read first lessons, and the lesson leads back to it", { skip }, async () => {
  await page().evaluate(() => { Object.assign(academyPage, { pack: "dp-700", tab: "path" }); academyOpen("E22"); });
  const box = page().locator(".academy-read-first");
  await box.waitFor();
  assert.match(await box.locator("b").textContent(), /^New to this\? Read first$/);
  assert.deepStrictEqual(await box.locator("a").allTextContents(),
    ["LM-11 MERGE: update, insert and delete in one step", "LM-21 Loads that are safe to run again"]);
  await box.locator("a", { hasText: "LM-21" }).click();
  await page().locator(".learn-module h1").waitFor();
  assert.match(await page().locator(".learn-module .academy-crumb").textContent(), /^Academy · DP-700 · E22 \/ LM-21$/);
  await page().locator(".learn-module .academy-crumb a").focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => /^E22 /.test(document.querySelector(".academy-exercise h1")?.textContent || ""));
  await page().waitForFunction(() => document.activeElement?.dataset.lesson === "E22/LM-21");
  assert.strictEqual(await page().locator(".academy-read-first a", { hasText: "LM-21" }).count(), 1);
});

test("Path's lessons column has no serious axe findings", { skip: noAxe }, async () => {
  await openPath();
  assert.deepStrictEqual(await axeFindings(page(), ".academy-domain-card"), []);
});
