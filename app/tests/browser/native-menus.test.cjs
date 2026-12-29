// Native menus (Preview, native.js; docs/native-commands.md), against the real engine's inventory: under a
// platform skin the Create page shows that platform's New menu in its words and order; a command
// KratosForge has runs, a greyed-out one stays focusable and opens a note that Esc closes, the exclusive
// mark is there, inventory text goes in as text, and the KratosForge skin or Preview off shows nothing.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["app_settings", "skins_list", "native_commands_list"], viewport: { width: 1440, height: 900 },
    mocks: { readiness_check: () => [] } });
  await page().evaluate(() => loadSettings());
  await page().waitForFunction(() => (skinState.list || []).length >= 4);
  await page().evaluate(() => { state.settings.show_preview = { ...(state.settings.show_preview || {}), value: true }; });
});
after(async () => { if (app) await app.close(); });

async function createIn(skin) {
  await page().evaluate((skin) => {
    state.settings.ui_skin = { ...(state.settings.ui_skin || {}), value: skin };
    applySkin();
    go("create");
  }, skin);
  if (skin !== "kratosforge") await page().waitForSelector(".native-menu");
}
const groups = () => page().$$eval(".native-group h3", (hs) => hs.map((x) => x.textContent));
const items = (sel = ".native-item") => page().$$eval(sel, (bs) => bs.map((b) => b.querySelector(".native-label").textContent));
const shot = async (name) => {
  if (!SHOTS) return;
  await page().mouse.move(0, 0);
  await page().locator(".native-menu").screenshot({ path: path.join(SHOTS, `native-menus-${name}.png`) });
};

test("the KratosForge skin's Create page has no platform menu", { skip }, async () => {
  await createIn("kratosforge");
  await page().waitForSelector("text=Data engineering");
  assert.strictEqual(await page().$(".native-menu"), null);
});

test("Fabric's New item menu: its groups, names and order, with what isn't here greyed out", { skip }, async () => {
  await createIn("fabric");
  assert.match(await page().textContent("#native-new-title"), /^New item/);
  assert.deepStrictEqual(await groups(), ["Get data", "Store data", "Prepare data", "Analyze and train data", "Track data", "Visualize data", "Develop data"]);
  const store = await page().$$eval(".native-group:nth-child(2) .native-label", (ls) => ls.map((l) => l.textContent));
  assert.deepStrictEqual(store, ["Eventhouse", "Lakehouse", "SQL database", "Warehouse"]);
  const greyed = await items('.native-item[aria-disabled="true"]');
  assert.ok(greyed.includes("Warehouse") && greyed.includes("Eventstream"), greyed.join());
  const built = await items('.native-item:not([aria-disabled])');
  assert.deepStrictEqual(built.sort(), ["Copy job", "Dataflow Gen2", "Lakehouse", "Notebook", "Notebook from a template", "Pipeline"]);
  // The exclusive carries the wolf-and-forge mark and says so to a screen reader.
  const ex = await page().$('[data-native="fabric.new_item.notebook_from_template"]');
  assert.ok(await ex.$("img.native-wolf"));
  assert.match(await ex.textContent(), /KratosForge exclusive/);
  await shot("fabric");
  assert.deepStrictEqual(app.errors, []);
});

test("a greyed-out command stays focusable; Enter opens its note and Esc closes it, keeping focus", { skip }, async () => {
  await createIn("fabric");
  const wh = '[data-native="fabric.new_item.warehouse"]';
  await page().focus(wh);
  await page().keyboard.press("Enter");
  await page().waitForSelector(".native-note");
  assert.strictEqual(await page().getAttribute(wh, "aria-expanded"), "true");
  const note = await page().textContent(".native-note p");
  assert.strictEqual(note, "Not yet in KratosForge. Warehouse is in Microsoft Fabric, and KratosForge doesn't have it yet.");
  assert.ok(await page().$('.native-note button:has-text("About Warehouse in Microsoft Fabric")'));
  assert.ok(await page().evaluate((s) => document.activeElement === document.querySelector(s), wh));
  await page().keyboard.press("Escape");
  await page().waitForFunction(() => !document.querySelector(".native-note"));
  assert.strictEqual(await page().getAttribute(wh, "aria-expanded"), "false");
  assert.ok(await page().evaluate((s) => document.activeElement === document.querySelector(s), wh));
});

test("the docs link opens the platform's own page through the app", { skip }, async () => {
  await createIn("fabric");
  await page().evaluate(() => { window.__opened = []; window.__TAURI__.core.invoke = ((orig) => (cmd, args) => {
    if (cmd === "open_link") { window.__opened.push(args.url); return Promise.resolve(); } return orig(cmd, args); })(window.__TAURI__.core.invoke); });
  await page().click('[data-native="fabric.new_item.warehouse"]', { force: true });  // aria-disabled, still tappable
  await page().click('.native-note button');
  const opened = await page().evaluate(() => window.__opened);
  assert.strictEqual(opened.length, 1);
  assert.match(opened[0], /^https:\/\/learn\.microsoft\.com\//);
});

test("a built command runs; its mark opens what partly supported means", { skip }, async () => {
  await createIn("fabric");
  await page().click('[data-native-mark="fabric.new_item.pipeline"]');
  assert.strictEqual(await page().textContent(".native-note p"), "Opens a pipeline that exists in Fabric. It can't create a new one.");
  await page().click('[data-native="fabric.new_item.copy_job"]');
  await page().waitForFunction(() => state.view === "pipelines" && plPage.area === "copyjobs");
});

test("Databricks + New and Snowflake Add New use their own words", { skip }, async () => {
  await createIn("databricks");
  assert.match(await page().textContent("#native-new-title"), /^\+ New/);
  const dbx = await items();
  assert.deepStrictEqual(dbx.slice(0, 5), ["Notebook", "Query", "Dashboard", "Alert", "Job"]);
  assert.strictEqual(await page().getAttribute('[data-native="databricks.new_item.job"]', "aria-disabled"), "true");
  await shot("databricks");
  await createIn("snowflake");
  assert.match(await page().textContent("#native-new-title"), /^Add New/);
  assert.deepStrictEqual(await items(), ["SQL File", "File", "Folder", "Upload Files", "Upload Folder"]);
  await shot("snowflake");
});

test("inventory text goes in as text, never as markup", { skip }, async () => {
  await page().evaluate(() => {
    nativeState.data = { commands: [{ id: "fabric.new_item.x", platform: "fabric", surface: "new_item", menu: ["G", "<img src=x onerror=window.__x=1>"],
      order: 1, native: { doc: "javascript:alert(1)" }, kf: { state: "native_missing", gap: "NPG-0001" } }] };
    nativeState.open = "fabric.new_item.x";
    state.settings.ui_skin.value = "fabric"; go("create");
  });
  await page().waitForSelector(".native-note");
  assert.strictEqual(await page().evaluate(() => window.__x), undefined);
  assert.strictEqual(await page().$(".native-menu img:not(.native-wolf)"), null);
  assert.strictEqual(await page().$(".native-note button"), null, "a doc that isn't https gets no link");
  await page().evaluate(() => { nativeState.data = null; nativeState.open = null; });
});

test("preview features turned off by policy hide the platform menu", { skip }, async () => {
  // Only a policy turns preview features off now (WR-1375).
  await page().evaluate(() => { state.settings.show_preview = { value: false, source: "policy" }; });
  await createIn("kratosforge");
  await page().evaluate(() => { state.settings.ui_skin.value = "fabric"; applySkin(); go("create"); });
  await page().waitForSelector("text=Data engineering");
  assert.strictEqual(await page().$(".native-menu"), null);
  await page().evaluate(() => { state.settings.show_preview = { value: true }; });
});

test("the menu has no accessibility findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await createIn("fabric");
  await page().click('[data-native="fabric.new_item.warehouse"]', { force: true });  // aria-disabled, still tappable
  const found = await axeFindings(page(), ".native-menu");
  assert.deepStrictEqual(found, []);
});

// ---------- the notebook's Run menu ----------
async function notebookIn(skin) {
  await page().evaluate((skin) => {
    state.settings.ui_skin = { ...(state.settings.ui_skin || {}), value: skin };
    applySkin();
    loadIntoState({ name: "Orders", cells: [{ type: "code", cell_id: "c1", source: "a = 1", meta: {} }, { type: "code", cell_id: "c2", source: "b = 2", meta: {} }] });
    state.ribbonTab = "run";
    go("notebook");
  }, skin);
  await page().waitForSelector(".ribbon .toolbar button");
}
const runTab = () => page().$$eval(".ribbon .toolbar > button", (bs) => bs.map((b) => b.textContent.trim()));
const openRunMenu = async () => {
  await page().click('[data-menu-key="native-run-menu"]');
  await page().waitForSelector("#menu");
  return page().$$eval("#menu > *", (els) => els.map((e) => (e.classList.contains("info") ? `# ${e.textContent}` : `${e.classList.contains("native-sub") ? "  " : ""}${e.querySelector(".native-label")?.textContent}`)));
};

test("KratosForge's Run tab keeps its own names and has no platform menu", { skip }, async () => {
  await notebookIn("kratosforge");
  const names = await runTab();
  assert.ok(names.includes("Run all above") && names.includes("Run cell and below"), names.join());
  assert.strictEqual(await page().$('[data-menu-key="native-run-menu"]'), null);
});

test("Fabric's Run tab takes Fabric's name only for a checked command; its menu follows Fabric's order", { skip }, async () => {
  await notebookIn("fabric");
  const names = await runTab();
  // Cancel all is partly supported, so it takes Fabric's name; Run cells above/below aren't verified yet.
  for (const n of ["Cancel all", "Fabric commands", "Run all above", "Run cell and below"]) assert.ok(names.includes(n), `${n} in ${names.join()}`);
  assert.ok(!names.includes("Run cells above") && !names.includes("Cancel"));
  const menu = await openRunMenu();
  assert.deepStrictEqual(menu.slice(0, 8), ["Version history", "# Run", "Run all", "  Run cells above", "  Run cells below", "Cancel all", "Stop session", "# Cell"]);
  const k = menu.indexOf("# KratosForge");
  assert.deepStrictEqual(menu.slice(k), ["# KratosForge", "Validate", "Prove", "Publish to OneLake", "Run in Fabric"].filter((n) => menu.includes(n)), "KratosForge's own and connected commands come last");
  assert.ok(await page().$('#menu [data-native="fabric.notebook.validate"] img.native-wolf'));
  await page().keyboard.press("Escape");
  assert.deepStrictEqual(app.errors, []);
});

test("a greyed-out notebook command explains itself in a toast that stays, with the platform's page", { skip }, async () => {
  await notebookIn("fabric");
  await openRunMenu();
  const mode = '#menu [data-native="fabric.notebook.mode_switcher"]';
  assert.strictEqual(await page().getAttribute(mode, "aria-disabled"), "true");
  await page().click(mode, { force: true });
  await page().waitForSelector("#toast:not([hidden]) .toast-action");
  assert.match(await page().textContent("#toast"), /^Not yet in KratosForge\. Develop, Run only, Edit, View is in Microsoft Fabric/);
  assert.match(await page().textContent("#toast .toast-action"), /^About .* in Microsoft Fabric$/);
  await page().evaluate(() => toastClose());
});

test("a menu command runs what its button runs", { skip }, async () => {
  await notebookIn("fabric");
  await page().evaluate(() => { window.__ran = []; window.runBelow = () => window.__ran.push("below"); });
  await openRunMenu();
  await page().click('#menu [data-native="fabric.notebook.run_cells_below"]');
  assert.deepStrictEqual(await page().evaluate(() => window.__ran), ["below"]);
});

test("Databricks: Interrupt execution, and Run cell and below until it's checked", { skip }, async () => {
  await notebookIn("databricks");
  const names = await runTab();
  for (const n of ["Interrupt execution", "Run cell and below", "Databricks commands"]) assert.ok(names.includes(n), `${n} in ${names.join()}`);
  const menu = await openRunMenu();
  assert.ok(menu.includes("Clear state and run all") && menu.includes("Run all above"), menu.join());
  await page().keyboard.press("Escape");
  await shotRun("databricks");
});

async function shotRun(name) {
  if (!SHOTS) return;
  await page().mouse.move(0, 0);
  await page().locator(".ribbon").screenshot({ path: path.join(SHOTS, `native-run-${name}.png`) });
}

test("the open Run menu has no accessibility findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await notebookIn("fabric");
  await openRunMenu();
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "native-run-fabric.png"), clip: { x: 0, y: 0, width: 1000, height: 640 } });
  assert.deepStrictEqual(await axeFindings(page(), "#menu"), []);
  await page().keyboard.press("Escape");
});
