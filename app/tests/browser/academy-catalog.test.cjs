// Academy > Path > Choose a certification (academy.js, ACP-07, board 11 of the program mockups) with the real
// engine: every pack is a card, DP-700 is your path, planned packs show their objectives and shared skills
// but can't be opened, and the panel has no serious axe findings.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const ENGINE = ["app_settings", "save_app_settings", "academy_catalog", "academy_readiness", "academy_certifications",
  "academy_certification", "profile_get", "learn_catalog"];

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

const card = (code) => page().locator(".academy-cert-card").filter({ has: page().locator("h3", { hasText: new RegExp(`^${code}$`) }) });

async function openPath() {
  await page().evaluate(() => { Object.assign(academyPage, { open: null, tab: "path", pack: "dp-700", planned: null }); go("academy"); });
  await page().locator(".academy-cert-card").first().waitFor();
}

test("Path starts with a card for every certification, DP-700 as your path and planned ones last", { skip }, async () => {
  await openPath();
  const heads = (await page().locator(".academy-cert-card h3").allTextContents()).map((t) => t.trim());
  assert.deepStrictEqual(heads, ["DP-700", "Databricks DE Associate", "DP-600", "DP-900", "PL-300"]);
  const first = await page().locator(".academy-cert-card").first().textContent();
  assert.match(first, /Your path/);
  assert.match(first, /of 49 objectives proved · 102 exercises · 574 questions/);
  assert.strictEqual(await page().locator(".academy-cert-card").first().locator("button").count(), 0, "your path has nothing to open");
  const dp600 = card("DP-600");
  assert.match(await dp600.textContent(), /Planned/);
  assert.match(await dp600.textContent(), /41 objectives listed\. No exercises yet\. 13 objectives share skills with DP-700\./);
  assert.match(await dp600.textContent(), /Fabric Analytics Engineer Associate · Active · Renew yearly, free online/);
  assert.strictEqual(await dp600.locator("button", { hasText: "Open" }).count(), 0, "a planned path can't be opened");
  assert.match(await card("DP-900").textContent(), /Doesn't expire/);
  assert.match(await page().locator(".academy-catalog-head").textContent(), /Checked against Microsoft Learn on 3 Dec 2026/);
  assert.ok(await page().locator(".academy-table").first().isVisible(), "DP-700's objectives still follow the cards");
});

test("See objectives opens the planned panel with domains, shared skills and the hours estimate", { skip }, async () => {
  await openPath();
  await card("DP-600").locator("button", { hasText: "See objectives" }).focus();
  await page().keyboard.press("Enter");
  await page().locator("#academy-planned-title").waitFor();
  await page().waitForFunction(() => document.activeElement?.id === "academy-planned-title");
  const panel = page().locator(".academy-planned");
  const text = await panel.textContent();
  assert.match(text, /DP-600: Implementing Analytics Solutions Using Microsoft Fabric/);
  assert.match(text, /This path is planned\. Its objectives are listed so you can see what's coming, but there's nothing to practice yet\. Skills it shares with DP-700 already count/);
  assert.match(text, /study guide as of 19 Oct 2026/);
  const rows = await panel.locator("tbody tr").evaluateAll((trs) => trs.map((tr) => tr.textContent.trim().replace(/\s+/g, " ")));
  assert.deepStrictEqual(rows, ["1 Maintain a data analytics solution25–30%11", "2 Prepare data45–50%18", "3 Implement and manage semantic models25–30%12"]);
  assert.match(text, /Shared with DP-700/);
  assert.match(text, /1\.1\.1 Implement workspace-level access controls ↔ DP-700 1\.3\.1/);
  assert.match(text, /See all 13/);
  assert.match(text, /About 60 to 120 hours/);
  await panel.locator("button", { hasText: "See all 41 objectives word for word" }).click();
  await page().locator(".academy-planned caption").first().waitFor();
  assert.strictEqual(await page().locator(".academy-planned table").count(), 4);
  assert.match(await page().locator(".academy-planned").textContent(), /Choose between Direct Lake on OneLake and Direct Lake on SQL analytics endpoint/);
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "academy-catalog.png"), fullPage: true });
  await page().locator(".academy-planned button", { hasText: "Close" }).click();
  await page().waitForFunction(() => !document.querySelector(".academy-planned"));
  assert.strictEqual(await page().evaluate(() => academyPage.pack), "dp-700", "a planned path never becomes yours");
});

test("Open on another live or draft pack switches the path below the cards", { skip }, async () => {
  await openPath();
  await card("Databricks DE Associate").locator("button", { hasText: "Open" }).click();
  await page().waitForFunction(() => academyPage.pack === "dbx-de-associate");
  await page().locator(".academy-cert-card.sel", { hasText: "Databricks DE Associate" }).waitFor();
  assert.match(await page().locator(".academy-path-title").textContent(), /Databricks DE Associate objectives/);
  await page().evaluate(() => { academyPage.pack = "dp-700"; });
});

test("The certification cards and the planned panel have no serious axe findings", { skip: noAxe }, async () => {
  await openPath();
  await card("DP-600").locator("button", { hasText: "See objectives" }).click();
  await page().locator("#academy-planned-title").waitFor();
  const found = await axeFindings(page(), ".academy-catalog");
  assert.deepStrictEqual(found, []);
});
