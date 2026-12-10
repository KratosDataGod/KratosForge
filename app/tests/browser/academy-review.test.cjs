// Academy > Assessments > Review (academy-review.js, ACP-07 WR-758, board 10 of the program mockups) with the real
// engine: questions due today from a review history on this PC, Not sure and Sure, Check, the explanation, the
// keyboard, Done for today with the boxes and Recognized or did it, and no serious axe findings.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const ENGINE = ["app_settings", "save_app_settings", "academy_catalog", "academy_readiness", "academy_review", "academy_review_answer",
  "academy_exam_home", "profile_get", "learn_catalog"];

let app;
const page = () => app.page;
const day = (n = 0) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toLocaleDateString("en-CA"); };

// Three questions due today: two single answer (keys c and d) and one multiple answer (keys c, d, e).
function seed() {
  const items = {};
  for (const [q, box] of [["1.1.1-q1", 1], ["1.1.1-q2", 2], ["1.1.1-q3", 2]]) {   // due order: box 1 first, then by id
    items[`dp-700/${q}`] = { kind: "question", objective: "dp-700:1.1.1", box, due: day(),
      answers: [{ day: day(-3), correct: true, confidence: "unsure", counted: true }] };
  }
  const dir = path.join(app.engineHome, "FabricDesktop", "academy");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "review.json"), JSON.stringify({ schema: "kratosforge/academy-review@1", items, imported: [] }));
}

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

async function openReview() {
  await page().evaluate(() => { Object.assign(academyPage, { open: null, tab: "assessments", pack: "dp-700" }); academyReviewUi.open = false; go("academy"); });
  await page().locator(".page.academy .head-actions .tool", { hasText: "Spaced review" }).click();
  await page().locator(".academy-review h2").waitFor();
}

test("with nothing in review, the page says how questions come in", { skip }, async () => {
  await openReview();
  assert.strictEqual(await page().locator(".academy-review h2").textContent(), "Nothing to review yet");
  assert.match(await page().locator(".academy-review").textContent(), /come back here a day later/);
  await page().locator(".academy-review .tool", { hasText: "Back to Assessments" }).click();
  await page().waitForFunction(() => !academyReviewUi.open);
});

test("a due question: choose, say how sure, check, see why, and go on", { skip }, async () => {
  seed();
  await openReview();
  assert.match(await page().locator(".academy-review-head h2").textContent(), /^Review · 1 of 3$/);
  assert.match(await page().locator(".academy-review").textContent(), /Seen 1 time · last 3 days ago/);
  assert.deepStrictEqual((await page().locator(".academy-review-conf button").allTextContents()).map((t) => t.trim()),
    ["Not sureRight keeps the same gap", "SureRight moves it to a longer gap"]);
  await page().locator(".academy-review-opt", { hasText: "starter pool" }).click();
  await page().locator(".academy-review .tool", { hasText: "Check" }).click();
  await page().locator(".academy-review-live .academy-review-notice").waitFor();
  assert.strictEqual(await page().locator(".academy-review-live").textContent(), "Right. You said not sure, so this comes back in 1 day instead of 3.");
  assert.match(await page().locator(".academy-review li.right").textContent(), /starter pool.*right answer/);
  assert.ok(await page().locator(".academy-review .academy-note a").count(), "the source page opens in the browser");
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "academy-review.png"), fullPage: true });
  await page().locator(".academy-review .tool", { hasText: "Next" }).click();
  assert.match(await page().locator(".academy-review-head h2").textContent(), /^Review · 2 of 3$/);
});

test("the keyboard answers: a number picks, S says sure and Enter checks; a wrong answer comes back tomorrow", { skip }, async () => {
  await page().locator(".academy-review").focus();
  await page().keyboard.press("1");
  await page().waitForFunction(() => document.querySelector(".academy-review-opt input")?.checked && document.activeElement?.classList.contains("academy-review"));
  await page().keyboard.press("s");
  await page().waitForFunction(() => /^Sure/.test(document.querySelector(".academy-review-conf button[aria-pressed=true]")?.textContent || "")
    && document.activeElement?.classList.contains("academy-review"));
  await page().keyboard.press("Enter");
  await page().locator(".academy-review-live .academy-review-notice").waitFor();
  assert.strictEqual(await page().locator(".academy-review-live").textContent(), "Not quite. This comes back tomorrow.");
  await page().keyboard.press("Enter");
  await page().locator(".academy-review-head h2", { hasText: "3 of 3" }).waitFor();
});

test("a multiple answer question asks for its number of answers; Done for today shows the boxes", { skip }, async () => {
  assert.match(await page().locator(".academy-review").textContent(), /Choose 3\./);
  for (const t of ["Dynamic executor allocation", "Autoscale with a minimum", "The node size"]) {
    await page().locator(".academy-review-opt", { hasText: t }).click();
  }
  await page().locator(".academy-review-conf button", { hasText: /^Sure/ }).click();
  await page().locator(".academy-review .tool", { hasText: "Check" }).click();
  await page().locator(".academy-review-live .academy-review-notice").waitFor();
  await page().locator(".academy-review .tool", { hasText: "Next" }).click();
  await page().locator("#academy-review-done").waitFor();
  assert.strictEqual(await page().locator("#academy-review-done").textContent(), "Done for today");
  assert.deepStrictEqual(await page().locator(".academy-review-boxes b").allTextContents(), ["2", "0", "1", "0", "0"]);
  assert.match(await page().locator(".academy-review").textContent(), /"Recognized" counts questions answered right, and "Did it" counts exercises passed again\./);
  assert.match(await page().locator(".academy-review tbody").textContent(), /1\.1\.1 Configure Spark workspace settings1 of 3—/);
});

test("the review question has no serious axe findings", { skip: noAxe }, async () => {
  seed();
  await openReview();
  assert.deepStrictEqual(await axeFindings(page(), "#view"), []);
});
