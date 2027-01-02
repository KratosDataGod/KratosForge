// Academy > Home > Study plan (academy-plan.js, ACP-07 WR-757, board 9 of the program mockups) with the real
// engine: make a plan to a date, see it doesn't fit and use the suggested hours, move between weeks, plan by a
// template, remove it, and no serious axe findings.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const ENGINE = ["app_settings", "save_app_settings", "academy_catalog", "academy_readiness", "academy_plan", "academy_plan_make",
  "academy_plan_remove", "profile_get", "learn_catalog", "academy_exam_home"];

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toLocaleDateString("en-CA"); };

async function openPlan() {
  await page().evaluate(() => { Object.assign(academyPage, { open: null, tab: "home", pack: "dp-700" }); academyPlanUi.open = false; go("academy"); });
  await page().locator(".academy-next .tool", { hasText: "Open the study plan" }).click();
  await page().locator("#academy-plan-make").waitFor();
}

test("Home's Study plan opens the setup with no plan yet, and Home in the breadcrumb goes back", { skip }, async () => {
  await openPlan();
  assert.strictEqual(await page().locator("#academy-plan-make").textContent(), "Make a study plan");
  assert.deepStrictEqual((await page().locator(".academy-seg button").allTextContents()).map((t) => t.trim()),
    ["To a date", "7 days", "14 days", "30 days", "60 days", "90 days", "At my own pace"]);
  assert.match(await page().locator(".academy-plan-form").textContent(), /You can change it any time\. Nothing is sent anywhere\./);
  assert.match(await page().locator(".academy-body").textContent(), /it is not a prediction of passing the exam/);
  assert.strictEqual(await page().locator(".academy-plan").count(), 0);
  await page().locator(".academy-plan-crumb button", { hasText: "Home" }).click();
  await page().locator(".academy-next h2").waitFor();
});

test("a plan to a date that doesn't fit says so, lists what's left and Use fits it", { skip }, async () => {
  await openPlan();
  await page().locator("#academy-plan-date").fill(inDays(49));
  await page().locator("#academy-plan-hours").fill("6");
  await page().locator(".academy-plan-form .tool", { hasText: "Make the plan" }).click();
  await page().locator(".academy-plan").waitFor();
  const warn = await page().locator(".academy-notice.warn").textContent();
  assert.match(warn, /^At 6 h a week, \d+ activities \(about .+\) don't fit before \d+ \w{3}\. About [\d.]+ h a week would fit everything\./);
  assert.strictEqual(await page().locator(".academy-weeks button").count(), 7);
  assert.match(await page().locator(".academy-weeks button").first().textContent(), /^Week 1/);
  assert.match(await page().locator(".academy-plan-week").textContent(), /^Week 1 · .+ of study, .+ of review$/);
  assert.ok(await page().locator(".academy-plan > .academy-plan-items li").count() <= 6);
  assert.match(await page().locator(".academy-plan > .academy-plan-items li").first().textContent(), /^E\d+ .+ · \d\.\d\.\d+ · (Guided|Challenge|Troubleshooting)/);
  await page().locator(".academy-notice .tool", { hasText: "See what doesn't fit" }).click();
  await page().locator(".academy-plan-left li").first().waitFor();
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "academy-plan.png"), fullPage: true });
  await page().locator(".academy-weeks button", { hasText: "Week 3" }).focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.activeElement?.dataset.week === "3" && document.activeElement.getAttribute("aria-pressed") === "true");
  assert.match(await page().locator(".academy-plan-week").textContent(), /^Week 3 /);
  await page().locator(".academy-notice .tool", { hasText: /^Use / }).click();
  await page().locator(".academy-notice.ok").waitFor();
  assert.match(await page().locator(".academy-notice.ok").textContent(), /^Everything fits, with \d+ activities and a practice exam in the last week\.$/);
  assert.match(await page().locator(".academy-weeks button").last().textContent(), /exam/);
  assert.strictEqual(await page().locator("#academy-plan-make").textContent(), "Change the study plan");
  // Plan again from today keeps the exam date (sent as exam_date) rather than falling back to a template.
  await page().locator(".academy-plan-links button", { hasText: "Plan again from today" }).click();
  await page().locator(".toast", { hasText: "Planned again from today" }).waitFor();
  assert.strictEqual(await page().evaluate(() => rpc("academy_plan", { pack_id: "dp-700" }).then((r) => r.plan.settings.target)), inDays(49));
  assert.strictEqual(await page().locator(".academy-weeks button").count(), 7);
});

test("the plan is kept: leaving and coming back shows it, and a template plans by days", { skip }, async () => {
  await page().locator(".academy-plan-crumb button", { hasText: "Home" }).click();
  await openPlan();
  await page().locator(".academy-plan").waitFor();
  await page().locator(".academy-seg button", { hasText: "14 days" }).click();
  assert.strictEqual(await page().locator("#academy-plan-date").count(), 0);
  await page().locator(".academy-plan-form .tool", { hasText: "Plan again" }).click();
  await page().waitForFunction(() => document.querySelectorAll(".academy-weeks button").length === 2);
});

test("a date in the past is refused before anything is sent", { skip }, async () => {
  await openPlan();
  await page().locator(".academy-seg button", { hasText: "To a date" }).click();
  await page().locator("#academy-plan-date").fill(inDays(-3));
  await page().locator(".academy-plan-form .tool", { hasText: "Plan again" }).click();
  assert.strictEqual(await page().locator(".academy-plan-err").textContent(), "Choose a date after today.");
  await page().locator("#academy-plan-hours").fill("0");
  await page().locator(".academy-plan-form .tool", { hasText: "Plan again" }).click();
  assert.strictEqual(await page().locator(".academy-plan-err").textContent(), "Enter 0.5 to 80 hours a week.");
});

test("the study plan has no serious axe findings", { skip: noAxe }, async () => {
  await openPlan();
  await page().locator(".academy-plan").waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#view"), []);
});

test("Remove the plan asks first, then the page is back to Make a study plan", { skip }, async () => {
  await openPlan();
  await page().locator(".academy-plan-links button", { hasText: "Remove the plan" }).click();
  await page().locator(".tool.danger-solid", { hasText: "Remove plan" }).click();
  await page().waitForFunction(() => !document.querySelector(".academy-plan"));
  assert.strictEqual(await page().locator("#academy-plan-make").textContent(), "Make a study plan");
});
