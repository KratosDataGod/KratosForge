// Forge Blocks (forge-blocks.js, Preview) against the real engine: the notebook's Blocks tab configures a
// block and inserts its cells, Save to my library keeps it, the Library page lists it with its status,
// and an imported asset is marked read-before-running and shows its code before Insert adds it.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const ENGINE = ["app_settings", "save_app_settings", "skins_list", "forge_blocks_catalog", "forge_block_describe",
  "forge_block_generate", "forge_library_list", "forge_library_get", "forge_library_save_block", "forge_library_favorite",
  "forge_library_import", "forge_library_copy", "academy_catalog", "forge_lesson_open", "open_notebook", "forge_lesson_info",
  "forge_lesson_check", "forge_library_save_cells"];

async function openNotebook() {
  await page().evaluate(() => {
    loadIntoState({ name: "Blocks", cells: [{ type: "code", cell_id: "c1", source: "customers = load()", meta: {} }] });
    go("notebook");
  });
  await page().locator(".cell").first().waitFor();
}

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { save_notebook: () => ({ saved: true }), notebook_syntax: () => [], git_repos: () => ({ repos: [] }) } });
  await page().evaluate(() => loadSettings());
  await page().evaluate(() => saveSettings({ show_preview: true }));
});
after(async () => { if (app) await app.close(); });

test("the Blocks tab configures a block, shows its code and inserts it as two cells", { skip }, async () => {
  await openNotebook();
  await page().evaluate(() => { state.showExplorer = true; state.explorerTab = "blocks"; renderNotebook(); });
  const explorer = page().locator(".fb-explorer");
  await explorer.getByLabel("Search blocks").fill("required");
  await explorer.getByRole("button", { name: /Check required fields/ }).click();
  const pane = page().getByRole("complementary", { name: "Configure block" });
  await pane.getByText("This PC: verified").waitFor();
  // keyboard users land in the pane, and arrowing through engines keeps focus on the Engine select
  const focused = () => page().evaluate(() => document.activeElement?.closest(".fbpane") ? document.activeElement.tagName : "outside");
  assert.strictEqual(await focused(), "SELECT");
  const engines = await pane.getByLabel("Engine").locator("option").count();
  if (engines > 1) {
    await page().keyboard.press("ArrowDown");
    assert.strictEqual(await focused(), "SELECT");
    await page().keyboard.press("ArrowUp");
    assert.strictEqual(await focused(), "SELECT");
  }
  await pane.getByText("Fabric: not run yet").waitFor();
  await pane.locator(".fb-code").getByText("Fix the settings above").waitFor();  // no columns yet
  await pane.getByLabel(/^Data/).fill("customers");
  await pane.getByLabel(/^Required columns/).fill("customer_id, email");
  await pane.locator(".fb-code").getByText("required = ['customer_id', 'email']").waitFor();
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".fbpane"), []);
  await pane.getByRole("button", { name: "Insert cells" }).click();
  const cells = await page().evaluate(() => state.notebook.cells.map((c) => [c.type, c.source.split("\n")[0]]));
  assert.strictEqual(cells.length, 3);
  assert.strictEqual(cells[1][0], "markdown");
  assert.match(cells[2][1], /^# kratosforge:block id=quality\.required_fields version=1\.0\.0 engine=polars /);
  // focus lands on the added cell, and Close the block returns it to that block in the list
  assert.ok(await page().evaluate(() => document.activeElement?.dataset?.cell === String(state.selected)));
  await pane.getByRole("button", { name: "Close the block" }).click();
  assert.ok(await page().evaluate(() => document.activeElement?.dataset?.block === "quality.required_fields"));
  await explorer.getByRole("button", { name: /Check required fields/ }).click();
  await pane.getByLabel(/^Data/).fill("customers");
  await pane.getByLabel(/^Required columns/).fill("customer_id, email");
  await pane.locator(".fb-code").getByText("required = ['customer_id', 'email']").waitFor();
});

test("Save to my library keeps the block, and the Library lists, favorites and shows it", { skip }, async () => {
  const pane = page().getByRole("complementary", { name: "Configure block" });
  await pane.getByRole("button", { name: "Save to my library" }).click();
  const dialog = page().getByRole("dialog", { name: "Save to a library" });
  await dialog.getByLabel("Name").fill("Customer required fields");
  if (axeSource) {
    // axe covers dialogs: forge-blocks.js:fbSaveBlock
    assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
  }
  await dialog.getByRole("button", { name: "Save" }).click();
  await page().getByText("Saved Customer required fields to My library.").waitFor();
  await page().evaluate(() => go("forgeLibrary"));
  const row = page().locator("tr", { hasText: "Customer required fields" });
  await row.getByText("Up to date").waitFor();
  await row.getByText("quality.required_fields").waitFor();
  await row.getByRole("button", { name: "Favorite Customer required fields" }).click();
  await page().locator("tr", { hasText: "Customer required fields" }).getByRole("button", { name: "Unfavorite Customer required fields" }).waitFor();
  assert.match(await page().evaluate(() => document.activeElement?.getAttribute("aria-label") || ""), /^Unfavorite Customer required fields$/);
  await page().getByLabel("Favorites only").check();
  await page().locator("tr", { hasText: "Customer required fields" }).waitFor();
  assert.ok(await page().evaluate(() => document.activeElement?.dataset?.fkey === "favorites"));
  await page().getByLabel("Favorites only").uncheck();
  await page().locator("tr", { hasText: "Customer required fields" }).getByRole("button", { name: "View code" }).click();
  const view = page().getByRole("dialog", { name: "Customer required fields" });
  await view.getByText("required = ['customer_id', 'email']").waitFor();
  if (axeSource) {
    // axe covers dialogs: forge-blocks.js:fbView
    assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
  }
  await view.getByRole("button", { name: "Close" }).first().click();
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".fb-library"), []);
  await page().getByRole("tab", { name: /Standard blocks/ }).click();
  await page().locator("tr", { hasText: "Build a hash key" }).or(page().locator("tr", { hasText: "hash" })).first().waitFor();
});

test("an imported asset is marked read before running, and Insert shows its code first", { skip }, async () => {
  const text = await page().evaluate(async () => {
    const list = await rpc("forge_library_list", { place: "mine" });
    const a = await rpc("forge_library_get", { place: "mine", asset_id: list.assets[0].id });
    return JSON.stringify({ ...a, name: "From a colleague", trusted: true, origin: "personal" });
  });
  await page().evaluate(async (text) => { await rpc("forge_library_import", { place: "mine", text }); fbs.lib.standard = false; renderForgeLibrary(); }, text);
  const row = page().locator("tr", { hasText: "From a colleague" });
  await row.getByText("Imported: read before running").waitFor();
  await openNotebook();
  await page().evaluate(() => go("forgeLibrary"));
  await page().locator("tr", { hasText: "From a colleague" }).getByRole("button", { name: "Insert" }).click();
  const dialog = page().getByRole("dialog", { name: "Read before inserting: From a colleague" });
  await dialog.getByText("required = ['customer_id', 'email']").waitFor();
  if (axeSource) {
    // axe covers dialogs: forge-blocks.js:fbInsertAsset
    assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
  }
  await dialog.getByRole("button", { name: "Insert" }).click();
  await page().waitForFunction(() => state.view === "notebook" && state.notebook.cells.length === 3);
});

test("an Academy SQL exercise opens as a notebook whose Exercise pane checks the answer cell", { skip }, async () => {
  const name = await page().evaluate(async () => {
    const ex = (await rpc("academy_catalog")).packs.flatMap((p) => p.exercises.map((e) => ({ ...e, pack: p.pack.id })))
      .find((e) => e.adapter === "duckdb_lab" && e.status !== "draft");
    if (forgeLessonButton({ ...ex, adapter: "quiz" }, ex.pack) !== null) throw new Error("button shown for a quiz");
    if (!forgeLessonButton(ex, ex.pack)) throw new Error("no Open in notebook button");
    const nb = await rpc("forge_lesson_open", { pack_id: ex.pack, exercise_id: ex.id });
    fbs.open = false;
    await openNotebook(nb.name);
    return nb.name;
  });
  const pane = page().getByRole("complementary", { name: "Exercise" });
  await pane.getByRole("button", { name: "Check my work" }).waitFor();
  assert.strictEqual(await page().evaluate(() => state.notebook.cells.length), 3);
  await pane.getByText("Fabric", { exact: true }).waitFor();
  assert.ok(await pane.getByRole("button", { name: "Save to my library" }).isDisabled());
  await pane.getByRole("button", { name: "Check my work" }).click();
  await pane.getByText(/^Not yet: \d+ of \d+ checks pass\.$/).waitFor();  // the starter SQL isn't the answer
  assert.ok(await pane.getByRole("button", { name: "Check my work" }).evaluate((b) => b === document.activeElement));
  await page().waitForFunction(() => /^Not yet: \d+ of \d+ checks pass\.$/.test(document.getElementById("announce")?.textContent || ""));
  assert.ok(await pane.getByRole("button", { name: "Save to my library" }).isDisabled());
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".fl-pane"), []);
  await pane.getByRole("button", { name: "Hide the exercise pane" }).click();
  assert.strictEqual(await page().getByRole("complementary", { name: "Exercise" }).count(), 0);
  assert.ok(name);
});
