// Academy > Practice > Datasets (academy-datasets.js, ACP-07 WR-759, board 12 of the program mockups) with the real
// engine: the form, making retail small seed 7 with the mockup's counts, problems hidden then shown, a custom size
// refused before anything is sent, and no serious axe findings.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const ENGINE = ["app_settings", "save_app_settings", "academy_catalog", "academy_readiness", "academy_datasets", "academy_dataset_make",
  "profile_get", "learn_catalog"];

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

async function openDatasets() {
  await page().evaluate(() => { Object.assign(academyPage, { open: null, tab: "practice", pack: "dp-700" }); academyDataUi.open = false; go("academy"); });
  await page().locator(".academy-body .tool", { hasText: "Make a practice dataset" }).click();
  await page().locator("#academy-data-make").waitFor();
}

test("Practice opens the dataset form with ten industries and no dataset yet", { skip }, async () => {
  await openDatasets();
  const opts = await page().locator("#academy-data-industry option").allTextContents();
  assert.strictEqual(opts.length, 10);
  assert.ok(opts.includes("Retail: customers, products, sales"));
  assert.ok(opts.includes("Education: students, courses, enrollments"));
  assert.deepStrictEqual((await page().locator(".academy-data-form .academy-data-seg button").allTextContents()).map((t) => t.trim()),
    ["Small · 1,000 sales", "Medium · 100,000", "Large · 2,000,000", "Custom"]);
  assert.match(await page().locator(".academy-body").textContent(), /No dataset yet/);
});

test("making retail small with seed 7 shows its tables and the planted problems, hidden first", { skip }, async () => {
  await openDatasets();
  await page().locator(".academy-data-form .tool", { hasText: "Make the dataset" }).click();
  await page().locator("#academy-data-title").waitFor();
  assert.strictEqual(await page().locator("#academy-data-title").textContent(), "retail · small · seed 7");
  const rows = await page().locator(".academy-data-made table").first().locator("tbody tr").evaluateAll((trs) => trs.map((tr) => tr.textContent.trim()));
  assert.deepStrictEqual(rows, ["retail.transactions (sales)1,010", "retail.parties (customers, with history)64", "retail.items (products)20", "retail.fx_rates1,460"]);
  const problems = page().locator(".academy-data-made table").nth(1);
  assert.match(await problems.textContent(), /Duplicated sales10/);
  assert.match(await problems.textContent(), /Sales for customers who don't exist5/);
  assert.strictEqual(await problems.locator("th[scope=col]").count(), 2, "where they are starts hidden");
  await page().locator(".academy-data-made .academy-data-seg button", { hasText: "Shown" }).click();
  await page().locator(".academy-data-made table th[scope=col]", { hasText: "Where and how to find it" }).waitFor();
  assert.match(await page().locator(".academy-data-made").textContent(), /txn_id is meant to be unique/);
  assert.match(await page().locator(".academy-data-made").textContent(), /Emails and tax IDs look personal but are made up/);
  assert.match(await page().locator(".academy-data-where code").textContent(), /practice\.duckdb$/);
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "academy-datasets.png"), fullPage: true });
});

test("a custom size out of range and a bad seed are refused before anything is sent", { skip }, async () => {
  await openDatasets();
  await page().locator(".academy-data-form .academy-data-seg button", { hasText: "Custom" }).click();
  await page().locator("#academy-data-custom").fill("50");
  await page().locator(".academy-data-form .tool", { hasText: "Make the dataset" }).click();
  assert.strictEqual(await page().locator(".academy-data-err").textContent(), "A custom size is a whole number from 100 to 20,000,000.");
  await page().locator("#academy-data-seed").fill("-1");
  await page().locator(".academy-data-form .tool", { hasText: "Make the dataset" }).click();
  assert.strictEqual(await page().locator(".academy-data-err").textContent(), "The seed is a whole number from 0 to 2,147,483,647.");
  await page().evaluate(() => Object.assign(academyDataUi, { scale: "S", seed: 7 }));
});

test("the datasets page has no serious axe findings", { skip: noAxe }, async () => {
  await openDatasets();
  await page().locator("#academy-data-title").waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#view"), []);
});
