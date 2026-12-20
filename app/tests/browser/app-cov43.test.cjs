// app.js paths no other browser test walks: New lakehouse from the notebook's OneLake catalog creates it in the
// workspace you were looking at and attaches it; Run in Fabric with no lakehouse says to attach one first; a
// click outside the OneLake catalog's Type panel closes it; a Fabric view the shell couldn't show says so and
// offers Open Fabric here; and a restart reopens a page on the tab it was on. The engine and shell are fakes.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const copy = (v) => JSON.parse(JSON.stringify(v));
const WORKSPACES = [{ id: "w1", displayName: "Sales" }, { id: "w2", displayName: "Ops" }];
const CATALOG = {
  workspaces: WORKSPACES,
  items: [
    { item_id: "lh1", lakehouse_id: "lh1", name: "LH_Bronze", workspace_id: "w1", workspace_name: "Sales", type: "Lakehouse" },
    { item_id: "lh3", lakehouse_id: "lh3", name: "OpsLake", workspace_id: "w2", workspace_name: "Ops", type: "Lakehouse" },
    { item_id: "nb1", name: "Daily load", workspace_id: "w2", workspace_name: "Ops", type: "Notebook" },
  ],
  favorites: [], skipped: [],
};
const mocks = {
  list_workspaces: () => copy(WORKSPACES),
  workspace_marks: () => ({ favorites: [], pins: [] }),
  list_items: () => [],
  list_tables: () => ({ dbo: [] }),
  list_files: () => [],
  catalog: () => copy(CATALOG),
  catalog_tables: () => ({ pending: false, items: { lh1: [], lh3: [] } }),
  meta_project: () => ({ layers: [] }),
  endorsements: () => ({ pending: false, available: true, items: {} }),
  create_lakehouse: ({ name }) => ({ id: "lh9", displayName: name }),
};

let app;
const page = () => app.page;
const dialog = () => page().locator("#dialog-root .dialog");
const callsFrom = (from, method) => app.calls.slice(from).filter((c) => c.method === method).map((c) => c.params);

before(async () => {
  if (skip) return;
  app = await openApp({ mocks });
  await page().waitForFunction(() => typeof go === "function" && !!document.querySelector(".rail-item"));
  // fabric_view_show fails with __showFail while the test sets it, as a shell that can't show the view does.
  await page().evaluate(() => {
    window.__showFail = null;
    const real = window.__TAURI__.core.invoke;
    window.__TAURI__.core.invoke = async (cmd, args) => {
      if (cmd === "fabric_view_show" && window.__showFail) {
        window.__fdShellCalls.push({ cmd, args });
        throw window.__showFail;
      }
      return real(cmd, args);
    };
  });
  app.errors.length = 0;
});
after(async () => { await app?.close(); });
beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    document.getElementById("dialog-root").replaceChildren();
    const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
    state.user = "test@contoso.com"; state.workspaces = null; window.__fdShellCalls.length = 0; window.__showFail = null;
    go("home");
  });
});

async function newLakehouseFromCatalog(chooseWhere) {
  await page().evaluate(() => { loadIntoState({ name: "Attach test", cells: [] }); state.ribbonTab = "home"; go("notebook"); });
  await page().getByRole("button", { name: "Add data items" }).first().click();
  await dialog().locator(".catalog-list table").waitFor();
  await chooseWhere(dialog());
  const from = app.calls.length;
  await dialog().getByRole("button", { name: "New lakehouse" }).click();
  await page().getByRole("dialog", { name: "New lakehouse" }).waitFor();
  return from;
}

test("New lakehouse from the catalog, with a workspace picked on the left, creates it there and attaches it", { skip }, async () => {
  const from = await newLakehouseFromCatalog((d) => d.locator(".catalog-scope", { hasText: "Ops" }).click());
  assert.match(await dialog().innerText(), /Name \(created in Ops with schemas enabled\)/);
  await dialog().getByRole("textbox").fill("LH_Fresh");
  await dialog().getByRole("button", { name: "Create" }).click();
  await page().waitForFunction(() => state.view === "notebook" && state.notebook.lakehouse?.lakehouse_id === "lh9");
  assert.deepStrictEqual(callsFrom(from, "create_lakehouse"), [{ workspace_id: "w2", name: "LH_Fresh" }]);
  assert.strictEqual(await page().evaluate(() => state.notebook.lakehouse.workspace_id), "w2");
  assert.ok(await page().evaluate(() => state.notebook.dirty), "attaching it is an unsaved change");
});

test("New lakehouse from the catalog, with a lakehouse selected, creates it in that lakehouse's workspace", { skip }, async () => {
  const from = await newLakehouseFromCatalog((d) => d.locator(".catalog-list tbody tr", { hasText: "LH_Bronze" }).click());
  assert.match(await dialog().innerText(), /Name \(created in Sales with schemas enabled\)/);
  await dialog().getByRole("textbox").fill("LH_Other");
  await dialog().getByRole("button", { name: "Create" }).click();
  await page().waitForFunction(() => state.notebook.lakehouse?.lakehouse_id === "lh9");
  assert.deepStrictEqual(callsFrom(from, "create_lakehouse"), [{ workspace_id: "w1", name: "LH_Other" }]);
});

test("New lakehouse cancelled at its name attaches nothing and creates nothing", { skip }, async () => {
  const from = await newLakehouseFromCatalog((d) => d.locator(".catalog-scope", { hasText: "Ops" }).click());
  await dialog().getByRole("button", { name: "Cancel" }).click();
  await dialog().waitFor({ state: "detached" });
  assert.deepStrictEqual(callsFrom(from, "create_lakehouse"), []);
  assert.strictEqual(await page().evaluate(() => state.notebook.lakehouse ?? null), null);
});

test("Run in Fabric with no lakehouse says to attach one first, and asks the engine nothing", { skip, timeout: 30000 }, async () => {
  await page().evaluate(() => { loadIntoState({ name: "Unattached", cells: [] }); go("notebook"); });
  const from = app.calls.length;
  // Not awaited: if the check went on to sign in and run, the call would wait on the fakes, so the assertions
  // below fail it rather than the run hanging.
  await page().evaluate(() => { runInFabric(); });
  await page().waitForFunction(() => !document.getElementById("toast").hidden);
  assert.strictEqual(await page().locator("#toast").innerText(), "Attach a lakehouse first. The notebook runs in that lakehouse's workspace.");
  assert.deepStrictEqual(app.calls.slice(from).map((c) => c.method), []);
});

test("a click outside the OneLake catalog's Type panel closes it; a click inside keeps it", { skip }, async () => {
  await page().evaluate(() => {
    Object.assign(catalogPage, { data: null, tables: null, tab: "catalog", scope: "all", type: "all", query: "", typePanel: false });
    go("onelake");
  });
  const type = page().getByRole("button", { name: /^Type: All/ });
  await type.click();
  const panel = page().locator(".type-panel");
  await panel.waitFor();
  await panel.dispatchEvent("mousedown");
  assert.ok(await panel.isVisible(), "a click in the panel leaves it open");
  await page().locator(".catalog-list").dispatchEvent("mousedown");
  await panel.waitFor({ state: "detached" });
  assert.strictEqual(await page().evaluate(() => catalogPage.typePanel), false);
  await type.click();   // and it opens again on the next click
  await panel.waitFor();
  await page().locator(".catalog-list").dispatchEvent("mousedown");
});

test("a Fabric view the shell couldn't show says why, and Open Fabric here asks again with open set", { skip }, async () => {
  await page().evaluate(() => { window.__showFail = "The page took too long to load."; go("fabric"); });
  const failed = page().locator(".fabric-view-failed");
  await failed.waitFor();
  assert.match(await failed.locator("p").innerText(), /^The Fabric view couldn't open\. /);
  assert.match(await failed.locator("p").innerText(), /The page took too long to load/);
  // Still failing while the button is clicked: a placement that succeeded first (a redraw or resize) would take the
  // panel and its button away before the click.
  await page().evaluate(() => { window.__fdShellCalls.length = 0; });
  await failed.getByRole("button", { name: "Open Fabric here" }).click();
  await page().waitForFunction(() => window.__fdShellCalls.some((c) => c.cmd === "fabric_view_show" && c.args.open === true));
  // A resize can place the view on its own too (open false); the click's own ask is the one with open set, once.
  const shows = await page().evaluate(() => window.__fdShellCalls.filter((c) => c.cmd === "fabric_view_show").map((c) => c.args.open));
  assert.strictEqual(shows.filter((o) => o === true).length, 1, "the click asks once with open set, even if the shell held the view back");
  // Once the shell shows the view, the next placement takes the failure away.
  await page().evaluate(() => { window.__showFail = null; placeFabricView(); });
  await failed.waitFor({ state: "detached" });
});

test("the shell's own sentence about the Fabric view is shown as it is, with no lead-in", { skip }, async () => {
  const said = "The Fabric view was held back after it froze. Select Open Fabric here to try it again.";
  await page().evaluate((s) => { window.__showFail = s; go("fabric"); }, said);
  const failed = page().locator(".fabric-view-failed p");
  try {
    await failed.waitFor();
    assert.strictEqual(await failed.innerText(), said);
  } finally { await page().evaluate(() => { window.__showFail = null; }); }
});

test("a failed Fabric view asked again keeps the focus on Open Fabric here", { skip }, async () => {
  // A resize asks the shell again. Failing the same way used to redraw the message and drop a keyboard
  // user's focus on the button. The shell fails throughout, so no ask can take the panel away.
  await page().evaluate(() => { window.__showFail = "The page took too long to load."; go("fabric"); });
  const failed = page().locator(".fabric-view-failed");
  const answered = () => page().evaluate(() => new Promise((done) => requestAnimationFrame(() => setTimeout(done, 0))));
  try {
    await failed.waitFor();
    await failed.getByRole("button", { name: "Open Fabric here" }).focus();
    await page().evaluate(() => { window.__focused = document.activeElement; window.__fdShellCalls.length = 0;
      document.getElementById("announce").textContent = ""; placeFabricView(); });
    await page().waitForFunction(() => window.__fdShellCalls.some((c) => c.cmd === "fabric_view_show"));
    await answered();
    await page().waitForTimeout(100);  // announce() writes a moment later; nothing may come
    assert.ok(await page().evaluate(() => document.activeElement === window.__focused && window.__focused.isConnected),
      "the same message stays as it was, focus and all");
    assert.strictEqual(await page().locator("#announce").textContent(), "", "an ask the person didn't make says nothing");
    // Pressing Open Fabric here and failing the same way reads the message again.
    await page().keyboard.press("Enter");
    await page().waitForFunction(() => document.getElementById("announce").textContent.startsWith("The Fabric view couldn't open."));
    assert.ok(await page().evaluate(() => document.activeElement === window.__focused), "the focus stays on the button");
    // A different failure redraws the message, and the focus moves to its new button.
    await page().evaluate(() => { window.__showFail = "The Fabric view was held back after it froze."; placeFabricView(); });
    await page().waitForFunction(() => document.querySelector(".fabric-view-failed p")?.textContent.startsWith("The Fabric view was held back"));
    assert.deepStrictEqual(await page().evaluate(() => [document.activeElement === window.__focused,
      !!document.activeElement.closest(".fabric-view-failed"), document.activeElement.textContent.trim()]),
    [false, true, "Open Fabric here"], "a new message keeps the focus on its button");
  } finally { await page().evaluate(() => { window.__showFail = null; window.__focused = null; }); }
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});

test("a restart reopens a page on the tab it was on", { skip }, async () => {
  const again = await openApp({ mocks, storage: { "fd.nav.last": JSON.stringify({ view: "settings", tab: "connections" }) } });
  try {
    await again.page.waitForFunction(() => typeof state === "object" && state.view === "settings");
    assert.strictEqual(await again.page.evaluate(() => state.settingsTab), "connections");
    assert.deepStrictEqual(again.errors, []);
  } finally { await again.close(); }
});
