// The Semantic model tab (meta.js): paths the card tests don't walk. A long data dictionary shows its first rows
// and Show all for the rest; an Ossie file picked on this PC is previewed, and one over 20 MB is refused before
// anything reads it, in both Import from Ossie and Ossie file to TMDL; Share with your team says when the engine
// couldn't say what it would share, and Try again asks again; the semantic view card says to save the view's
// files first when the project has no model to make them from, and says when a view's files can't be read.
// Fabric and the engine are mocked.
const { test, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const PLAN = { layer: "gold", layers: ["gold"], name: "SM_Gold", workspace_name: "Sales Test", workspace_id: "ws",
  lakehouse: "LH_Gold", existing: { id: "m1", url: "https://app.fabric.microsoft.com/x" },
  tables: [{ name: "fact_sales", entity: "gold.fact_sales", source: "dbo.fact_sales", kind: "fact" }], relationships: [] };
const YAML = "version: 0.2.0.dev0\nname: SM_Gold\ndatasets:\n- name: fact_sales\n  source: dbo.fact_sales\n";
const BIG = Buffer.alloc(20 * 1024 * 1024 + 1, 0x20);

const apps = [];
async function open(extra = {}) {
  const calls = [];
  const log = (name, answer) => (p) => { calls.push([name, p]); return typeof answer === "function" ? answer(p) : answer; };
  const app = await openApp({ mocks: {
    meta_model_plan: () => PLAN,
    meta_model_ossie_models: () => ({ env: "test", models: [{ id: "m1", name: "SM_Gold" }] }),
    meta_model_ossie_folders: () => ({ folders: [] }),
    meta_model_semantic_view_status: () => ({ views: [], folder: "semantic-views" }),
    meta_model_ossie_preview: log("preview", { env: "test", name: "SM_Gold", mode: "update", exists: true, removable: [],
      changes: [{ change: "add", kind: "table", object: "dim_channel", detail: "2 columns, 0 measures" }], report: [] }),
    meta_model_ossie_to_tmdl: log("to_tmdl", { confirm: { name: "SM_Gold", folder: "semantic/SM_Gold.SemanticModel", exists: false,
      counts: { tables: 1, columns: 1, measures: 0, relationships: 0, roles: 0, hierarchies: 0 }, files: ["semantic/SM_Gold.SemanticModel/definition/model.tmdl"],
      removed: [], report: [], unchanged: 0, removable: [], file_changes: [{ path: "definition/model.tmdl", change: "new" }], changes: [], token: "t0k" } }),
    ...extra,
  } });
  apps.push(app);
  await app.page.setViewportSize({ width: 1280, height: 1000 });
  await app.page.waitForFunction(() => typeof renderModelTab === "function" && !!document.querySelector(".rail-item"));
  await app.page.evaluate(async () => {
    await loadSettings();
    state.user = { name: "Chris" };
    Object.assign(state.meta, { env: "test", tab: "model" });
    state.view = "metadata";
    const body = document.createElement("div");
    body.id = "model-under-test";
    document.querySelector("main, #main, body").prepend(body);
    await renderModelTab(body);
  });
  return { app, page: app.page, calls };
}
after(async () => { for (const app of apps) await app.close(); });

const dictionary = (n) => {
  const items = Array.from({ length: n }, (_, i) => ({ table: "fact_sales", name: `col_${String(i).padStart(2, "0")}`, kind: "column",
    type: "int64", description: `Column ${i}.`, classification: "", hidden: false, entity: "gold.fact_sales" }));
  return { meta_model_dictionary: () => ({ layer: "gold", model: "SM_Gold", items, problem: null,
    counts: { tables: 1, tables_described: 1, columns: n, columns_described: n, measures: 0 } }) };
};

test("at the edge: 12 rows show whole with no Show all; 13 show 12 and Show all 13 rows", { skip }, async () => {
  for (const [n, shown, more] of [[12, 12, 0], [13, 12, 1]]) {
    const { page } = await open(dictionary(n));
    const out = page.locator("#model-under-test .dict-out");
    await out.locator("table").waitFor();
    assert.strictEqual(await out.locator("tbody tr").count(), shown, `${n} rows`);
    assert.strictEqual(await out.getByRole("button", { name: /^Show all/ }).count(), more, `${n} rows`);
    if (more) assert.strictEqual(await out.getByRole("button", { name: /^Show all/ }).textContent(), `Show all ${n} rows`);
  }
});

test("a long data dictionary shows its first 12 rows, and Show all shows the rest", { skip }, async () => {
  const { page } = await open(dictionary(20));
  const out = page.locator("#model-under-test .dict-out");
  await out.locator("table").waitFor();
  assert.strictEqual(await out.locator("tbody tr").count(), 12);
  const more = out.getByRole("button", { name: "Show all 20 rows" });
  await more.click();
  assert.strictEqual(await out.locator("tbody tr").count(), 20);
  assert.match(await out.locator("tbody tr").last().textContent(), /col_19/);
  assert.strictEqual(await more.count(), 0, "the button goes once everything shows");
});

for (const [card, button] of [["Import from Ossie", "Import from Ossie"], ["Ossie file to TMDL", "Ossie file to TMDL"]]) {
  test(`${card}: a file picked on this PC is read and checked; one over 20 MB is refused before it's read`, { skip }, async () => {
    const { app, page, calls } = await open();
    const method = card === "Import from Ossie" ? "preview" : "to_tmdl";
    await page.locator(`#model-under-test button:has-text('${button}')`).click();
    const dialog = page.locator(".dialog");
    const file = dialog.locator("input[aria-label='Ossie file']");
    const inProject = dialog.locator("input[aria-label='Ossie file in the project']");
    await inProject.fill("semantic/other.ossie.yaml");
    await file.setInputFiles({ name: "big.ossie.yaml", mimeType: "text/yaml", buffer: BIG });
    const refused = dialog.locator(".ossie-preview .error-text");
    await refused.waitFor();
    assert.strictEqual(await refused.textContent(), "The file is larger than 20 MB, so it isn't an Ossie model.");
    assert.deepStrictEqual(calls.filter(([n]) => n === method), [], "nothing is sent for a file that size");
    assert.strictEqual(await inProject.inputValue(), "semantic/other.ossie.yaml", "a refused file leaves the project path as it was");
    await file.setInputFiles({ name: "sales.ossie.yaml", mimeType: "text/yaml", buffer: Buffer.from(YAML) });
    await page.waitForFunction(() => !document.querySelector(".dialog .ossie-preview .error-text"));
    for (let i = 0; i < 100 && !calls.some(([n]) => n === method); i++) await page.waitForTimeout(50);
    const sent = calls.filter(([n]) => n === method);
    assert.strictEqual(sent.length, 1);
    assert.strictEqual(sent[0][1].text, YAML);
    assert.strictEqual(await inProject.inputValue(), "", "a file from this PC replaces the project path");
    assert.deepStrictEqual(app.errors, []);
  });
}

test("Share with your team: when the engine can't say what it would share, it says so, and Try again asks again", { skip }, async () => {
  let fail = true;
  const WOULD = { findings: 1, recommendations: 1, items: 1, workspaces: 1, shared: 0, confirm: "c0ffee", lakehouse: "LH_Optimize",
    connected: true, access: "write", request_id: "bpa-cov44", errors: 1, warnings: 0, text: "Adds 1 finding to LH_Optimize." };
  const { page, calls } = await open({
    meta_model_directlake_setup: () => ({ env: "test", sku: "F32", capacity_sku: "F32", skus: ["F32"] }),
    model_bpa_status: () => ({ model: "SM_Gold", model_id: "m1", env: "test", workspace_id: "ws", workspace_name: "Sales Test", version: "0.17.1",
      running: null, failed: null, last: { request_id: "bpa-cov44", checked_at: new Date().toISOString(), package: "semantic-link-labs", version: "0.17.1",
        no_tables: false, counts: { Error: 1, Warning: 0, Info: 0 }, findings: [{ severity: "Error", category: "Performance", rule: "Hide foreign keys",
          object_type: "Column", object: "'FactSales'[customer_sk]", description: "Foreign keys should be hidden.", url: "" }] } }),
    optimize_status: () => ({ allowed: true, active: { lakehouse_id: "l1", workspace_id: "w1", lakehouse_name: "LH_Optimize", access: "write" }, connections: [] }),
    model_bpa_share_preview: (p) => { calls.push(["preview", p]); if (fail) throw new Error("The central lakehouse didn't answer."); return WOULD; },
  });
  const card = page.locator("#model-under-test .bpa-card");
  const button = card.locator(".bpa-share-acts button");
  await page.waitForFunction(() => { const b = document.querySelector("#model-under-test .bpa-share-acts button"); return b && !b.disabled; });
  await button.click();
  const line = card.locator(".bpa-share-line");
  await line.locator('[role="alert"]').waitFor();
  assert.match(await line.textContent(), /^Couldn't share\..*The central lakehouse didn't answer\..*Nothing was shared\.Try again$/);
  assert.strictEqual(await page.locator(".dialog").count(), 0, "no dialog without the engine's words");
  fail = false;
  await line.getByRole("button", { name: "Try again" }).click();
  await page.locator(".dialog").waitFor();
  assert.match(await page.locator(".dialog").textContent(), /Share 1 finding to LH_Optimize\?/);
  assert.strictEqual(calls.filter(([n]) => n === "preview").length, 2);
});

test("the semantic view card says to save the view's files first when the project has no model to make them from", { skip }, async () => {
  const { page } = await open();
  const first = page.locator("#model-under-test .sv-first");
  await first.waitFor();
  assert.match(await first.textContent(), /^Save the view's files firstA view's files are made on this PC from a model kept in the project's folder, under semantic\/\./);
  assert.strictEqual(await first.locator("select").count(), 0, "no model to pick");
});

test("a semantic view whose files can't be read says which folder", { skip }, async () => {
  const { page } = await open({
    meta_model_ossie_folders: () => ({ folders: [{ path: "semantic/SM_Gold.SemanticModel", name: "SM_Gold" }] }),
    meta_model_semantic_view_status: (p) => { if (p.view_name) throw new Error("The folder is locked."); return { views: ["SM_Gold"], folder: "semantic-views" }; },
  });
  const said = page.locator("#model-under-test .sv-body p", { hasText: "Couldn't read" });
  await said.waitFor();
  assert.strictEqual(await said.textContent(), "Couldn't read semantic-views\\SM_Gold\\ in the project's folder.");
});
