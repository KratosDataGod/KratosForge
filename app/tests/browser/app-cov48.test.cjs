// app/ui/app.js and settings.js lines no other page test reaches (WR-1005): the startup check installing a
// newer build (Restarting…) and an engine update that brings its own engine (checked again with it), the
// shell's close asking the page to save a changed notebook first, Show in Fabric while the Fabric page is
// already open, Markdown when its bundle didn't load, the OneLake catalog's Warehouse name and a lakehouse's
// tables shown in place, the home page's All schedules, Copy a SELECT with and without a clipboard, the
// background update check while offline, and an update that waits for a notebook that couldn't be saved.
// Engine calls are mocked (see harness.cjs); the shell's answers are set per case in the page.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, startupReads } = require("./harness.cjs");

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;
const ME = "chris@contoso.com";
const copy = (x) => JSON.parse(JSON.stringify(x));
const RUNNING = "5d69f21aa1b2c3d4e5f60718293a4b5c6d7e8f90";
const NEWER = "a41c0e9aa1b2c3d4e5f60718293a4b5c6d7e8f90";

const WORKSPACES = [{ id: "w1", displayName: "Sales" }];
const CATALOG = {
  workspaces: WORKSPACES,
  items: [
    { item_id: "lh2", lakehouse_id: "lh2", name: "LH_Gold", workspace_id: "w1", workspace_name: "Sales", type: "Lakehouse" },
    { item_id: "wh1", name: "WH_Sales", workspace_id: "w1", workspace_name: "Sales", type: "Warehouse" },
  ],
  favorites: [], skipped: [],
};

let db;
const fresh = () => ({ saveFails: false });
const mocks = {
  list_workspaces: () => copy(WORKSPACES),
  workspace_marks: () => ({ favorites: [], pins: [] }),
  list_items: () => [],
  list_lakehouses: () => [],
  list_tables: () => ({ dbo: ["orders", "customers"] }),
  list_files: () => [],
  save_notebook: () => { if (db.saveFails) throw new Error("The disk is full."); return { saved: true }; },
  catalog: () => copy(CATALOG),
  catalog_tables: () => ({ pending: false, items: { lh2: ["orders", "customers"], wh1: [] } }),
  endorsements: () => ({ pending: false, available: true, items: {} }),
};

before(async () => {
  if (skip) return;
  db = fresh();
  app = await openApp({ mocks });
  await startupReads(app);
  // The shell's answers, per case: each command maps to an answer, or a list of answers in turn. An answer can
  // emit component-log lines, wait for window.__release(), throw, or return a value (as app-coverage.test.cjs).
  await page().evaluate(() => {
    window.__shellSpec = null;
    const real = window.__TAURI__.core.invoke;
    window.__TAURI__.core.invoke = async (cmd, args) => {
      const spec = window.__shellSpec;
      if (!spec || !(cmd in spec)) return real(cmd, args);
      window.__fdShellCalls.push({ cmd, args });
      const s = spec[cmd];
      const one = Array.isArray(s) ? (s.length > 1 ? s.shift() : s[0]) : s;
      for (const line of one.emit || []) window.__fdEmit("component-log", line);
      if (one.hold) await new Promise((r) => { window.__release = r; });
      if (one.throw) throw one.throw;
      return one.value;
    };
    // The test origin isn't a secure context: the clipboard is a stand-in that keeps what was written, or refuses.
    Object.defineProperty(navigator, "clipboard", { configurable: true,
      value: { writeText: async (t) => { if (window.__noClipboard) throw new Error("denied"); window.__copied = t; } } });
  });
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  db = fresh();
  await page().evaluate((me) => {
    window.__shellSpec = null; window.__fdShellCalls.length = 0; window.__noClipboard = false;
    document.getElementById("dialog-root").replaceChildren();
    const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
    state.user = me; state.workspaces = null; state.tree = {};
    state.settings = { ...(state.settings || {}), show_preview: { value: true, source: "default" } };
    go("home");
  }, ME);
});

const shellCalls = (cmd) => page().evaluate((c) => window.__fdShellCalls.filter((x) => x.cmd === c).map((x) => x.args), cmd);
const toastSays = (re) => page().waitForFunction((src) => new RegExp(src).test(document.getElementById("toast").textContent), re.source);

// ---------- the startup component check ----------

const REPORT = { app: { version: "1.4.0", commit: "aaaaaaa1111" }, sidecar: { version: "1.4.0", commit: "aaaaaaa1111" },
  latest: { channel: "stable", commit: "aaaaaaa1111" }, python_ok: true, python: "Python 3.12.4" };
const report = (over = {}) => ({ ...copy(REPORT), ...over });
async function check(spec, afterInstall = false) {
  await page().evaluate(([s, again]) => { window.__shellSpec = s; window.__checkDone = false; checkComponents(again).then(() => { window.__checkDone = true; }); },
    [spec, afterInstall]);
}
const waitDetail = (key, re) => page().waitForFunction(([i, src]) => new RegExp(src).test(document.querySelectorAll(".startup-row")[i]?.lastChild.textContent || ""),
  [{ app: 0, python: 1, sidecar: 2 }[key], re.source]);

test("a newer build that installs says Restarting… and the check waits for the new exe", { skip }, async () => {
  await check({ check_components: { value: report({ latest: { channel: "stable", commit: "bbbbbbb2222" } }) },
    update_app: { emit: ["progress 100"], value: null } });
  await waitDetail("app", /^Restarting…$/);
  assert.deepStrictEqual(await shellCalls("update_app"), [{ commit: "bbbbbbb2222" }]);
  assert.strictEqual(await page().evaluate(() => window.__checkDone), false, "the new exe takes over; the check never ends here");
  assert.deepStrictEqual(await shellCalls("update_sidecar"), [], "the engine waits for the new exe");
  await page().evaluate(() => closeDialog());
});

test("an engine install that brings a new engine checks again with it, and a match closes the check", { skip }, async () => {
  const bundled = (sidecar) => report({ bundled: true, python: "Python 3.12.4", sidecar });
  await check({
    check_components: [{ value: bundled({ version: "1.3.0", commit: "eeeeeee5555" }) }, { hold: true, value: bundled({ version: "1.4.0", commit: "aaaaaaa1111" }) }],
    update_sidecar: { hold: true, value: { engine: "C:\\KratosForge\\engine" } } });
  await waitDetail("sidecar", /^Updating the engine…$/);
  await page().evaluate(() => window.__release());
  // The second check is held: the new engine is being started.
  await page().waitForFunction(() => window.__fdShellCalls.filter((c) => c.cmd === "check_components").length === 2);
  assert.strictEqual(await page().evaluate(() => window.__checkDone), false);
  await page().evaluate(() => window.__release());
  await page().waitForFunction(() => window.__checkDone && !document.querySelector(".startup-row"));
  assert.strictEqual((await shellCalls("update_sidecar")).length, 1, "a matching engine isn't installed again");
  assert.deepStrictEqual(app.errors, []);
});

// ---------- closing the main window ----------

test("the shell's close saves a changed notebook before saying it is ready; an unchanged one isn't saved", { skip }, async () => {
  await page().evaluate(() => { loadIntoState({ name: "Draft", cells: [] }); go("notebook"); state.notebook.dirty = true; });
  const from = app.calls.length;
  await page().evaluate(() => window.__fdEmit("app-closing", null));
  await page().waitForFunction(() => window.__fdShellCalls.some((c) => c.cmd === "close_ready"));
  const saves = app.calls.slice(from).filter((c) => c.method === "save_notebook");
  assert.strictEqual(saves.length, 1);
  assert.strictEqual(saves[0].params.name, "Draft");
  assert.strictEqual(await page().evaluate(() => state.notebook.dirty), false);

  await page().evaluate(() => { window.__fdShellCalls.length = 0; });
  const again = app.calls.length;
  await page().evaluate(() => window.__fdEmit("app-closing", null));
  await page().waitForFunction(() => window.__fdShellCalls.some((c) => c.cmd === "close_ready"));
  assert.deepStrictEqual(app.calls.slice(again).filter((c) => c.method === "save_notebook"), []);

  // A save that fails still lets the window close: the shell waits only a few seconds.
  await page().evaluate(() => { window.__fdShellCalls.length = 0; state.notebook.dirty = true; });
  db.saveFails = true;
  await page().evaluate(() => window.__fdEmit("app-closing", null));
  await page().waitForFunction(() => window.__fdShellCalls.some((c) => c.cmd === "close_ready"));
  assert.strictEqual(await page().evaluate(() => state.notebook.dirty), true, "what wasn't saved is still marked changed");
});

// ---------- Show in Fabric, Markdown, the catalog, home ----------

test("Show in Fabric while the Fabric page is open sends the view to that page instead of going there again", { skip }, async () => {
  await page().evaluate(() => go("fabric"));
  await page().waitForFunction(() => state.view === "fabric");
  await page().evaluate(() => { window.__fdShellCalls.length = 0; openInFabric("https://app.fabric.microsoft.com/groups/w1"); });
  assert.deepStrictEqual(await shellCalls("fabric_view_action"), [{ action: "home", page: "https://app.fabric.microsoft.com/groups/w1" }]);
  assert.deepStrictEqual(await page().evaluate(() => [state.view, fabricView.force, fabricPage.page]),
    ["fabric", false, "https://app.fabric.microsoft.com/groups/w1"]);
});

test("Markdown without its bundle shows the source as text, never as HTML", { skip }, async () => {
  const got = await page().evaluate(() => {
    const keep = window.MD;
    window.MD = undefined;
    try {
      const el = markdown("# Title\n<img src=x onerror=\"window.__pwned=1\">");
      document.body.append(el);
      const out = [el.querySelector("pre.md-code")?.textContent, el.querySelectorAll("h1, img").length];
      el.remove();
      return out;
    } finally { window.MD = keep; }
  });
  assert.deepStrictEqual(got, ["# Title\n<img src=x onerror=\"window.__pwned=1\">", 0]);
  assert.strictEqual(await page().evaluate(() => window.__pwned), undefined);
  assert.strictEqual(await page().evaluate(() => markdown("# Back").querySelector("h1")?.textContent), "Back", "the bundle is used again");
});

test("the OneLake catalog opens a Warehouse by name on the Warehouse page, and shows a lakehouse's tables in place", { skip }, async () => {
  await page().evaluate(() => {
    state.settings = { ...state.settings, wh_open_in: { value: "kratosforge", source: "default" } };
    Object.assign(catalogPage, { data: null, tables: null, tab: "catalog", scope: "all", type: "all", query: "", wsQuery: "",
      sort: "name", dir: 1, groupBy: "none", env: "all", typePanel: false });
    catalogPage.open.clear(); catalogPage.typeOpen.clear();
    go("onelake");
  });
  const row = (name) => page().locator(".catalog-list tbody tr", { hasText: name });
  await row("WH_Sales").waitFor();
  await row("LH_Gold").getByRole("button", { name: "Show tables" }).click();
  const sub = page().locator(".catalog-list tr.sub-row .explorer-content");
  await sub.getByRole("button", { name: "Tables" }).click();
  await sub.getByText("orders").waitFor();
  assert.ok(app.calls.some((c) => c.method === "list_tables" && c.params.workspace_id === "w1"), "the tables are read from the lakehouse");
  assert.strictEqual(await page().locator(".catalog-list tr.sub-row").count(), 1);
  await row("LH_Gold").getByRole("button", { name: "Hide tables" }).click();
  await page().locator(".catalog-list tr.sub-row").waitFor({ state: "detached" });

  await row("WH_Sales").getByRole("button", { name: "WH_Sales", exact: true }).click();
  await page().waitForFunction(() => state.view === "query");
  assert.deepStrictEqual(await page().evaluate(() => sqlPage.ref),
    { kind: "warehouse", workspace_id: "w1", workspace_name: "Sales", item_id: "wh1", name: "WH_Sales" });
});

test("All schedules on the home page opens Monitor's schedules", { skip }, async () => {
  await page().evaluate(() => { monitorPage.panel = "runs"; });
  await page().getByRole("button", { name: "All schedules" }).click();
  await page().waitForFunction(() => state.view === "monitor");
  assert.strictEqual(await page().evaluate(() => monitorPage.panel), "schedules", "nothing is scheduled in Fabric, so this PC's list");
});

// ---------- settings.js ----------

test("Copy a SELECT copies it and says where to paste it; without a clipboard it says so", { skip }, async () => {
  await page().evaluate(() => copySelect("SELECT * FROM a.b LIMIT 100;", "a Databricks SQL editor"));
  await toastSays(/^Copied SELECT … LIMIT 100\. Paste it into a Databricks SQL editor to run it\.$/);
  assert.strictEqual(await page().evaluate(() => window.__copied), "SELECT * FROM a.b LIMIT 100;");
  await page().evaluate(() => { window.__noClipboard = true; return copySelect("SELECT 2;", "Snowflake"); });
  await toastSays(/^Couldn't copy to the clipboard\.$/);
});

test("the background update check while offline changes nothing and tries again later", { skip }, async () => {
  const before = await page().evaluate(() => [updateWatch.checkedAt && String(updateWatch.checkedAt), activity.items.length]);
  await page().evaluate((c) => {
    state.commit = c;
    localStorage.removeItem(UPDATE_WATCH_OFF);
    window.__shellSpec = { check_for_update: { throw: "offline" } };
    return watchForUpdates();
  }, RUNNING);
  assert.strictEqual((await shellCalls("check_for_update")).length, 1);
  assert.deepStrictEqual(await page().evaluate(() => [updateWatch.checkedAt && String(updateWatch.checkedAt), activity.items.length]), before);
  assert.strictEqual(await page().locator(".update-banner").count(), 0);
  assert.ok(await page().evaluate(() => !!updateWatch.timer), "the next check is scheduled");
  await page().evaluate(() => { clearTimeout(updateWatch.timer); state.commit = null; });
});

test("an update waits for a changed notebook: if it can't be saved, nothing installs and the button comes back", { skip }, async () => {
  db.saveFails = true;
  await page().evaluate(() => { loadIntoState({ name: "Draft", cells: [] }); state.notebook.dirty = true; });
  const latest = { commit: NEWER, channel: "stable", tag: "stable", page: "https://example.invalid/release" };
  await page().evaluate(([c, l]) => { window.__shellSpec = { check_for_update: { value: { commit: c, auto_update: true, latest: l } } }; },
    [RUNNING, latest]);

  // Check for updates' dialog.
  await page().evaluate(() => checkForUpdates());
  const install = page().locator(".dialog").getByRole("button", { name: "Install and restart" });
  await install.click();
  await toastSays(/Could not save/);
  await page().waitForFunction(() => {
    const b = [...document.querySelectorAll(".dialog button")].find((x) => /Install and restart/.test(x.textContent));
    return b && !b.disabled;
  });
  assert.deepStrictEqual(await shellCalls("update_app"), []);
  await page().evaluate(() => closeDialog());

  // The banner while the app is open.
  await page().evaluate((c) => { state.commit = c; localStorage.removeItem(UPDATE_WATCH_LATER); localStorage.removeItem(UPDATE_WATCH_OFF); return watchForUpdates(); }, RUNNING);
  const restart = page().locator(".update-banner").getByRole("button", { name: "Restart to update" });
  await restart.click();
  await page().waitForFunction(() => {
    const b = [...document.querySelectorAll(".update-banner button")].find((x) => /Restart to update/.test(x.textContent));
    return b && !b.disabled;
  });
  assert.deepStrictEqual(await shellCalls("update_app"), []);
  assert.strictEqual(await page().evaluate(() => state.notebook.dirty), true);
  await page().evaluate(() => { clearTimeout(updateWatch.timer); updateWatch.notice = null; renderUpdateBanner(); state.commit = null; state.notebook.dirty = false; });
});
