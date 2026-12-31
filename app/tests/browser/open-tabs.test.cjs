// Open items as tabs (Preview openTabs, opentabs.js; mockup ux/platform-parity-next screens 5a to 5d): a
// tab for Home and each item opened, the rail's open-item list gone while tabs are on, a notebook with
// changes asks before its tab closes, and at 20 tabs nothing opens. Engine calls are fakes.
// axe covers dialogs: opentabs.js:openTabAsk
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
const SHOTS = process.env.SCREENSHOT_DIR;
let app;
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);
const dialog = () => page().locator("#dialog-root .dialog");
const strip = () => page().locator("#open-tabs");
const labels = () => strip().locator(".open-tab-btn").allTextContents();

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: ["app_settings"],
    mocks: {
      open_notebook: (p) => ({ name: p.name, cells: [{ type: "code", source: `print("${p.name}")` }] }),
      save_notebook: () => ({ saved: true }),
      list_lakehouses: () => [],
      readiness_check: () => [],
      notebook_dependencies: () => ({ cells: [] }),
    },
  });
  await page().waitForFunction(() => typeof openTabsOn === "function" && !!document.querySelector(".rail-item"));
  await page().evaluate(() => { localStorage.removeItem("kf.tabs.open"); localStorage.removeItem("kf.tabs.off"); openTabs.list = null; go("home"); });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function shot(name) {
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, name) });
}
const openNb = (name) => page().evaluate((n) => openNotebook(n), name);

test("each item opened gets a tab after Home, and the rail no longer lists open items", { skip }, async () => {
  await page().evaluate(() => openWorkspace({ id: "ws-1", displayName: "Sales" }));
  await openNb("orders_clean");
  await openNb("nightly_load");
  await page().waitForFunction(() => document.querySelectorAll("#open-tabs .open-tab").length === 4);
  assert.deepStrictEqual(await labels(), ["Home", "Sales", "orders_clean", "nightly_load"]);
  assert.strictEqual(await strip().getAttribute("aria-label"), "Open items");
  assert.strictEqual(await strip().locator('[aria-current="page"]').textContent(), "nightly_load");
  assert.strictEqual(await page().locator("#rail-open").evaluate((el) => el.childElementCount), 0, "no open items in the rail");
  assert.strictEqual(await strip().locator(".open-tabs-more").textContent(), "3 open");
  assert.deepStrictEqual(JSON.parse(await page().evaluate(() => localStorage.getItem("kf.tabs.open"))).map((t) => t.key),
    ["ws:ws-1", "nb:orders_clean", "nb:nightly_load"], "kept on this PC for the next start");
  await shot("5a-built-tabs.png");
});

test("picking a tab opens its item, and opening an open item switches to its tab", { skip }, async () => {
  await strip().getByRole("button", { name: "Sales", exact: true }).click();
  await page().waitForFunction(() => state.view === "workspace");
  await openNb("orders_clean");
  await page().waitForFunction(() => state.notebook?.name === "orders_clean");
  assert.deepStrictEqual(await labels(), ["Home", "Sales", "orders_clean", "nightly_load"], "no second tab");
  await page().keyboard.press("Control+Tab");
  await page().waitForFunction(() => state.notebook?.name === "nightly_load" && state.view === "notebook");
  await page().waitForFunction(() => document.activeElement?.dataset.tab === "nb:nightly_load", null, { timeout: 5000 });  // focus on the new current tab
  await page().keyboard.press("Control+Tab");
  await page().waitForFunction(() => state.view === "home");
  await page().keyboard.press("Control+Shift+Tab");
  await page().waitForFunction(() => state.notebook?.name === "nightly_load" && state.view === "notebook");
});

test("a notebook with changes shows a dot and asks before its tab closes", { skip }, async () => {
  await page().evaluate(() => { state.notebook.dirty = true; renderChrome(); });
  const tab = strip().getByRole("button", { name: "nightly_load, changes not saved" });
  assert.strictEqual(await tab.locator(".open-tab-dirty").count(), 1);
  await strip().getByRole("button", { name: "Close nightly_load" }).click();
  await dialog().waitFor();
  assert.match(await dialog().textContent(), /Close nightly_load\?It has changes that aren't saved\./);
  assert.deepStrictEqual((await dialog().locator("button").allTextContents()).filter((t) => /close|cancel/i.test(t) && !/^Close$/.test(t)),
    ["Close without saving", "Cancel", "Save and close"]);
  await shot("5d-built-close-ask.png");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  assert.deepStrictEqual(await labels(), ["Home", "Sales", "orders_clean", "nightly_load"], "Cancel keeps it");
  app.calls.length = 0;
  await strip().getByRole("button", { name: "Close nightly_load" }).click();
  await dialog().getByRole("button", { name: "Save and close" }).click();
  await page().waitForFunction(() => document.querySelectorAll("#open-tabs .open-tab").length === 3);
  assert.strictEqual(calls("save_notebook").length, 1, "saved before it closed");
  assert.strictEqual(await page().evaluate(() => state.notebook?.name), "orders_clean", "the tab to its left opens");
  await page().waitForFunction(() => document.getElementById("open-tabs").contains(document.activeElement));
});

test("the dialog has no serious axe findings", { skip: noAxe }, async () => {
  await page().evaluate(() => { state.notebook.dirty = true; renderChrome(); });
  await strip().getByRole("button", { name: "Close orders_clean" }).click();
  await dialog().waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#dialog-root .dialog"), []);
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await page().evaluate(() => { state.notebook.dirty = false; renderChrome(); });
});

test("Close without saving closes it and Ctrl+W closes the open item's tab", { skip }, async () => {
  await openNb("scratch");
  await page().evaluate(() => { state.notebook.dirty = true; renderChrome(); });
  app.calls.length = 0;
  await page().keyboard.press("Control+w");
  await dialog().getByRole("button", { name: "Close without saving" }).click();
  await page().waitForFunction(() => !document.querySelector('#open-tabs [data-tab="nb:scratch"]'));
  assert.strictEqual(calls("save_notebook").length, 0);
});

test("N open lists every tab and closes the ones with no changes", { skip }, async () => {
  await strip().locator(".open-tabs-more").click();
  const menu = page().locator("#menu");
  await menu.waitFor();
  assert.deepStrictEqual(await menu.locator("[role=menuitem]").allTextContents(), ["Sales", "orders_clean", "Close tabs with no changes"]);
  await shot("5b-built-all-open.png");
  await menu.getByRole("menuitem", { name: "Close tabs with no changes" }).click();
  await page().waitForFunction(() => document.querySelectorAll("#open-tabs .open-tab").length === 1);
  assert.strictEqual(await page().evaluate(() => state.view), "home");
});

test("with 20 tabs open, an item doesn't open and it says so", { skip }, async () => {
  await page().evaluate(() => {
    openTabs.list = Array.from({ length: 20 }, (_, i) => ({ key: `nb:n${i}`, kind: "notebook", label: `n${i}`, data: { name: `n${i}` } }));
    openTabsSave();
    renderChrome();
  });
  app.calls.length = 0;
  await openNb("one_more");
  assert.deepStrictEqual(calls("open_notebook"), [], "nothing opened");
  await page().waitForFunction(() => /20 tabs are open\. Close one to open one_more\./.test(document.getElementById("toast")?.textContent || ""));
  await openNb("n3");
  await page().waitForFunction(() => state.notebook?.name === "n3");
  assert.strictEqual(calls("open_notebook").length, 1, "an open tab still opens");
  await shot("5c-built-twenty.png");
});

test("tabs come back on the next start without opening anything", { skip }, async () => {
  await page().evaluate(() => { openTabs.list = null; state.notebook = null; go("home"); });
  app.calls.length = 0;
  await page().waitForFunction(() => document.querySelectorAll("#open-tabs .open-tab").length === 21);
  assert.deepStrictEqual(calls("open_notebook"), []);
  await page().evaluate(() => { openTabs.list = []; openTabsSave(); renderChrome(); });
});

test("turned off in Settings, the strip goes and the rail lists open items again", { skip }, async () => {
  await openNb("orders_clean");
  await page().evaluate(() => { state.settingsTab = "general"; go("settings"); });
  const row = page().locator(".setting", { has: page().locator("b", { hasText: /^Open items as tabs/ }) });
  await row.waitFor({ timeout: 10000 });
  await shot("5e-built-setting.png");
  await row.locator("input[type=checkbox]").evaluate((el) => el.click());
  await page().waitForFunction(() => document.getElementById("open-tabs").hidden);
  assert.ok(await page().locator("#rail-open .rail-open-item").count() >= 1);
  await page().evaluate(() => { localStorage.removeItem("kf.tabs.off"); renderChrome(); });
  assert.strictEqual(await strip().isHidden(), false);
});

test("without the openTabs feature there's no strip", { skip }, async () => {
  await page().evaluate(() => { window.__t = PREVIEW_FEATURES.openTabs; delete PREVIEW_FEATURES.openTabs; renderChrome(); });
  assert.strictEqual(await strip().isHidden(), true);
  assert.ok(await page().locator("#rail-open .rail-open-item").count() >= 1);
  await page().evaluate(() => { PREVIEW_FEATURES.openTabs = window.__t; renderChrome(); });
});

test("signing out or switching accounts drops the last account's workspace, lakehouse and SQL tabs; notebooks stay", { skip }, async () => {
  await page().evaluate(() => {
    openTabs.list = [
      { key: "ws:ws-1", kind: "workspace", label: "Sales", data: { id: "ws-1", displayName: "Sales" } },
      { key: "lh:lh-1", kind: "lakehouse", label: "Sales_LH", data: { lakehouse_id: "lh-1", name: "Sales_LH" } },
      { key: "sql:sf", kind: "query", label: "SQL · ANALYST_WH", data: { kind: "snowflake", warehouse: "ANALYST_WH" } },
      { key: "sql:local", kind: "query", label: "SQL · Scratch", data: { kind: "local", project: "Scratch", name: "Scratch" } },
      { key: "nb:orders_clean", kind: "notebook", label: "orders_clean", data: { name: "orders_clean" } },
    ];
    openTabsSave();
    // Starting the app signed in (no account before) drops nothing.
    Object.assign(state, { user: null, tenant: null }); workspacesForAccount();
    Object.assign(state, { user: "dana@contoso.com", tenant: "t1" }); workspacesForAccount();
  });
  assert.strictEqual(await page().evaluate(() => openTabsList().length), 5);
  await page().evaluate(() => { Object.assign(state, { user: "lee@fabrikam.com", tenant: "t2" }); workspacesForAccount(); go("home"); });
  const kept = () => page().evaluate(() => JSON.parse(localStorage.getItem("kf.tabs.open")).map((t) => t.key));
  assert.deepStrictEqual(await kept(), ["sql:local", "nb:orders_clean"]);
  await page().evaluate(() => { Object.assign(state, { user: null, tenant: null }); workspacesForAccount(); });
  assert.deepStrictEqual(await kept(), ["sql:local", "nb:orders_clean"]);
  assert.deepStrictEqual(await labels(), ["Home", "SQL · Scratch", "orders_clean"]);
  await page().evaluate(() => { openTabs.list = []; openTabsSave(); renderChrome(); });
});

test("damaged tabs kept on this PC are dropped, not opened", { skip }, async () => {
  const kept = await page().evaluate(() => {
    localStorage.setItem("kf.tabs.open", JSON.stringify([null, "junk", { key: "nb:a", kind: "notebook" }, { key: "nb:b", kind: "notebook", data: { name: 7 } },
      { key: "ws:c", kind: "workspace", data: [1] }, { key: 3, kind: "notebook", data: { name: "x" } }, { key: "x:y", kind: "nope", data: {} },
      { key: "nb:good", kind: "notebook", label: "good", data: { name: "good" } }]));
    openTabs.list = null;
    return openTabsList().map((t) => t.key);
  });
  assert.deepStrictEqual(kept, ["nb:good"]);
  await page().evaluate(() => { openTabs.list = []; openTabsSave(); renderChrome(); });
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
