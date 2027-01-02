// How many controls Home and Settings > General show on first open (WR-548, WR-549): Home at most 10
// above the fold, and Settings > General at most 30 in all, counted the way the product critic counts
// them. Signed out, at 1440x940, on the real engine: every visible button, link, input and select in
// <main>. A folded group counts only its title line, since its settings aren't shown. A new control above
// Home's fold, or an open group on General, fails this until something else folds. See harness.cjs for
// how to run it.
const { test, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
after(async () => { await app?.close(); });

const count = () => {
  const shown = [...document.querySelectorAll("main button, main a[href], main input, main select")].filter((b) => b.offsetParent);
  return { all: shown.length, aboveFold: shown.filter((b) => b.getBoundingClientRect().top < innerHeight).length };
};

test("Home shows at most 10 controls above the fold, and Settings > General at most 30", { skip, timeout: 120000 }, async () => {
  app = await openApp({ engine: { length: 1, includes: (m) => m !== "sign_in" } });
  const p = app.page;
  await p.waitForFunction(() => state.view === "home" && homeCache.done, null, { timeout: 60000 });
  await p.waitForTimeout(1500);
  const home = await p.evaluate(count);
  assert.ok(home.aboveFold <= 10, `Home shows ${home.aboveFold} controls above the fold; the limit is 10`);
  await p.evaluate(() => go("settings"));
  await p.waitForSelector("section.settings-fold:has(h2:has-text('Advanced'))", { timeout: 30000 });
  await p.waitForTimeout(1500);
  const settings = await p.evaluate(count);
  assert.ok(settings.all <= 30, `Settings > General shows ${settings.all} controls; the limit is 30`);
});
