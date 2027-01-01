// AF-2 (docs/ux/action-first.md) and the Home simplicity mockup: one status strip, then Continue and
// New notebook, then Getting started and Recent notebooks, and Home asks to sign in in one place
// only (see harness.cjs for how to run it).
const { test, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
after(async () => { await app?.close(); });

const notebooks = [{ name: "Orders", modified: 1760000000 }, { name: "Customers", modified: 1760005000 }, { name: "Old", modified: 1750000000 }];
const readiness = [{ key: "engine", title: "Local engine", status: "ok", text: "Starts on this PC." },
  { key: "signin", title: "Signed in", status: "fail", text: "Not signed in, so Fabric can't be reached yet.", fix: "sign_in" }];

async function home(storage = {}) {
  await app?.close();
  app = await openApp({ storage, mocks: { list_notebooks: () => notebooks, readiness_check: () => readiness,
    open_notebook: ({ name }) => ({ name, cells: [], metadata: {} }) } });
  await app.page.waitForFunction(() => state.view === "home" && homeCache.done, null, { timeout: 20000 });
  return app.page;
}

// Top of each part of Home, in page order. With the Living Experience hero (Preview), the parts sit in
// .home-main beside the progression panel.
const order = (p) => p.evaluate(() => [...(document.querySelector(".page.home .home-main") || document.querySelector(".page.home")).children].map((e) =>
  e.matches(".home-actions") ? "start" : e.matches(".home-strip") ? "strip" : e.querySelector?.(":scope h2")?.textContent === "Recent notebooks" ? "recent"
    : e.matches(".callout") ? "callout" : e.matches(".get-started") ? "get-started" : null).filter(Boolean));

test("the status strip, Continue and Getting started come first, with Continue opening the notebook changed last", { skip }, async () => {
  const p = await home();
  const parts = (await order(p)).filter((x) => x !== "start");  // with the hero, Continue sits in it
  assert.deepStrictEqual(parts.slice(0, 3), ["strip", "get-started", "recent"]);
  assert.strictEqual(await p.locator('.page.home h2:text-is("Start something")').count(), 0);
  const cont = p.locator(".home-actions button.primary, .home-hero-actions button.primary");
  assert.strictEqual(await cont.count(), 1);
  assert.strictEqual((await cont.textContent()).trim(), "Continue: Customers");
  // Every way to start stays: New notebook beside Continue, the rest in Getting started.
  assert.ok(await p.$('.home-actions button:has-text("New notebook"), .home-hero-actions button:has-text("New notebook")'));
  for (const label of ["Import", "New lakehouse", "OneLake catalog"]) {
    assert.ok(await p.$(`.get-started button:text-is("${label}")`), label);
  }
  await cont.click();
  await p.waitForFunction(() => state.view === "notebook");
  assert.ok(app.calls.some((c) => c.method === "open_notebook" && c.params.name === "Customers"));
  assert.deepStrictEqual(app.errors, []);
});

test("signed out, Home asks to sign in once and says Fabric wasn't checked", { skip }, async () => {
  const p = await home();
  assert.ok(!(await order(p)).includes("callout"));  // Ready to work already asks
  assert.strictEqual(await p.locator('.page.home button:text-is("Sign in")').count(), 1);
  assert.doesNotMatch(await p.textContent(".get-started"), /Sign in/);
  assert.match(await p.textContent(".page.home .home-strip ~ .sub"), /^Notebooks run on this PC either way\.$/);
});

test("with Ready to work hidden, the sign-in callout asks instead, and only it", { skip }, async () => {
  const p = await home({ "fd.ready.hidden": "1" });
  assert.deepStrictEqual((await order(p)).filter((x) => x !== "start").slice(0, 4), ["strip", "get-started", "recent", "callout"]);
  assert.strictEqual(await p.locator('.page.home button:text-is("Sign in")').count(), 1);
  assert.match(await p.textContent(".page.home .home-strip ~ .sub"), /^Fabric isn't checked until you sign in\.$/);
});

test("with no notebooks there is no Continue, and New notebook is the one filled button", { skip }, async () => {
  await app?.close();
  app = await openApp({ mocks: { list_notebooks: () => [], readiness_check: () => readiness } });
  const p = app.page;
  await p.waitForFunction(() => state.view === "home" && homeCache.done, null, { timeout: 20000 });
  const filled = p.locator(".home-actions button.primary, .home-hero-actions button.primary");
  assert.strictEqual(await filled.count(), 1);
  assert.match(await filled.textContent(), /^New notebook$/);
  assert.ok(!(await p.textContent(".home-actions, .home-hero-actions")).includes("Continue"));
});

test("each item of the strip's More menu, picked from the keyboard, leaves focus on More", { skip }, async () => {
  const p = await home();
  const more = '[data-menu-key="home-strip-more"]';
  await p.waitForSelector(more);
  await p.focus(more);
  await p.keyboard.press("Enter");
  const labels = await p.$$eval("#menu [role=menuitem]", (els) => els.map((e) => e.textContent.trim()));
  const keep = labels.filter((l) => /checks|Refresh|Check again/.test(l));
  assert.ok(keep.length >= 2, `menu items: ${labels.join(", ")}`);
  for (const label of keep) {
    await p.focus(more);
    await p.keyboard.press("Enter");
    await p.locator("#menu [role=menuitem]", { hasText: label }).first().focus();
    await p.keyboard.press("Enter");
    await p.waitForFunction((sel) => document.activeElement?.matches(sel), more, { timeout: 5000 });
    await p.waitForTimeout(300);  // a redraw that lands later still leaves it there
    assert.ok(await p.evaluate((sel) => document.activeElement?.matches(sel), more), `focus after ${label}`);
  }
  assert.deepStrictEqual(app.errors, []);
});
