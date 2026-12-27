// WR-1187 (Chris's tap, 12-27): a new install starts with preview features hidden; core steps stay, tagged
// Preview; an install that started before keeps showing them; Getting started offers Show them. Settings are
// read and saved by the real engine (see harness.cjs for how to run it).
const { test } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const ENGINE = ["app_settings", "save_app_settings"];

const rail = (page) => page.$$eval(".rail-item", (els) => els.map((e) => e.textContent.trim()));
const started = (page) => page.waitForFunction(() => state.view === "home" && !!state.settings && !!document.querySelector(".get-started"),
  null, { timeout: 30000 });

test("a new install saves preview features off, keeps the core steps and offers Show them", { skip }, async () => {
  const app = await openApp({ engine: ENGINE, storage: { "fd.whatsnew.seen": "" }, mocks: { list_notebooks: () => [] } });
  try {
    const { page } = app;
    await started(page);
    await page.waitForFunction(() => state.settings.show_preview.value === false);
    assert.strictEqual(await page.evaluate(() => state.settings.show_preview.source), "user", "saved, so it lasts");
    const shown = await rail(page);
    assert.ok(shown.includes("Academy"), "Academy stays");
    for (const hidden of ["Optimize", "Platform", "Source control"]) assert.ok(!shown.includes(hidden), `${hidden} is hidden`);
    // The core steps stay, each tagged Preview.
    for (const id of ["prove", "wizard", "warehouse", "environments", "academy"]) {
      assert.ok(await page.evaluate((i) => PREVIEW_ALWAYS_SHOWN.includes(i) && navShown("academy"), id), id);
    }
    // Getting started doesn't offer tiles for the pages that are now hidden.
    const tileTitles = await page.$$eval(".get-started .gs-tile b", (els) => els.map((e) => e.textContent));
    assert.deepStrictEqual(tileTitles, ["Run a notebook on this PC", "Bring your notebooks", "Explore OneLake", "Build medallion tables"]);
    const lessons = page.locator(".get-started button", { hasText: "Try the lessons in Academy" });
    assert.strictEqual(await lessons.locator(".preview-tag").count(), 1);
    await page.evaluate(() => go("create"));
    const template = page.locator(".page", { hasText: "Notebook from a template" }).locator(".preview-tag");
    assert.ok(await template.count() >= 1, "Create keeps Notebook from a template, tagged");
    await page.evaluate(() => go("home"));
    await started(page);
    const note = page.locator(".get-started .gs-previews");
    assert.strictEqual((await note.textContent()).trim(), "Preview features are hidden.Show them");
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "new-install-preview-hidden.png") });
    await note.getByRole("button", { name: "Show them" }).click();
    await page.waitForFunction(() => previewShown() && !document.querySelector(".get-started .gs-previews"));
    assert.ok((await rail(page)).includes("Optimize"));
    assert.strictEqual(await page.locator(".get-started .gs-tile").count(), 6);
    assert.deepStrictEqual(app.errors, []);
  } finally { await app.close(); }
});

test("an install that started before keeps showing preview features and is never asked", { skip }, async () => {
  const app = await openApp({ engine: ENGINE, mocks: { list_notebooks: () => [] } });  // the harness's fd.whatsnew.seen
  try {
    const { page } = app;
    await started(page);
    assert.deepStrictEqual(await page.evaluate(() => state.settings.show_preview), { value: true, source: "default" });
    assert.ok(!app.calls.some((c) => c.method === "save_app_settings"));
    assert.strictEqual(await page.locator(".get-started .gs-previews").count(), 0);
  } finally { await app.close(); }
});

test("a new install leaves a value set in Settings or by policy alone", { skip }, async () => {
  for (const show_preview of [{ value: true, source: "user" }, { value: false, source: "policy" }]) {
    const app = await openApp({ storage: { "fd.whatsnew.seen": "" },
      mocks: { list_notebooks: () => [], app_settings: () => ({ show_preview }), save_app_settings: () => { throw new Error("saved"); } } });
    try {
      const { page } = app;
      await started(page);
      assert.ok(!app.calls.some((c) => c.method === "save_app_settings"), show_preview.source);
      // Policy decides, so Getting started offers nothing it can't do.
      assert.strictEqual(await page.locator(".get-started .gs-previews").count(), 0, show_preview.source);
    } finally { await app.close(); }
  }
});
