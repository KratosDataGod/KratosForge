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
    engine: ["app_settings", "commercial_status", "commercial_view_as", "commercial_compare", "commercial_matrix",
      "commercial_licence_add", "commercial_licence_order", "commercial_licence_check", "commercial_licence_remove"],
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderEditionsTab === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });
beforeEach(() => { if (app) app.calls.length = 0; });

const box = () => page().locator(".editions-tab");
async function openTab() {
  await page().evaluate(() => { editionsView.target = null; editionsView.from = "community"; editionsView.to = "professional"; editionsView.licenseResult = null;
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
  await pick.focus();
  await page().keyboard.press("ArrowDown");  // the keyboard way: each step redraws the tab
  await box().getByText(/capabilities are in Academy Plus\./).waitFor();
  assert.strictEqual(await page().evaluate(() => document.activeElement.id), "editions-view-as", "focus stays on View as");
  await page().waitForFunction(() => /capabilities are in Academy Plus/.test(document.getElementById("announce").textContent));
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
  assert.match(await box().locator("#editions-planned").textContent(), /^Planned for Team once built, and not part of any edition yet: .*Shared team assets/);
  await box().getByLabel("From", { exact: true }).selectOption("enterprise");
  await box().getByText("Team adds nothing over Enterprise.").waitFor();
  assert.strictEqual(await page().evaluate(() => document.activeElement.id), "editions-from", "focus stays on From");
  await box().getByLabel("From", { exact: true }).selectOption("community");
  await box().getByLabel("to", { exact: true }).selectOption("academy_plus");
  await box().getByText(/Academy Plus: \$99 a year, proposed/).waitFor();
  assert.match(await box().textContent(), /Completion certificates\s*Experimental/);
  assert.match(await box().locator("#editions-planned").textContent(), /Planned for Academy Plus once built.*Coaching/i);
});


// License (WR-913 screen). The real engine trusts no issuer key yet, so every file is refused as not
// from KratosForge, and order numbers say the license service isn't set up. Nothing is kept.
const license = () => box().locator("#license-card");

test("License: a file the engine can't trust is refused in plain words, and nothing is kept", { skip: noAxe }, async () => {
  await openTab();
  assert.match(await license().textContent(), /Open a license file.*Use my order number/);
  const doc = JSON.stringify({ format: "kratosforge-licence@1", key_id: "kf-unknown", payload: "e30", signature: "AAAA" });
  await page().locator("#license-file").setInputFiles({ name: "license.json", mimeType: "application/json", buffer: Buffer.from(doc) });
  await license().getByText("This license wasn't issued by KratosForge").waitFor();
  const call = app.calls.find((c) => c.method === "commercial_licence_add");
  assert.ok(call && call.params.content === doc);
  assert.match(await license().textContent(), /Open a license file/, "still offers to add a license");
  assert.match(await box().textContent(), /No license needed/);
  assert.deepStrictEqual(await axeFindings(page(), "#license-card"), []);
  assert.deepStrictEqual(app.errors, []);
});

test("License: order numbers are checked and say the service isn't set up yet", { skip }, async () => {
  await openTab();
  await license().getByLabel("Order number").fill("12345");
  await license().getByRole("button", { name: "Get license" }).click();
  await license().getByText("That isn't an order number").waitFor();
  const input = license().getByLabel("Order number");
  assert.strictEqual(await input.getAttribute("aria-invalid"), "true");
  assert.strictEqual(await input.getAttribute("aria-describedby"), "license-msg");
  assert.strictEqual(await page().evaluate(() => document.activeElement.id), "license-order", "focus goes back to the order number");
  await license().getByLabel("Order number").fill("txn_" + "a".repeat(26));
  await license().getByRole("button", { name: "Get license" }).click();
  await license().getByText("Order numbers don't work yet").waitFor();
  assert.match(await license().textContent(), /Open the license file from your email instead/);
});

test("License: a kept license shows its details, a reconnect reminder, and plain Remove", { skip: noAxe }, async () => {
  await openTab();
  await page().evaluate(() => {
    const status = { licence_kept: true, licence_result: "ok", licence_order_ref: "txn_01hvcc93znj3mpqt1tenkjb04y",
      licence_checked: "2026-12-28T09:14:00+00:00",
      licence: { state: "grace", edition: "professional", kind: "individual", seats: 1, ends: "2027-12-27T00:00:00+00:00",
        perpetual: false, grace_ends: "2027-02-26T00:00:00+00:00", reconnect: true } };
    document.querySelector("#license-card").replaceWith(editionsLicenseCard(status, { professional: "Professional" }, () => {}));
  });
  const text = await license().textContent();
  assert.match(text, /Connect to the internet to renew your license check/);
  assert.match(text, /Order number.*txn_01hvcc93znj3mpqt1tenkjb04y/);
  assert.match(text, /Individual, 1 seat/);
  assert.match(text, /Works offline until.*Feb 26, 2027, with reminders/);
  await license().getByRole("button", { name: "Remove license" }).click();
  const dialog = page().getByRole("dialog");
  assert.match(await dialog.textContent(), /Remove this license\?.*KratosForge goes back to Community/);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  assert.ok(!/Open a license file/.test(text), "a kept license doesn't offer the add form");
  assert.deepStrictEqual(await axeFindings(page(), "#license-card"), []);
});
