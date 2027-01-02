// Settings > Appearance > Layout (features.js applyAppearance), against the real engine's settings:
// explanations beside the page or on request from the title bar, and comfortable or compact spacing. Nothing carries a
// Preview mark any more (WR-1375), so there is no Preview marks choice. Each choice is kept for the next start; nothing is removed.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, SETTINGS_FOLDS_OPEN } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ storage: SETTINGS_FOLDS_OPEN, engine: ["app_settings", "save_app_settings"], viewport: { width: 1440, height: 900 }, mocks: {
    workloads_list: () => ({ rows: [], groups: [], sources: [], views: [{ id: "attention", label: "Needs attention", count: 0 }],
      total: 0, offset: 0, limit: 50, user: "chris@contoso.com" }),
    readiness_check: () => [],
  } });
  await page().evaluate(() => loadSettings());
});
after(async () => { if (app) await app.close(); });

const monitor = async () => {
  await page().evaluate(() => { monitorPage.panel = "workloads"; monitorPage.showFabric = false; go("monitor"); });
  await page().waitForSelector(".mon-how .how-it-works", { state: "attached" });
};
const choose = async (group, label) => {
  await page().evaluate(() => go("settings"));
  await page().getByRole("group", { name: group }).getByRole("button", { name: label }).click();
  await page().locator(`[role="group"][aria-label="${group}"] button[aria-pressed="true"]`, { hasText: label }).waitFor();
};
const bodyHas = (cls) => page().evaluate((c) => document.body.classList.contains(c), cls);

test("new installs fold help away: the info button opens it, with comfortable spacing and no Preview marks", { skip }, async () => {
  await monitor();
  // The info button takes the page's panel on the next frame (features.js syncHowToggle), so wait for it.
  await page().waitForSelector(".mon-how .how-it-works", { state: "hidden" });  // the panel waits behind the info button
  await page().waitForSelector("#how-toggle:not([hidden])");
  assert.strictEqual(await bodyHas("explain-on-request"), true);
  for (const cls of ["preview-dots", "density-compact"]) assert.strictEqual(await bodyHas(cls), false, cls);
  await page().evaluate(() => go("settings"));
  for (const [group, on] of [["Explanations", "On request"], ["Density", "Comfortable"]]) {
    assert.strictEqual(await page().getByRole("group", { name: group }).getByRole("button", { name: on }).getAttribute("aria-pressed"), "true", group);
  }
  assert.strictEqual(await page().getByRole("group", { name: "Preview marks" }).count(), 0, "there is no Preview marks choice");
});

test("explanations on request: the panel leaves the page and opens as a drawer from the title bar", { skip }, async () => {
  await monitor();
  await page().waitForSelector("#how-toggle:not([hidden])");
  await page().waitForSelector(".mon-how .how-it-works", { state: "hidden" });
  const width = await page().$eval(".mon-how .with-how-main", (m) => m.getBoundingClientRect().width);
  assert.ok(width > 1200, `the list takes the panel's width (${width}px)`);
  await page().click("#how-toggle");
  await page().waitForSelector(".how-it-works.how-shown", { state: "visible" });
  assert.strictEqual(await page().getAttribute("#how-toggle", "aria-expanded"), "true");
  assert.match(await page().textContent(".how-it-works.how-shown"), /What it reads[\s\S]*What it changes[\s\S]*Where results go/);
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "appearance-how-drawer.png") });
  // Escape with a dialog open closes the dialog, not the drawer behind it.
  await page().evaluate(() => { confirmDialog("Keep the drawer?", "Escape closes this first."); });
  await page().locator(".overlay").waitFor();
  await page().keyboard.press("Escape");
  await page().locator(".overlay").waitFor({ state: "detached" });
  assert.ok(await page().isVisible(".how-it-works.how-shown"), "the drawer stayed open");
  await page().keyboard.press("Escape");
  await page().waitForSelector(".mon-how .how-it-works", { state: "hidden" });
});

test("a page's explanation line folds into the drawer; a page with only that line gets an About drawer", { skip }, async () => {
  await page().evaluate(() => { state.settings.ui_explanations = { value: "on_request" }; applyAppearance();
    window.__learned = 0;
    setView(h("div", { class: "page" }, h("h1", {}, "Sample"),
      pageIntro("What this page is for. ", h("a", { class: "learn-more", href: "#", onclick: (e) => { e.preventDefault(); window.__learned++; } }, "Learn more")),
      h("p", { class: "sub" }, "3 items need you."))); });
  assert.ok(await page().isHidden(".page-intro"), "the explanation leaves the page");
  assert.ok(await page().isVisible("p.sub:not(.page-intro)"), "facts stay on the page");
  await page().waitForSelector("#how-toggle:not([hidden])");
  await page().click("#how-toggle");
  const drawer = page().locator(".how-it-works.how-shown");
  await drawer.waitFor({ state: "visible" });
  assert.match(await drawer.textContent(), /About this page[\s\S]*What this page is for\./);
  await drawer.getByRole("link", { name: "Learn more" }).click();
  assert.strictEqual(await page().evaluate(() => window.__learned), 1, "the page's own Learn more still works from the drawer");
  await page().keyboard.press("Escape");
  // Beside the page again, without a redraw: the link goes back under the title.
  await page().evaluate(() => { state.settings.ui_explanations = { value: "beside" }; applyAppearance(); });
  assert.strictEqual(await page().locator("#view .how-intro-only").count(), 0);
  await page().locator(".page-intro .learn-more").click();
  assert.strictEqual(await page().evaluate(() => window.__learned), 2, "Learn more is back on the page");
  await page().evaluate(() => { state.settings.ui_explanations = { value: "on_request" }; applyAppearance(); });
  // A page with a panel shows the line above it, and the page keeps no copy once help sits beside the page again.
  await page().evaluate(() => setView(h("div", { class: "page" }, h("h1", {}, "Sample"), pageIntro("Why you would come here."),
    withHowItWorks(h("div", {}, "list"), howItWorks("sample", { reads: "a", changes: "b", results: "c" })))));
  await page().click("#how-toggle");
  await drawer.waitFor({ state: "visible" });
  assert.match(await drawer.textContent(), /^\s*Why you would come here\./);
  await page().keyboard.press("Escape");
  await choose("Explanations", "Beside the page");
  await page().evaluate(() => setView(h("div", { class: "page" }, h("h1", {}, "Sample"), pageIntro("Shown on the page."))));
  assert.ok(await page().isVisible(".page-intro"));
  assert.strictEqual(await page().locator("#view .how-intro-only").count(), 0);
  assert.ok(await page().isHidden("#how-toggle"));
});

test("a dialog's How this works opens unfolded on request, and its toggle says so and still folds it", { skip }, async () => {
  await page().evaluate(() => { state.settings.ui_explanations = { value: "on_request" }; applyAppearance();
    try { localStorage.removeItem("fd.fold.how.sampleDialog"); } catch { /* */ }
    showDialog("Sample", h("div", {}, howItWorks("sampleDialog", { reads: "a", changes: "Writes one file.", results: "c" }))); });
  const how = page().locator(".dialog .how-it-works");
  await how.getByText("Writes one file.").waitFor({ state: "visible" });
  const toggle = how.locator(".fold-toggle");
  assert.strictEqual(await toggle.getAttribute("aria-expanded"), "true");
  await toggle.click();
  assert.strictEqual(await toggle.getAttribute("aria-expanded"), "false");
  assert.ok(await how.getByText("Writes one file.").isHidden(), "the toggle folds it");
  await page().evaluate(() => closeDialog());
});

test("no Preview marks: a page title and a tab drawn with previewTag() carry no tag or dot (WR-1375)", { skip }, async () => {
  await page().evaluate(() => { setView(h("div", { class: "page" }, h("h1", {}, "Pipelines", previewTag()),
    h("div", { class: "subtabs" }, h("button", { class: "tab" }, "Runs", previewTag())))); });
  assert.strictEqual(await page().locator(".preview-tag").count(), 0, "no Preview tag anywhere");
  assert.strictEqual(await page().textContent(".page h1"), "Pipelines");
  assert.strictEqual(await page().textContent(".page .subtabs .tab"), "Runs");
  assert.strictEqual(await bodyHas("preview-dots"), false, "no quiet dots either");
});

test("compact density tightens table rows, and Beside the page brings the panels back", { skip }, async () => {
  await choose("Density", "Compact");
  const padding = await page().evaluate(() => {
    setView(h("table", { class: "list" }, h("tbody", {}, h("tr", {}, h("td", {}, "x")))));
    return getComputedStyle(document.querySelector(".list td")).paddingTop;
  });
  assert.strictEqual(padding, "5px");
  await choose("Explanations", "Beside the page");
  await monitor();
  assert.ok(await page().isVisible(".mon-how .how-it-works"));
  assert.ok(await page().isHidden("#how-toggle"));
});

test("no page errors", { skip }, () => assert.deepStrictEqual(app.errors, []));
