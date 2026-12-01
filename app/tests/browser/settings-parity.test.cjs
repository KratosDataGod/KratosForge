// Settings > Platform parity (Preview, platform-parity.js, PAR-004; mockup screens 1a to 1e): one platform
// at a time, five levels as columns, statuses straight from the engine's parity.matrix() (the real
// engine answers parity_matrix here). A cell opens its evidence; Plan shows family, priority, runs, next
// items and owner. The left rail doesn't grow.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ viewport: { width: 1280, height: 1000 }, engine: ["app_settings", "parity_matrix"], mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => typeof go === "function" && typeof renderParityTab === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
  app.matrix = await page().evaluate(() => rpc("parity_matrix"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function openTab() {
  await page().evaluate(() => { go("home"); Object.assign(parityView, { platform: "fabric", mode: "levels", sel: null });
    state.settingsTab = "parity"; go("settings"); });
  await page().locator(".parity-matrix, .parity-plan").first().waitFor({ timeout: 15000 });
}
const card = () => page().locator(".platform-parity");
// The view scrolls inside the window, so the window grows to the page's height for the picture.
async function shot(name) {
  if (!SHOTS) return;
  const tall = await page().evaluate(() => {
    const extra = Math.max(0, ...[...document.querySelectorAll("*")].filter((el) => /auto|scroll/.test(getComputedStyle(el).overflowY))
      .map((el) => el.scrollHeight - el.clientHeight));
    return Math.ceil(window.innerHeight + extra + 8);
  });
  await page().setViewportSize({ width: 1280, height: Math.max(1000, tall) });
  await page().screenshot({ path: path.join(SHOTS, name) });
  await page().setViewportSize({ width: 1280, height: 1000 });
}
const cellAt = (area, level) => page().locator(`.parity-matrix button[aria-label^="${area}, ${level}:"]`);

test("Fabric's levels: a tab in Settings, five level columns, the legend, and no new rail item", { skip }, async () => {
  const rail = await page().locator(".rail-item").count();
  await openTab();
  assert.match(await page().locator('.page.settings [role="tab"][aria-selected="true"]').textContent(), /^Platform parity.*Preview/);
  assert.strictEqual(await page().locator(".rail-item").count(), rail);
  const heads = await page().locator(".parity-matrix thead th").allTextContents();
  assert.deepStrictEqual(heads, ["Area", "Visual familiarity", "Workflow compatibility", "Cloud API integration", "Local execution", "Verified runtime equivalence"]);
  assert.match(await card().textContent(), /How close KratosForge comes to Microsoft Fabric, area by area\. Each level is judged on its own: a familiar screen isn't workflow parity, and a run that works on this PC isn't proof of the same answers in the cloud\. Every status comes from the code and its tests in this build\. Verified needs a recorded run against the real platform\./);
  const first = await page().locator(".parity-matrix tbody tr").first().locator("td").allTextContents();
  assert.deepStrictEqual(first, ["Sign-in and connections", "Partial", "Missing", "Verified", "·", "·"]);
  assert.match(await page().locator(".parity-legend").textContent(), /Not assessed yet\. Counts as neither missing nor done\..*Missing Checked: not done.*Partial Some of it.*Built Done, with tests against fakes.*Verified Built, and a recorded live run backs it/);
  assert.deepStrictEqual(await card().locator(".segs").first().locator("button").allTextContents(), ["Microsoft Fabric", "Azure Databricks", "Snowflake"]);
  await shot("1a-parity-fabric.png");
});

test("a Verified cell opens its evidence: note, tests and the recorded live run", { skip }, async () => {
  await openTab();
  await cellAt("Sign-in and connections", "Cloud API integration").click();
  const ev = page().locator(".parity-evidence");
  await ev.waitFor();
  assert.match(await ev.locator("h2").textContent(), /^Sign-in and connections · Cloud API integration$/);
  const text = await ev.textContent();
  assert.match(text, /Verified.*Signing in with the developer's own identity was recorded\. No app registration or service principal is used\./);
  assert.match(text, /Tests that back it.*test_auth_edges\.py.*test_credentials_config\.py/);
  assert.match(text, /Live runs.*KUDP comparison, 2026-10-29, re-run 2026-11-03\. Live runs/);
  assert.match(text, /From parity\.py in this build \(.+\)\. The same table is in the docs, and a test keeps the two equal\./);
  assert.strictEqual(await cellAt("Sign-in and connections", "Cloud API integration").getAttribute("aria-pressed"), "true");
  await shot("1b-parity-verified-cell.png");
});

test("a Partial equivalence cell says why it stays Partial", { skip }, async () => {
  await openTab();
  await cellAt("Notebooks and Spark", "Verified runtime equivalence").click();
  const ev = page().locator(".parity-evidence");
  await ev.waitFor();
  const text = await ev.textContent();
  assert.match(text, /Notebooks and Spark · Verified runtime equivalence.*Partial.*10 Spark SQL queries compared, and 9 matched in the 2026-11-03 re-run\./);
  assert.match(text, /test_engine_compare\.py/);
  await shot("1c-parity-partial-equivalence.png");
  // Selecting it again closes the evidence.
  await cellAt("Notebooks and Spark", "Verified runtime equivalence").click();
  assert.strictEqual(await page().locator(".parity-evidence").count(), 0);
});

test("Snowflake shows Snowflake's areas", { skip }, async () => {
  await openTab();
  await card().locator("button.seg", { hasText: "Snowflake" }).click();
  assert.match(await card().textContent(), /How close KratosForge comes to Snowflake, area by area/);
  const areas = await page().locator(".parity-matrix tbody tr td:first-child").allTextContents();
  assert.ok(areas.includes("Sign-in, roles and warehouses") && areas.includes("Query history, profiling and credits"), areas.join());
  assert.ok(!areas.includes("Sign-in and connections"));
  await shot("1d-parity-snowflake.png");
});

test("Plan shows family, priority, runs, next items and owner, and never a status", { skip }, async () => {
  await openTab();
  await card().locator("button.seg", { hasText: "Plan" }).click();
  await page().locator(".parity-plan").waitFor();
  assert.deepStrictEqual(await page().locator(".parity-plan thead th").allTextContents(), ["Area", "Family", "Priority", "Runs", "Next items", "Owner"]);
  const rows = await page().locator(".parity-plan tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].map((c) => c.textContent)));
  assert.deepStrictEqual(rows[0], ["Sign-in and connections", "A Authentication and connectivity", "P0", "Cloud only", "PAR-003", "Platform parity"]);
  assert.deepStrictEqual(rows.find((r) => r[0] === "Data Factory pipelines"),
    ["Data Factory pipelines", "E Orchestration and transformation", "P1", "Simulated or validated on this PC", "FAB-002", "Not assigned"]);
  assert.match(await card().textContent(), /A plan says what's next, not what's done, and never raises a status\. Runs is where the area's work runs today, never more than its cells show\./);
  assert.strictEqual(await page().locator(".parity-plan .parity-cell").count(), 0);
  assert.doesNotMatch(await page().locator(".parity-tab").textContent(), /null|undefined/);
  await shot("1e-parity-plan.png");
});

test("the tab has no serious axe findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await openTab();
  await cellAt("Sign-in and connections", "Cloud API integration").click();
  assert.deepStrictEqual(await axeFindings(page(), "#view .parity-tab"), []);
});

test("opening a cell's evidence is announced, since it opens many Tab stops below the matrix; closing it isn't", { skip }, async () => {
  await openTab();
  const said = () => page().evaluate(() => document.getElementById("announce").textContent);
  await page().evaluate(() => { document.getElementById("announce").textContent = ""; });
  await cellAt("Notebooks and Spark", "Verified runtime equivalence").focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.getElementById("announce").textContent !== "");
  assert.strictEqual(await said(), "The evidence for Notebooks and Spark · Verified runtime equivalence is open below the matrix.");
  assert.strictEqual(await page().evaluate(() => document.getElementById("announce").getAttribute("aria-live")), "polite");
  await page().evaluate(() => { document.getElementById("announce").textContent = ""; });
  await page().keyboard.press("Enter");
  await page().locator(".parity-evidence").waitFor({ state: "detached" });
  await page().waitForTimeout(150);
  assert.strictEqual(await said(), "");
});

test("by keyboard: Tab reaches a cell, Enter and Space open and close its evidence, and the toggles work", { skip }, async () => {
  await openTab();
  await card().locator("button.seg", { hasText: "Microsoft Fabric" }).focus();
  const label = () => page().evaluate(() => document.activeElement?.getAttribute("aria-label") || "");
  for (let i = 0; i < 12 && !/^Sign-in and connections, /.test(await label()); i++) await page().keyboard.press("Tab");
  assert.match(await label(), /^Sign-in and connections, Visual familiarity: /, "Tab reaches the first cell");
  await page().keyboard.press("Enter");
  await page().locator(".parity-evidence").waitFor();
  assert.match(await page().locator(".parity-evidence h2").textContent(), /^Sign-in and connections · Visual familiarity$/);
  assert.strictEqual(await cellAt("Sign-in and connections", "Visual familiarity").getAttribute("aria-pressed"), "true");
  assert.match(await label(), /^Sign-in and connections, Visual familiarity: /, "the focus stays on the cell after it opens");
  await page().keyboard.press("Space");
  assert.strictEqual(await page().locator(".parity-evidence").count(), 0);
  assert.strictEqual(await cellAt("Sign-in and connections", "Visual familiarity").getAttribute("aria-pressed"), "false");
  // The Levels/Plan toggle and the platform picker, by keyboard.
  await card().locator("button.seg", { hasText: "Plan" }).focus();
  await page().keyboard.press("Enter");
  await page().locator(".parity-plan").waitFor();
  assert.strictEqual(await card().locator("button.seg", { hasText: "Plan" }).getAttribute("aria-pressed"), "true");
  assert.strictEqual(await page().evaluate(() => document.activeElement?.textContent), "Plan");
  await page().keyboard.press("Shift+Tab");
  await page().keyboard.press("Space");
  await page().locator(".parity-matrix").waitFor();
  assert.strictEqual(await card().locator("button.seg", { hasText: "Levels" }).getAttribute("aria-pressed"), "true");
  await card().locator("button.seg", { hasText: "Microsoft Fabric" }).focus();
  await page().keyboard.press("Tab");
  await page().keyboard.press("Enter");
  assert.match(await card().textContent(), /How close KratosForge comes to Azure Databricks/);
  assert.strictEqual(await card().locator("button.seg", { hasText: "Azure Databricks" }).getAttribute("aria-pressed"), "true");
  assert.strictEqual(await page().evaluate(() => document.activeElement?.textContent), "Azure Databricks");
});

// A window 960 px wide, and 200% (a 1440 x 940 window at twice the size is 720 x 470 of page): the page
// never scrolls sideways, the six-column matrix scrolls inside its own box, and the evidence fits.
for (const [name, size] of [["960 px", { width: 960, height: 800 }], ["200%", { width: 720, height: 470 }]]) {
  test(`at ${name}, the matrix scrolls in its own box and the evidence panel fits the window`, { skip }, async () => {
    await page().setViewportSize(size);
    try {
      await openTab();
      await cellAt("Notebooks and Spark", "Verified runtime equivalence").scrollIntoViewIfNeeded();
      await cellAt("Notebooks and Spark", "Verified runtime equivalence").click();
      await page().locator(".parity-evidence").waitFor();
      const m = await page().evaluate(() => {
        const view = document.querySelector("#view");
        const wrap = document.querySelector(".parity-tab .table-wrap");
        const ev = document.querySelector(".parity-evidence").getBoundingClientRect();
        const box = view.getBoundingClientRect();
        return { page: view.scrollWidth - view.clientWidth, doc: document.documentElement.scrollWidth - window.innerWidth,
          wrapScrolls: getComputedStyle(wrap).overflowX, evLeft: ev.left, evRight: ev.right, viewLeft: box.left, viewRight: box.right };
      });
      assert.ok(m.page <= 1 && m.doc <= 1, `the page scrolls sideways: ${JSON.stringify(m)}`);
      assert.match(m.wrapScrolls, /auto|scroll/);
      assert.ok(m.evLeft >= m.viewLeft - 1 && m.evRight <= m.viewRight + 1, `the evidence panel is cut off: ${JSON.stringify(m)}`);
      assert.match(await page().locator(".parity-evidence").textContent(), /10 Spark SQL queries/);
    } finally {
      await page().setViewportSize({ width: 1280, height: 1000 });
    }
  });
}

test("when the matrix can't be read, the tab says so with a next step, offers Try again, and Settings still works", { skip }, async () => {
  let fail = true;
  const broken = await openApp({ viewport: { width: 1280, height: 1000 }, engine: ["app_settings"],
    mocks: { readiness_check: () => [], parity_matrix: () => { if (fail) throw new Error("the engine stopped"); return app.matrix; } } });
  try {
    await broken.page.waitForFunction(() => typeof go === "function" && typeof renderParityTab === "function" && !!document.querySelector(".rail-item"));
    await broken.page.evaluate(() => { state.settingsTab = "parity"; go("settings"); });
    const box = broken.page.locator(".parity-tab");
    await box.locator('[role="alert"]').waitFor({ timeout: 15000 });
    assert.strictEqual(await box.locator('[role="alert"]').textContent(),
      "Couldn't read the parity matrix. Reopen Settings, or restart KratosForge if it keeps failing.");
    assert.doesNotMatch(await box.textContent(), /Reading parity\.py/);
    // The other tabs still open.
    await broken.page.locator('.page.settings [role="tab"]', { hasText: "General" }).click();
    assert.match(await broken.page.locator('.page.settings [role="tab"][aria-selected="true"]').textContent(), /^General/);
    await broken.page.locator('.page.settings [role="tab"]', { hasText: "Platform parity" }).click();
    await box.locator('[role="alert"]').waitFor();
    // A failed Try again keeps the keyboard on the new Try again button.
    await box.locator("button", { hasText: "Try again" }).press("Enter");
    await broken.page.waitForFunction(() => document.activeElement?.textContent === "Try again" && document.activeElement.closest(".parity-tab"));
    fail = false;
    await box.locator("button", { hasText: "Try again" }).press("Enter");
    await broken.page.locator(".parity-matrix").waitFor({ timeout: 15000 });
    // The pressed button is gone, so focus moves to the tab's first control, the first platform.
    await broken.page.waitForFunction(() => document.activeElement?.closest(".parity-tab") && document.activeElement.getAttribute("aria-pressed") === "true");
  } finally {
    await broken.close();
  }
});

test("only parity_matrix and settings were read; no platform call", { skip }, async () => {
  const methods = new Set(app.calls.map((c) => c.method));
  for (const m of methods) assert.ok(!/snowflake|databricks/.test(m), m);
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
