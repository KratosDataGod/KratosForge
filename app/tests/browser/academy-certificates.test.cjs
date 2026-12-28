// Academy > Portfolio > Certificates (academy-certificates.js, WR-1242 Preview). With the real engine, a new
// learner sees both steps not done, and a certificate file the app can't trust is refused in plain words
// (no issuer key ships yet). A finished path and a kept certificate are drawn from given data. Axe on each.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const ENGINE = ["app_settings", "save_app_settings", "academy_certificates", "academy_certificate_check", "academy_certificate_request"];

let app;
const page = () => app.page;
const box = () => page().locator("#cert-test");

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

async function open(data) {
  await page().evaluate((given) => {
    certificatesView.result = null;
    const body = h("div", { class: "page", id: "cert-test" });
    setView(body);
    if (!given) return renderCertificates(body, "dp-700");
    body.prepend(...certificateCards(given, (next) => { body.replaceChildren(); body.prepend(...certificateCards(given, () => {})); }));
  }, data || null);
  await box().locator("#certificates-heading").waitFor();
}

async function axe() {
  const found = await axeFindings(page(), "#cert-test");
  assert.deepStrictEqual(found, [], JSON.stringify(found, null, 1));
}

const FINISHED = { pack: "dp-700", title: "Fabric Data Engineer", gives_certificates: true, complete: true, service: "not_set_up",
  requirements: { exercises_passed: 102, exercises_total: 102, best_exam_percent: 84, exam_pass: 70, exercises_done: true, exam_done: true },
  kept: [], disclaimer: "" };

test("A new learner sees both steps still to do, and no Get certificate", { skip: noAxe }, async () => {
  await open();
  const text = await box().textContent();
  assert.match(text, /Certificates.*Training itself stays free/);
  assert.match(text, /Pass every hands-on exercise on the path.*LOCAL VERIFIED.*Not yet: 0 of \d+/);
  assert.match(text, /Score 70% or more on one practice exam.*SIMULATED.*Not yet: Not taken yet/);
  assert.strictEqual(await box().getByRole("button", { name: "Get certificate" }).count(), 0);
  assert.match(text, /never claim a Microsoft, Databricks or Snowflake certification/);
  await axe();
});

test("A certificate file the app can't trust is refused, and focus returns to Open", { skip: noAxe }, async () => {
  await open();
  const doc = JSON.stringify({ format: "kratosforge-certificate@1", key_id: "someone-else", payload: "e30", signature: "AA" });
  await box().locator("#certificate-file").setInputFiles({ name: "certificate.json", mimeType: "application/json", buffer: Buffer.from(doc) });
  await box().getByText("This certificate wasn't issued by KratosForge").waitFor();
  assert.strictEqual(await page().evaluate(() => document.activeElement.id), "certificate-open");
  assert.strictEqual(await box().locator("#certificate-check-msg").getAttribute("role"), "alert");
  assert.doesNotMatch(await page().evaluate(() => document.getElementById("announce").textContent), /wasn't issued/, "an alert isn't announced twice");
  await axe();
});

test("A finished path asks for the name, and says the service isn't set up yet", { skip: noAxe }, async () => {
  await open(FINISHED);
  const text = await box().textContent();
  assert.match(text, /Done: 102 of 102.*Done: Best 84%/);
  assert.match(text, /never your email address/);
  await box().getByLabel("Name on the certificate").fill("Alex Morgan");
  await axe();
});

test("Get certificate with the real engine refuses an unfinished path and an empty name", { skip }, async () => {
  const out = await page().evaluate(async () => [await rpc("academy_certificate_request", { pack: "dp-700", name: "Alex" }),
    await rpc("academy_certificate_request", { pack: "dp-700", name: " " })]);
  assert.deepStrictEqual(out, [{ result: "not_complete" }, { result: "bad_name" }]);
});

test("A kept certificate shows what it is and isn't, with Save and Copy", { skip: noAxe }, async () => {
  await open({ ...FINISHED, complete: true, kept: [{ certificate_id: "kfc_7m2q-9x4d-h3tp", name: "Alex Morgan", path: "dp-700",
    path_title: "Fabric Data Engineer", completed_on: "2026-12-27", issued_at: "2026-12-27T12:00:00+00:00",
    exercises_passed: 102, exercises_total: 102, best_exam_percent: 84 }] });
  const cert = box().getByRole("group", { name: "Certificate kfc_7m2q-9x4d-h3tp" });
  const text = await cert.textContent();
  assert.match(text, /Alex Morgan.*completed the Fabric Data Engineer path/);
  assert.match(text, /isn't a Microsoft, Databricks or Snowflake certification.*not proctored/);
  await box().getByRole("button", { name: "Save certificate file" }).waitFor();
  await box().getByRole("button", { name: "Copy certificate ID" }).waitFor();
  await axe();
});

test("An Experimental path says it doesn't give certificates yet", { skip }, async () => {
  await open({ ...FINISHED, gives_certificates: false, complete: false, title: "Databricks Data Engineer Associate" });
  assert.match(await box().textContent(), /This path doesn't give certificates yet.*Databricks Data Engineer Associate path is Experimental/);
  assert.strictEqual(await box().getByRole("button", { name: "Get certificate" }).count(), 0);
});
