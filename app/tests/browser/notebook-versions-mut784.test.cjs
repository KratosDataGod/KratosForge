// Version history (notebook-versions.js), what the other tests leave unchecked: only a checkpoint
// carries the Checkpoint badge, each version's Delete icon is 16 pixels, a compare shows at most 40
// lines of a cell's diff, and a restore is kept in the Activity tray. The engine's calls are mocked;
// what the person sees is checked.
// Mutation batch 784 (docs/quality/mutation/batch-784.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";

const daysAgo = (d, hour = 10) => { const t = new Date(); t.setDate(t.getDate() - d); t.setHours(hour, 0, 0, 0); return t.toISOString(); };
const VERSIONS = [
  { id: "v3", kind: "auto", at: daysAgo(0), cells: 2, current: true },
  { id: "v2", kind: "checkpoint", label: "Before the refactor", at: daysAgo(1), cells: 1 },
  { id: "v1", kind: "changed outside", at: daysAgo(9), cells: 3 },
];
const DIFF = Array.from({ length: 45 }, (_, i) => `+line ${i + 1}`);

let app;
const page = () => app.page;
const versionsDialog = () => page().getByRole("dialog", { name: "Versions of Daily sales" });

before(async () => {
  if (skip) return;
  app = await openApp({
    mocks: {
      notebook_versions: () => ({ versions: structuredClone(VERSIONS), coalesce_minutes: 5, keep_days: 30 }),
      notebook_version_compare: () => ({ changes: [{ kind: "changed", position: 1, diff: DIFF }] }),
      notebook_version_restore: () => ({ name: "Daily sales", cells: [{ type: "code", source: "orders = 0" }] }),
      save_notebook: () => ({ saved: true }),
      list_notebooks: () => [{ name: "Daily sales" }],
    },
  });
});

after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    closeDialog(); toggleTray(false);
    activity.items = [];
    loadIntoState({ name: "Daily sales", cells: [{ type: "code", source: "orders = 1" }] });
    go("notebook");
  });
  await page().evaluate(() => nbVersions());
  await versionsDialog().waitFor();
  app.calls.length = 0;
  app.errors.length = 0;
});

test("only the checkpoint carries the Checkpoint badge; each Delete icon is 16 pixels", { skip }, async () => {
  assert.deepStrictEqual(await versionsDialog().locator(".nbv-row .badge").allInnerTexts(), ["Checkpoint"]);
  const badged = await versionsDialog().locator(".nbv-row", { has: page().locator(".badge") }).locator(".nbv-what b").allInnerTexts();
  assert.deepStrictEqual(badged, ["Before the refactor"]);
  const svg = versionsDialog().getByRole("button", { name: /^Delete Changed outside the app/ }).locator("svg");
  assert.strictEqual(await svg.getAttribute("width"), "16");
});

test("a compare shows the first 40 lines of a cell's diff", { skip }, async () => {
  await versionsDialog().getByRole("button", { name: /^Compare with Before the refactor/ }).click();
  const cmp = page().getByRole("dialog", { name: /^Now compared with Before the refactor/ });
  await cmp.locator(".nbv-diff").waitFor();
  const lines = await cmp.locator(".nbv-diff span").allInnerTexts();
  assert.strictEqual(lines.length, 40);
  assert.strictEqual(lines.at(-1), "+line 40");
});

test("a restore is kept in the Activity tray", { skip }, async () => {
  await versionsDialog().getByRole("button", { name: /^Restore Changed outside the app/ }).click();
  await page().getByRole("dialog", { name: "Restore Changed outside the app?" }).getByRole("button", { name: "Restore" }).click();
  await page().waitForFunction(() => state.notebook?.cells[0]?.source === "orders = 0");
  await page().evaluate(() => toggleTray(true));
  await page().locator("#tray-root .tray .tray-item", { hasText: "Restored the version from" }).waitFor();
  await page().evaluate(() => toggleTray(false));
});
