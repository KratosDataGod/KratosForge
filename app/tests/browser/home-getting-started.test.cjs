// Getting started with KratosForge on Home: three starting points in a card that folds to one line and
// remembers it, ticking what was tried, and More starting points for the rest (WR-548). See harness.cjs
// for how to run it.
const { test, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
after(async () => { await app?.close(); });

async function home(storage = {}, notebooks = []) {
  await app?.close();
  app = await openApp({ storage, mocks: { list_notebooks: () => notebooks, meta_project: () => ({ path: null }) } });
  await app.page.waitForFunction(() => state.view === "home" && homeCache.done, null, { timeout: 20000 });
  return app.page;
}


const shownTitles = (p) => p.$$eval(".get-started .gs-tile b", (els) => els.filter((e) => e.offsetParent).map((e) => e.textContent));

test("shows Pick a lakehouse and two starting points, open the first time, and the rest aren't drawn", { skip }, async () => {
  const p = await home();
  assert.match(await p.textContent(".get-started .fold-toggle"), /Getting started with KratosForge/);
  // Until a lakehouse is opened, Pick a lakehouse stands in for the Explore OneLake tile (WR-1181).
  assert.ok(await p.isVisible('.get-started .gs-connect button:has-text("Pick a lakehouse")'));
  assert.deepStrictEqual(await shownTitles(p), ["Bring your notebooks", "Build medallion tables"]);
  assert.strictEqual(await p.getAttribute(".get-started .gs-more-toggle", "aria-expanded"), "false");
  assert.ok(await p.$eval("#gs-more", (e) => e.hidden));
  for (const label of ["Data mesh", "Optimize", "Platform", "Read the user guide"]) {
    assert.ok(!(await p.isVisible(`.get-started :text-is("${label}")`)), label);
  }
  assert.ok(await p.isVisible(".get-started .gs-grid"));
  assert.strictEqual(await p.locator(".get-started .gs-tile.done").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("folding keeps it to its header line, and stays folded on the next visit", { skip }, async () => {
  const p = await home();
  const open = (await p.locator(".get-started").boundingBox()).height;
  await p.click(".get-started .fold-toggle");
  assert.ok(!(await p.isVisible(".get-started .gs-grid")));
  const folded = (await p.locator(".get-started").boundingBox()).height;
  assert.ok(folded < 64 && folded < open / 2, `folded ${folded}px, open ${open}px`);
  assert.strictEqual(await p.evaluate(() => localStorage.getItem("fd.fold.home.getstarted")), "1");
  const again = await home({ "fd.fold.home.getstarted": "1" });
  assert.ok(!(await again.isVisible(".get-started .gs-grid")));
  assert.strictEqual(await again.getAttribute(".get-started .fold-toggle", "aria-expanded"), "false");
});

test("someone who hid the old Get started card sees it folded, not gone", { skip }, async () => {
  const p = await home({ "fd.getstarted.hidden": "1" });
  assert.ok(await p.isVisible(".get-started .fold-toggle"));
  assert.ok(!(await p.isVisible(".get-started .gs-grid")));
});

test("More starting points opens the rest in place, and Fewer starting points hides them again", { skip }, async () => {
  const p = await home();
  await p.click(".get-started .gs-more-toggle");
  assert.strictEqual(await p.getAttribute(".get-started .gs-more-toggle", "aria-expanded"), "true");
  assert.match(await p.textContent(".get-started .gs-more-toggle"), /Fewer starting points/);
  assert.deepStrictEqual(await shownTitles(p), ["Bring your notebooks", "Build medallion tables",
    "Explore OneLake", "Data mesh", "Spend less Fabric capacity", "Set up the platform"]);
  assert.ok(await p.isVisible('.get-started a:has-text("Read the user guide")'));
  await p.click('.get-started button:text-is("Data mesh")');
  await p.waitForFunction(() => state.view === "metadata");
  const again = await home();
  await again.click(".get-started .gs-more-toggle");
  await again.click(".get-started .gs-more-toggle");
  assert.ok(await again.$eval("#gs-more", (e) => e.hidden));
  assert.match(await again.textContent(".get-started .gs-more-toggle"), /More starting points…/);
});

test("ticks an opened lakehouse, and each tile opens its place", { skip }, async () => {
  const p = await home({ "fd.done.lakehouse": "1" }, [{ name: "Orders", modified: 1760000000 }]);
  await p.waitForSelector(".get-started .gs-tile.done");
  const done = await p.$$eval(".get-started .gs-tile.done b", (els) => els.map((e) => e.textContent));
  assert.deepStrictEqual(done, ["Explore OneLake"]);
  // With a lakehouse opened, the tile is back among the three and Pick a lakehouse is gone.
  assert.deepStrictEqual(await shownTitles(p), ["Bring your notebooks", "Explore OneLake", "Build medallion tables"]);
  assert.strictEqual(await p.locator(".get-started .gs-connect").count(), 0);
  await p.click('.get-started .gs-tile:has-text("Explore OneLake") button');
  await p.waitForFunction(() => state.view === "onelake");
});

test("a notebook with no modified time still counts toward folding, with no errors", { skip }, async () => {
  await home({}, [{ name: "Transform orders" }]);
  await app.page.waitForFunction(() => localStorage.getItem("fd.done.notebook") === "1");
  assert.deepStrictEqual(app.errors, []);
});

test("once this PC has a notebook, the next Home folds it below Recent notebooks", { skip }, async () => {
  const notebooks = [{ name: "Orders", modified: 1760000000 }];
  const p = await home({}, notebooks);
  assert.ok(await p.isVisible(".get-started .gs-grid"), "still open on the visit that finds the first notebook");
  await p.waitForFunction(() => localStorage.getItem("fd.done.notebook") === "1");
  const again = await home({ "fd.done.notebook": "1" }, notebooks);
  assert.ok(!(await again.isVisible(".get-started .gs-grid")));
  assert.strictEqual(await again.getAttribute(".get-started .fold-toggle", "aria-expanded"), "false");
  assert.ok(await again.isVisible(".get-started .gs-again"));
  const below = await again.evaluate(() => {
    const recent = [...document.querySelectorAll("h2")].find((e) => e.textContent === "Recent notebooks");
    const gs = document.querySelector(".get-started");
    return !!(recent.compareDocumentPosition(gs) & Node.DOCUMENT_POSITION_FOLLOWING);
  });
  assert.ok(below, "Getting started comes after Recent notebooks");
});

test("the lessons link opens Academy from More starting points", { skip }, async () => {
  const p = await home();
  await p.click(".get-started .gs-more-toggle");
  await p.click('.get-started button:has-text("Try the lessons in Academy")');
  await p.waitForFunction(() => state.view === "academy");
});

test("with no notebooks, Recent notebooks is a plain title with nothing to fold", { skip }, async () => {
  const p = await home();
  const recent = p.locator("section.foldable", { has: p.locator('h2:text-is("Recent notebooks")') });
  await p.waitForFunction(() => ![...document.querySelectorAll(".fold-toggle")].some((b) => b.textContent.includes("Recent notebooks")));
  assert.strictEqual(await recent.locator(".fold-toggle").count(), 0);
  assert.ok(!(await recent.getAttribute("class")).includes("folded"));
  const again = await home({}, [{ name: "Orders", modified: 1760000000 }]);
  await again.waitForSelector(".home-notebooks, .home-list, table", { timeout: 20000 }).catch(() => {});
  assert.strictEqual(await again.locator('h2:has(> .fold-toggle:has-text("Recent notebooks"))').count(), 1);
});
