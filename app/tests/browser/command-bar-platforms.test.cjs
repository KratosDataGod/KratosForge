// PB-149 (Preview, find-lists.js; mockup board 6 of "Databricks and Snowflake screens"): Find (Ctrl+K) also
// finds tables and items in the lists this PC has already read from the OneLake catalog, Unity Catalog and
// Snowflake, labelled by platform. Typing sends nothing; the chips keep one platform; Enter opens a hit on its
// own page and Shift+Enter in a SQL tab; Read lists again sends the browsers' own reads; a connection pointed
// elsewhere drops what it read. The engine calls are fakes here: nothing reaches Fabric, Databricks or Snowflake.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, animationsDone } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const OTHER = "https://adb-9999999999999999.9.azuredatabricks.net";
const part = (value) => ({ schema: "databricks-catalog@1", where: "workspace", host: HOST, started: false, ok: true, signed_in: true, value, truncated: false, note: "" });
const named = (name, extra = {}) => ({ name, where: "workspace", ...extra });
function ucList(p) {
  if (p.kind === "catalogs") return part([named("main", { kind: "catalog" })]);
  if (p.kind === "schemas") return part([named("sales")]);
  if (p.kind === "tables") {
    return part([named("orders", { kind: "table", table_type: "MANAGED" }), named("customers", { kind: "table", table_type: "MANAGED" }),
      named(world.renamed ? "orders_daily" : "v_orders", { kind: "view", table_type: "VIEW" })]);
  }
  return part([named("landing", { kind: "volume", volume_type: "MANAGED" })]);
}
const sfConn = { id: "sf", platform: "snowflake", label: "acme", account: "acme-dev", method: "keypair", role: "ANALYST", warehouse_id: "ANALYST_WH",
  catalog: "", user: "", cli: "", key: "", host: "", cluster_id: "", schema: "" };
const PROFILES = () => ({ active: "team", profiles: [{ id: "team", name: "Team", kind: "hybrid", active: true, problems: [],
  connections: [{ ...sfConn, role: world.sfRole || "ANALYST" }] }],
databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } });
function sfObjects(p) {
  // world.paged: the tables come in two pages, the second after "More…".
  const paged = world.paged && p.kind === "tables";
  const names = p.kind === "databases" ? ["SALES"] : p.kind === "schemas" ? ["RAW"] : p.kind === "tables" ? (paged && p.after === "p2" ? ["PART_ORDERS"] : ["ORDERS", "LINEITEM"]) : ["V_ORDERS"];
  return { ok: true, schema: "snowflake-objects@1", role: "ANALYST", next: paged && p.after !== "p2" ? "p2" : "", limit: 200,
    items: names.map((name) => ({ name, kind: p.kind === "tables" ? "TABLE" : "" })) };
}

let app;
let world = {};
const page = () => app.page;
const calls = (method) => app.calls.filter((c) => c.method === method).map((c) => c.params);
const bar = () => page().locator("#palette");
const rows = () => page().locator("#palette .palette-item").allTextContents();

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: ["app_settings", "save_app_settings"],
    mocks: {
      readiness_check: () => [],
      list_notebooks: () => [{ name: "Orders cleanup" }],
      engine_connections: () => ({ connections: [{ key: "cli:dev", label: "dev (Databricks CLI)", source: "cli", host: world.host || HOST,
        warehouse_id: "wh1", cluster_id: "", catalog: "", schema: "", method: "", cli: "" }] }),
      databricks_sync_pairs: () => ({ pairs: [] }),
      databricks_catalog: (p) => (world.ucFails && p.kind === "tables" ? { ok: false, status: 500, error: "Databricks answered HTTP 500." } : ucList(p)),
      databricks_catalog_item: () => part({ name: "orders", kind: "table", table_type: "MANAGED", format: "DELTA", owner: "data-eng", columns: [] }),
      engine_profiles: PROFILES,
      snowflake_objects: sfObjects,
      snowflake_object: () => ({ ok: true, kind: "table", object: { name: "ORDERS", kind: "TABLE", rows: 10, bytes: 100, owner: "SYSADMIN", created_on: "2025-03-14", cluster_by: "" },
        columns: { items: [{ name: "O_ORDERKEY", type: "FIXED", nullable: false, comment: "" }], total: 1, next: null } }),
      platform_sql_select: (p) => ({ sql: `SELECT * FROM ${p.parts.join(".")} LIMIT 100;`, dialect: "databricks" }),
      meta_project: () => ({ layers: [], environments: {} }),
      catalog: () => ({ workspaces: [{ id: "ws1", displayName: "Sales Dev", type: "Workspace" }], skipped: [], favorites: [],
        items: [{ workspace_id: "ws1", workspace_name: "Sales Dev", item_id: "lh1", lakehouse_id: "lh1", name: "lh_silver", type: "Lakehouse", description: "" },
          { workspace_id: "ws1", workspace_name: "Sales Dev", item_id: "nb1", name: "Orders load", type: "Notebook", description: "" }] }),
      catalog_tables: () => ({ pending: false, items: { lh1: ["dbo.orders_silver", "dbo.customers_silver"] } }),
      endorsements: () => ({ pending: false, items: {} }),
    },
  });
  await page().waitForSelector("#rail-main .rail-item");
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings && typeof findHits === "function");
  // window.__settingsPatch changes what the engine's settings say, as a policy would.
  await page().evaluate(() => {
    const real = window.__TAURI__.core.invoke;
    window.__TAURI__.core.invoke = async (cmd, args) => (cmd === "rpc" && args.method === "app_settings" && window.__settingsPatch
      ? window.__settingsPatch(JSON.parse(JSON.stringify(await real(cmd, args)))) : real(cmd, args));
  });
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  world = {};
  await page().evaluate(() => { document.getElementById("palette")?.remove(); closeDialog(); go("home"); });
});

async function shot(name) {
  if (!SHOTS) return;
  await animationsDone(page());
  await page().screenshot({ path: path.join(SHOTS, name) });
}
async function find(text) {
  await page().keyboard.press("Control+k");
  await bar().waitFor();
  if (text) await page().keyboard.type(text);
}
async function close() {
  if (await bar().count()) await page().keyboard.press("Escape");
}
// Read main.sales in Workspaces > Databricks > Catalog, as a person would: open the catalog, then the schema.
async function readUnityCatalog() {
  await page().evaluate(() => {
    Object.assign(ucState, { open: {}, lists: {}, pick: null, detail: null, notice: null });
    dbxLastView = "databricks_catalog";
    go("databricks_catalog");
  });
  const node = (name) => page().locator(".uc-tree .uc-node-btn", { hasText: new RegExp(`^(▸ |▾ )?${name}$`) });
  await node("main").click();
  await node("sales").click();
  await node("orders").waitFor();
}
async function readSnowflake() {
  await page().evaluate(() => { Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null, notice: null }); go("snowflake_objects"); });
  const node = (name) => page().locator(".sf-tree .sf-node-btn", { hasText: new RegExp(`^(▸ |▾ )?${name}$`) });
  await node("SALES").click();
  await node("RAW").click();
  await node("ORDERS").waitFor();
}

test("before any list is read, the bar finds pages and says where tables come from", { skip }, async () => {
  await page().evaluate(() => findLists.lists.clear());
  await find("orders");
  assert.strictEqual(await page().locator("#palette input").getAttribute("placeholder"), "Find a page, command, table or item");
  assert.deepStrictEqual(await page().locator("#palette .palette-scopes .chip").allTextContents(),
    ["All", "This PC", "Fabric", "Databricks", "Snowflake", "Pages and commands"]);
  assert.strictEqual(await page().locator("#palette .palette-scopes .chip.on").textContent(), "All");
  assert.ok(!(await page().locator("#palette .palette-group").allTextContents()).some((g) => /Unity Catalog|Snowflake|OneLake/.test(g)));
  assert.match(await page().locator("#palette .palette-foot").textContent(), /Tables show here once you've opened them/);
  assert.strictEqual(await page().locator("#palette .palette-foot button").count(), 0, "nothing to read again");
  await close();
});

test("a Unity Catalog and a Snowflake list read on their pages are found, labelled by platform, and typing sends nothing", { skip }, async () => {
  await page().evaluate(() => findLists.lists.clear());
  await readUnityCatalog();
  await readSnowflake();
  await page().evaluate(() => go("home"));
  app.calls.length = 0;
  await find("orders");
  const groups = await page().locator("#palette .palette-group").allTextContents();
  assert.ok(groups.includes("Databricks: Unity Catalog") && groups.includes("Snowflake"), groups.join(" | "));
  const all = await rows();
  assert.ok(all.includes("main.sales.ordersManaged table · devDatabricks"), all.join(" | "));
  assert.ok(all.includes("main.sales.v_ordersView · devDatabricks"), all.join(" | "));
  assert.ok(all.includes("SALES.RAW.ORDERSTable · ANALYST roleSnowflake"), all.join(" | "));
  assert.ok(all.includes("SALES.RAW.V_ORDERSView · ANALYST roleSnowflake"), all.join(" | "));
  assert.ok(!all.some((r) => /customers|LINEITEM/i.test(r)), "only names that match");
  // The exact name comes before a longer one on its platform.
  const dbx = all.filter((r) => r.endsWith("Databricks"));
  assert.match(dbx[0], /^main\.sales\.orders/);
  assert.match(await page().locator("#palette .palette-foot").textContent(),
    /Searches the lists this PC already read\. Nothing is sent as you type\..*Unity Catalog: just now.*Snowflake: just now.*Read lists again/);
  const sent = app.calls.map((c) => c.method).filter((m) => !["list_notebooks", "app_settings", "readiness_check"].includes(m));
  assert.deepStrictEqual(sent, [], `typing sent ${sent.join(", ")}`);
  await shot("pb149-find-all.png");
  await close();
});

test("a chip keeps one platform, and This PC and Pages and commands keep theirs", { skip }, async () => {
  await find("orders");
  await page().locator("#palette .palette-scopes .chip", { hasText: /^Snowflake$/ }).click();
  assert.strictEqual(await page().locator("#palette .palette-scopes .chip.on").getAttribute("aria-pressed"), "true");
  assert.deepStrictEqual(await page().locator("#palette .palette-group").allTextContents(), ["Snowflake"]);
  assert.strictEqual(await page().evaluate(() => document.activeElement?.getAttribute("aria-label")), "Command bar", "focus goes back to the box");
  await page().locator("#palette .palette-scopes .chip", { hasText: /^This PC$/ }).click();
  assert.deepStrictEqual(await rows(), ["Orders cleanup"]);
  await page().locator("#palette .palette-scopes .chip", { hasText: /^Pages and commands$/ }).click();
  assert.ok((await rows()).every((r) => !/Databricks|Snowflake$/.test(r)));
  await page().locator("#palette .palette-scopes .chip", { hasText: /^Databricks$/ }).click();
  await page().keyboard.press("Control+a");
  await page().keyboard.press("Backspace");
  assert.strictEqual(await page().locator("#palette .palette-empty").textContent(), "Type to find a table or item on Databricks.");
  await close();
});

test("Enter opens a Unity Catalog table on its page; Shift+Enter opens a SQL tab on its warehouse", { skip }, async () => {
  await find("main.sales.orders");
  assert.match((await rows())[0], /^main\.sales\.orders/);
  // Pages and actions come first; move to the hit.
  const at = await page().evaluate(() => paletteItems(document.querySelector("#palette input").value).findIndex((i) => i.label === "main.sales.orders"));
  for (let i = 0; i < at; i++) await page().keyboard.press("ArrowDown");
  assert.strictEqual(await page().locator("#palette .palette-item.on").getAttribute("title"), "Enter: Open. Shift+Enter: Open in SQL editor");
  app.calls.length = 0;
  await page().keyboard.press("Enter");
  await page().locator(".uc-detail h2").waitFor();
  assert.strictEqual(await page().evaluate(() => state.view), "databricks_catalog");
  assert.strictEqual(await page().locator(".uc-detail h2").textContent(), "main.sales.orders");
  assert.match(await page().locator(".uc-node.on").textContent(), /orders/);
  assert.deepStrictEqual(calls("databricks_catalog_item"), [{ connection: "cli:dev", catalog: "main", schema: "sales", name: "orders", volume: false }]);
  await page().evaluate(() => go("home"));
  await find("main.sales.customers");
  const at2 = await page().evaluate(() => paletteItems(document.querySelector("#palette input").value).findIndex((i) => i.label === "main.sales.customers"));
  for (let i = 0; i < at2; i++) await page().keyboard.press("ArrowDown");
  app.calls.length = 0;
  await page().keyboard.press("Shift+Enter");
  await page().waitForFunction(() => state.view === "query");
  assert.deepStrictEqual(calls("platform_sql_select"), [{ connection: "cli:dev", parts: ["main", "sales", "customers"] }]);
  assert.strictEqual(await page().evaluate(() => sqlPage.tabs[sqlPage.active].sql), "SELECT * FROM main.sales.customers LIMIT 100;");
});

test("a volume has no SQL tab, and Open in SQL editor is a button beside a table for the mouse", { skip }, async () => {
  await find("landing");
  const hit = await page().evaluate(() => paletteItems("landing").find((i) => i.label === "main.sales.landing"));
  assert.ok(hit && !hit.alt, "a volume has no SQL action");
  await page().keyboard.press("Control+a");
  await page().keyboard.type("customers");
  const alt = page().locator("#palette .palette-row", { hasText: "main.sales.customers" }).locator(".palette-alt");
  assert.strictEqual(await alt.textContent(), "Open in SQL editor");
  assert.strictEqual(await alt.getAttribute("tabindex"), "-1");
  await close();
});

test("Enter opens a Snowflake table on its page, with its database and schema open", { skip }, async () => {
  await page().evaluate(() => Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null }));
  await find("SALES.RAW.ORDERS");
  const at = await page().evaluate(() => paletteItems(document.querySelector("#palette input").value).findIndex((i) => i.label === "SALES.RAW.ORDERS"));
  for (let i = 0; i < at; i++) await page().keyboard.press("ArrowDown");
  app.calls.length = 0;
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => state.view === "snowflake_objects" && sfState.detail);
  assert.deepStrictEqual(await page().evaluate(() => sfState.pick), { database: "SALES", schema: "RAW", name: "ORDERS", view: false });
  const kinds = calls("snowflake_objects").map((p) => p.kind).sort();
  assert.deepStrictEqual(kinds, ["databases", "schemas", "tables", "views"], "the tree is read again to show it, as clicks would");
  assert.match(await page().locator(".sf-tree").textContent(), /SALES.*RAW.*ORDERS/);
});

test("the OneLake catalog's items and lakehouse tables are found once the catalog is open, and Enter opens it there", { skip }, async () => {
  await page().evaluate(() => { state.user = "dana@contoso.com"; workspacesForAccount(); go("onelake"); });
  await page().waitForFunction(() => catalogPage.tables && catalogPage.readAt);
  await page().evaluate(() => go("home"));
  await find("orders");
  const all = await rows();
  assert.ok(all.includes("orders_silverTable · Sales Dev / lh_silver / dboFabric"), all.join(" | "));
  assert.ok(all.includes("Orders loadNotebook · Sales Dev" + "Fabric"), all.join(" | "));
  assert.match(await page().locator("#palette .palette-foot").textContent(), /OneLake: just now/);
  const at = await page().evaluate(() => paletteItems(document.querySelector("#palette input").value).findIndex((i) => i.label === "orders_silver"));
  for (let i = 0; i < at; i++) await page().keyboard.press("ArrowDown");
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => state.view === "onelake");
  assert.deepStrictEqual(await page().evaluate(() => [catalogPage.query, catalogPage.open.has("lh1")]), ["orders_silver", true]);
  // A change of Fabric account drops the catalog, and with it what Find found there.
  await page().evaluate(() => { state.user = "lee@contoso.com"; workspacesForAccount(); go("home"); });
  assert.deepStrictEqual(await page().evaluate(() => findHits("fabric", "orders", 6)), []);
});

test("Read lists again sends the same reads, keeps a list that fails, and finds a renamed table", { skip }, async () => {
  await page().evaluate(() => findLists.lists.clear());
  await readUnityCatalog();
  await page().evaluate(() => go("home"));
  world.renamed = true;
  await find("orders");
  app.calls.length = 0;
  await page().locator("#palette .palette-foot button", { hasText: "Read lists again" }).click();
  await page().waitForFunction(() => !findLists.reading && document.querySelector("#palette .palette-foot button")?.textContent === "Read lists again");
  const reads = calls("databricks_catalog");
  assert.deepStrictEqual(reads.map((p) => p.kind).sort(), ["tables", "volumes"]);
  assert.ok(reads.every((p) => p.connection === "cli:dev" && p.catalog === "main" && p.schema === "sales"), JSON.stringify(reads));
  assert.ok((await rows()).some((r) => r.startsWith("main.sales.orders_daily")), "the list read again is searched");
  world.ucFails = true;
  await page().locator("#palette .palette-foot button", { hasText: "Read lists again" }).click();
  await page().waitForFunction(() => !findLists.reading);
  await page().waitForFunction(() => /couldn't be read again\. They keep what was read before\./.test(document.getElementById("announce").textContent));
  assert.ok((await rows()).some((r) => r.startsWith("main.sales.orders_daily")), "a failed read keeps the list");
  await close();
});

test("Read lists again keeps the later pages of a Snowflake list read page by page", { skip }, async () => {
  await page().evaluate(() => findLists.lists.clear());
  world.paged = true;
  await readSnowflake();
  await page().locator(".sf-tree .sf-node-btn", { hasText: /^More…$/ }).first().click();
  await page().locator(".sf-tree .sf-node-btn", { hasText: /^PART_ORDERS$/ }).waitFor();
  await page().evaluate(() => go("home"));
  await find("PART_ORDERS");
  assert.ok((await rows()).some((r) => r.startsWith("SALES.RAW.PART_ORDERS")), "the second page is found");
  app.calls.length = 0;
  await page().locator("#palette .palette-foot button", { hasText: "Read lists again" }).click();
  await page().waitForFunction(() => !findLists.reading && document.querySelector("#palette .palette-foot button")?.textContent === "Read lists again");
  assert.ok(calls("snowflake_objects").every((p) => p.after === ""), "Read lists again reads each list's first page");
  assert.ok((await rows()).some((r) => r.startsWith("SALES.RAW.PART_ORDERS")), "the second page read before is kept");
  await close();
});

test("a connection Settings points at another workspace drops what it read", { skip }, async () => {
  await page().evaluate(() => findLists.lists.clear());
  await readUnityCatalog();
  world.host = OTHER;
  // The Catalog page reads the connections again on each visit, as after an edit in Settings.
  await page().evaluate(() => go("databricks_catalog"));
  await page().waitForFunction(() => ucState.conns?.[0]?.host === "https://adb-9999999999999999.9.azuredatabricks.net");
  assert.deepStrictEqual(await page().evaluate(() => findHits("databricks", "orders", 6)), []);
});

test("with preview features hidden, the bar is the command bar it was", { skip }, async () => {
  await page().evaluate(() => { state.settings.show_preview = { ...state.settings.show_preview, value: false }; });
  try {
    await find("orders");
    assert.strictEqual(await page().locator("#palette input").getAttribute("placeholder"), "Search pages, actions, notebooks, workspaces and entities");
    assert.strictEqual(await page().locator("#palette .palette-scopes").count(), 0);
    assert.strictEqual(await page().locator("#palette .palette-foot").count(), 0);
    assert.ok((await rows()).every((r) => !/Databricks$|Snowflake$|Fabric$/.test(r)));
    await close();
  } finally {
    await page().evaluate(() => { state.settings.show_preview = { ...state.settings.show_preview, value: true }; });
  }
});

test("Find tables on every platform in Settings > Preview features turns it off and on", { skip }, async () => {
  await page().evaluate(() => go("settings"));
  const toggle = page().locator('input[aria-label="Find tables on every platform"]');
  await toggle.waitFor({ state: "attached" });
  assert.ok(await toggle.isChecked());
  try {
    await toggle.dispatchEvent("click");
    await page().waitForFunction(() => state.settings.find_platforms?.value === false);
    await page().evaluate(() => go("home"));
    await find("orders");
    assert.strictEqual(await page().locator("#palette input").getAttribute("placeholder"), "Search pages, actions, notebooks, workspaces and entities");
    assert.strictEqual(await page().locator("#palette .palette-scopes").count(), 0);
    await close();
  } finally {
    await page().evaluate(() => saveSettings({ find_platforms: true }));
    await page().waitForFunction(() => state.settings.find_platforms?.value === true);
  }
  await find("orders");
  assert.strictEqual(await page().locator("#palette input").getAttribute("placeholder"), "Find a page, command, table or item");
  await close();
});

test("when the find_platforms policy turns it off, the switch is fixed and the bar finds pages and commands only", { skip }, async () => {
  await page().evaluate(() => {
    window.__settingsPatch = (s) => { s.find_platforms = { value: false, source: "policy" }; return s; };
    go("settings");
  });
  try {
    await page().waitForFunction(() => state.settings.find_platforms?.source === "policy");
    const toggle = page().locator('input[aria-label="Find tables on every platform"]');
    await toggle.waitFor({ state: "attached" });
    assert.ok(!(await toggle.isChecked()));
    assert.ok(await toggle.isDisabled());
    await page().evaluate(() => go("home"));
    await find("orders");
    assert.strictEqual(await page().locator("#palette .palette-scopes").count(), 0);
    assert.ok((await rows()).every((r) => !/Databricks$|Snowflake$|Fabric$/.test(r)));
    await close();
  } finally {
    await page().evaluate(() => { window.__settingsPatch = null; go("settings"); });
    await page().waitForFunction(() => state.settings.find_platforms?.source !== "policy");
  }
});
