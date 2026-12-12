// Settings > Editions (editions.js, WR-906/907), against the real engine's read-only commercial calls:
// My KratosForge shows Community and Community Preview; View as switches between every edition and
// plan and says it changes nothing; Compare lists what an edition adds; the owner's matrix is absent
// outside development builds. Nothing here writes or grants anything.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings", "commercial_status", "commercial_view_as", "commercial_compare", "commercial_matrix"],
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderEditionsTab === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });
beforeEach(() => { if (app) app.calls.length = 0; });

const box = () => page().locator(".editions-tab");
async function openTab() {
  await page().evaluate(() => { editionsView.target = null; editionsView.from = "community"; editionsView.to = "professional";
    go("home"); state.settingsTab = "editions"; go("settings"); });
  await box().getByRole("heading", { name: "Compare editions" }).waitFor({ timeout: 15000 });
}

test("My KratosForge shows Community in Community Preview, with no licence needed", { skip: noAxe }, async () => {
  await openTab();
  assert.match(await page().locator('.page.settings [role="tab"][aria-selected="true"]').textContent(), /^Editions/);
  const text = await box().textContent();
  assert.match(text, /My KratosForge.*Preview/);
  assert.match(text, /Edition.*Community.*Community Preview/);
  assert.match(text, /No license needed.*never changes your Fabric, Databricks or Snowflake permissions/);
  assert.match(text, /\d+ capabilities are in your edition\. \d+ more are open to you during Community Preview\./);
  assert.ok(!/Edition matrix/.test(text), "the owner's matrix is for development builds only");
  assert.deepStrictEqual(await axeFindings(page(), "#view .editions-tab"), []);
  assert.deepStrictEqual(app.errors, []);
});

test("View as switches between editions and plans and changes nothing", { skip }, async () => {
  await openTab();
  const pick = box().getByLabel("Edition or plan");
  const options = await pick.locator("option").allTextContents();
  for (const name of ["Community", "Academy Plus", "Professional", "Team", "Enterprise", "Founding Professional", "Professional trial"]) {
    assert.ok(options.includes(name), options.join("|"));
  }
  assert.match(await box().textContent(), /It changes nothing you can use\. \d+ of \d+ capabilities are in Community\./);
  await pick.selectOption("enterprise");
  await box().getByText(/capabilities are in Enterprise\./).waitFor();
  const call = app.calls.find((c) => c.method === "commercial_view_as" && c.params.target === "enterprise");
  assert.ok(call);
  await pick.selectOption("founding_professional");
  await box().getByText(/Includes Founding Forger membership\./).waitFor();
  // Still Community: View as never changes the edition shown in My KratosForge.
  assert.match(await box().textContent(), /Edition.*Community.*Community Preview/);
  const writes = app.calls.filter((c) => /^(save|set)_|_(save|set|switch)$/.test(c.method)).map((c) => c.method);
  assert.deepStrictEqual(writes, []);
});

test("Compare lists what an edition adds over another, with proposed prices", { skip }, async () => {
  await openTab();
  assert.match(await box().textContent(), /Community: Free\. Professional: \$299 a year, proposed\. Learning is free in every edition\./);
  assert.match(await box().textContent(), /Notebook debugger/);
  await box().getByLabel("to", { exact: true }).selectOption("team");
  await box().getByText(/Team: \$2,499 a year, proposed/).waitFor();
  assert.match(await box().textContent(), /Central savings tracking/);
  await box().getByLabel("From", { exact: true }).selectOption("enterprise");
  await box().getByText("Team adds nothing over Enterprise.").waitFor();
});
