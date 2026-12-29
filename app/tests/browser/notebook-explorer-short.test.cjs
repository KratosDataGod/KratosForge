// A short window (1440x940 at 200% zoom lays out as 720x470) with the notebook's Run ribbon open leaves the
// Explorer less height than its own head and tabs. Each control in the Explorer must still be on screen and
// on top when it has focus: before, its Notebooks list sat under the status bar (WCAG 2.4.11).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const LH = { workspace_id: "w1", lakehouse_id: "l1", name: "LH_Bronze", workspace_name: "Sales Dev" };

let app;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 720, height: 470 },
    mocks: {
      notebook_listing: () => ({ notebooks: [{ name: "Daily sales" }, { name: "Orders" }], folders: [] }),
      list_notebooks: () => [{ name: "Daily sales" }, { name: "Orders" }],
    },
  });
});

after(async () => { await app?.close(); });

// Focus each control in the Explorer, as Tab would, and report any that are off screen or covered.
async function hiddenWhenFocused(page) {
  return page.evaluate(() => [...document.querySelectorAll(".nb-body > .explorer button, .nb-body > .explorer [tabindex='0']")]
    .filter((el) => el.getClientRects().length)
    .map((el) => {
      el.focus();
      const r = el.getBoundingClientRect();
      const [l, t, rr, b] = [Math.max(r.left, 0), Math.max(r.top, 0), Math.min(r.right, innerWidth), Math.min(r.bottom, innerHeight)];
      const top = rr > l && b > t ? document.elementFromPoint((l + rr) / 2, (t + b) / 2) : null;
      return top && (top === el || el.contains(top)) ? null : (el.textContent.trim() || el.getAttribute("aria-label"));
    }).filter(Boolean));
}

for (const tab of ["data", "notebooks"]) {
  test(`at 200% with the Run ribbon open, the Explorer's ${tab} tab keeps each focused control in view`, { skip }, async () => {
    const page = app.page;
    await page.evaluate(([tab, lh]) => {
      loadIntoState({ name: "Daily sales", cells: [{ type: "code", source: "df = spark.read.table('orders')" }], lakehouse: lh });
      state.showExplorer = true; state.explorerTab = tab; state.ribbonTab = "run";
      go("notebook");
    }, [tab, LH]);
    await page.waitForSelector(".nb-body > .explorer");
    if (tab === "notebooks") await page.waitForSelector(".nb-explorer-book");
    const ribbon = await page.evaluate(() => document.querySelector(".nb-body").getBoundingClientRect().height);
    const hidden = await hiddenWhenFocused(page);
    assert.deepStrictEqual(hidden, [], `the notebook body is ${ribbon}px tall`);
  });
}
