// Academy's certification picker in the page header (academy.js, WR-761, board 17 of the program mockups)
// with the real engine: it's on every tab, lists the packs a learner can open and the planned ones under
// "Coming soon" as options that can't be chosen, switches the certification from any tab, and has no serious
// axe findings.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const ENGINE = ["app_settings", "save_app_settings", "academy_catalog", "academy_readiness", "academy_certifications",
  "academy_certification", "profile_get", "learn_catalog", "academy_exam_home"];

let app;
const page = () => app.page;
const picker = () => page().locator(".page-head .academy-picker select");

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

async function openTab(tab) {
  await page().evaluate((t) => { Object.assign(academyPage, { open: null, tab: t, pack: "dp-700", planned: null }); go("academy"); }, tab);
  await picker().waitFor();
}

test("The picker is in the header on every tab and names the certification", { skip }, async () => {
  for (const tab of ["home", "path", "practice", "readiness", "portfolio"]) {
    await openTab(tab);
    assert.strictEqual(await picker().count(), 1, tab);
    assert.strictEqual(await picker().inputValue(), "dp-700", tab);
    assert.strictEqual(await page().locator(".page-head .academy-picker").getAttribute("class"), "academy-picker");
  }
  assert.match(await page().locator(".page-head .academy-picker > span").textContent(), /^Certification$/);
  assert.strictEqual(await page().locator(".page-head .academy-picker select option:checked").textContent(),
    "DP-700: Implementing Data Engineering Solutions Using Microsoft Fabric");
});

test("Planned certifications are listed under Coming soon and can't be chosen", { skip }, async () => {
  await openTab("home");
  const open = await picker().locator(":scope > option").evaluateAll((os) => os.map((o) => [o.value, o.textContent, o.disabled]));
  assert.deepStrictEqual(open, [["dbx-de-associate", "Databricks Certified Data Engineer Associate", false],
    ["dp-700", "DP-700: Implementing Data Engineering Solutions Using Microsoft Fabric", false]]);
  assert.strictEqual(await picker().locator("optgroup").getAttribute("label"), "Coming soon");
  const coming = await picker().locator("optgroup option").evaluateAll((os) => os.map((o) => [o.value, o.textContent, o.disabled]));
  assert.deepStrictEqual(coming, [["dp-600", "DP-600: Implementing Analytics Solutions Using Microsoft Fabric (coming)", true],
    ["dp-900", "DP-900: Microsoft Azure Data Fundamentals (coming)", true],
    ["pl-300", "PL-300: Microsoft Power BI Data Analyst (coming)", true]]);
  // Forced past the disabled flag, as a script could (Playwright itself refuses disabled options): still refused.
  await picker().evaluate((sel) => { sel.value = "dp-600"; sel.dispatchEvent(new Event("change", { bubbles: true })); });
  await page().waitForFunction(() => document.querySelector(".page-head .academy-picker select").value === "dp-700");
  assert.strictEqual(await page().evaluate(() => academyPage.pack), "dp-700", "a planned certification never opens");
});

test("Choosing a certification from any tab switches the whole page to it", { skip }, async () => {
  await openTab("readiness");
  await picker().selectOption("dbx-de-associate");
  await page().waitForFunction(() => academyPage.pack === "dbx-de-associate");
  await picker().waitFor();
  // The page redraws; focus comes back to the new picker, so the next arrow key moves on from here.
  await page().waitForFunction(() => document.activeElement === document.querySelector(".page-head .academy-picker select"));
  assert.strictEqual(await picker().inputValue(), "dbx-de-associate");
  assert.strictEqual(await page().evaluate(() => academyPage.tab), "readiness", "the tab stays where it was");
  assert.strictEqual(await page().evaluate(() => localStorage.getItem("academy.pack")), "dbx-de-associate");
  await page().evaluate(() => localStorage.removeItem("academy.pack"));
});

test("The header with its picker has no serious axe findings", { skip: noAxe }, async () => {
  await openTab("home");
  assert.deepStrictEqual(await axeFindings(page(), ".page-head"), []);
});
