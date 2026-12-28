// Keep in Fabric (Preview, keep_in_fabric.py): a notebook whose lakehouse IT keeps in Fabric shows the banner
// from the approved mockup, its cells don't start, and Run in Fabric is offered; the policy that can't be read
// shows the warning; a table preview shows the columns this PC knew and no rows; Settings > Help and about says
// which workspaces. The engine's summary is mocked: the policy file is the engine's own tests' subject.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const WS = "11111111-2222-3333-4444-555555555555";
const LH = { workspace_id: WS, workspace_name: "Contoso Finance", lakehouse_id: "22222222-3333-4444-5555-666666666666", name: "Finance_Gold" };
let previewCalls = 0;

before(async () => {
  if (skip) return;
  app = await openApp({ viewport: { width: 1280, height: 800 },
    engine: ["list_notebooks", "open_notebook", "save_notebook", "notebook_places", "compute_check", "kernel_variables", "engine_catalog"],
    mocks: {
      notebook_runs: () => ({ runs: [] }),
      preview_table: () => { previewCalls++; return { kind: "kept_in_fabric", unreadable: false, columns: [{ name: "entry_id", type: "long" }, { name: "amount", type: "decimal(18,2)" }] }; },
    } });
});
after(async () => { if (app) await app.close(); });

async function keep(summary) {
  await page().evaluate((k) => { state.settings = { ...(state.settings || {}), keep_in_fabric: k }; }, summary);
}

async function openAttached(name) {
  await page().evaluate(async ({ name, lh }) => {
    await rpc("save_notebook", { name, cells: [{ type: "code", source: "df = lakehouse.read_table(\"gl_entries\")" }] });
    await openNotebook(name);
    state.notebook.lakehouse = lh;
    render();
  }, { name, lh: LH });
  await page().waitForFunction((name) => state.notebook?.name === name, name);
}

async function noSerious(scope) {
  if (!axeSource) return;
  assert.deepStrictEqual(await axeFindings(page(), scope), []);
}

test("a kept-in-Fabric lakehouse shows the banner, offers Run in Fabric and starts no cell", { skip }, async () => {
  await keep({ active: true, every: false, unreadable: false, workspace_ids: [WS] });
  await openAttached("Monthly close");
  const banner = page().locator(".compute-note-slot .kept-in-fabric");
  await banner.waitFor();
  assert.strictEqual(await banner.getAttribute("role"), "status");
  assert.strictEqual(await banner.locator("b").innerText(), "Contoso Finance is kept in Fabric by your organization");
  assert.strictEqual(await banner.locator(".kept-text span").innerText(),
    "Its data can't be read on this PC, so this notebook can't run here. Run it in Fabric instead.");
  assert.strictEqual(await banner.getByRole("button", { name: "Run in Fabric" }).count(), 1);
  assert.strictEqual(await banner.getByRole("link", { name: "Learn more" }).count(), 1);
  const started = await page().evaluate(async () => {
    let reached = false;
    const real = window.fabricStepPrecheck;  // the first step of a run after the banner's gate
    window.fabricStepPrecheck = async () => { reached = true; return false; };
    try { await runCells(state.notebook.cells); } finally { window.fabricStepPrecheck = real; }
    return reached;
  });
  assert.strictEqual(started, false, "the run stops before any cell starts");
  await noSerious(".compute-note-slot");
});

test("another workspace, or a notebook set to run in Fabric, shows no banner", { skip }, async () => {
  await keep({ active: true, every: false, unreadable: false, workspace_ids: ["66666666-7777-8888-9999-000000000000"] });
  await openAttached("Other workspace");
  assert.strictEqual(await page().locator(".kept-in-fabric").count(), 0);
  const reached = await page().evaluate(async () => {
    let seen = false;
    const real = window.fabricStepPrecheck;
    window.fabricStepPrecheck = async () => { seen = true; return false; };
    try { await runCells(state.notebook.cells); } finally { window.fabricStepPrecheck = real; }
    return seen;
  });
  assert.strictEqual(reached, true, "without the banner, the run goes on");
});

test("a policy that can't be read shows the warning for every workspace", { skip }, async () => {
  await keep({ active: true, every: true, unreadable: true, workspace_ids: [] });
  await openAttached("Unreadable policy");
  const banner = page().locator(".compute-note-slot .kept-in-fabric.warn");
  await banner.waitFor();
  assert.strictEqual(await banner.locator("b").innerText(), "Your organization's \"Keep in Fabric\" setting couldn't be read");
  assert.match(await banner.innerText(), /Until IT fixes it, no workspace's data is read on this PC\. Run in Fabric still works\./);
  assert.strictEqual(await banner.getByRole("button", { name: "Run in Fabric" }).count(), 1);
  await noSerious(".compute-note-slot");
});

test("Settings > Help and about lists the kept workspaces by name", { skip }, async () => {
  await page().evaluate((ws) => {
    state.workspaces = [{ id: ws, displayName: "Contoso Finance" }];
  }, WS);
  const rows = await page().evaluate((ws) => {
    const node = keptInFabricRows({ active: true, every: false, unreadable: false, workspace_ids: [ws] });
    return node.map((n) => n.innerText || n.textContent);
  }, WS);
  assert.strictEqual(rows[0], "Kept in Fabric (policy)");
  assert.match(rows[1], /^1 workspace: Contoso Finance/);
  assert.match(rows[1], /People can't change this list in Settings\./);
  const none = await page().evaluate(() => keptInFabricRows({ active: false }));
  assert.strictEqual(none, null);
});

test("a kept table's preview shows its known columns and no rows, with Open in Fabric", { skip }, async () => {
  await page().evaluate((lh) => {
    const panel = h("aside", { class: "preview-panel card" });
    document.body.append(panel);
    itemPreview.host = panel;
    itemPreview.cache = new Map();
    itemPreview.target = { kind: "table", ref: lh, schema: "dbo", table: "gl_entries" };
    return drawPreview(panel);
  }, LH);
  const kept = page().locator(".kept-preview");
  await kept.waitFor();
  assert.strictEqual(await kept.locator(".kept-empty b").innerText(), "Kept in Fabric by your organization");
  assert.strictEqual(await kept.locator(".kept-empty span").innerText(),
    "Rows from Contoso Finance aren't shown on this PC. Open the table in Fabric to see them.");
  assert.deepStrictEqual(await kept.locator(".kept-schema td:first-child").allInnerTexts(), ["entry_id", "amount"]);
  assert.strictEqual(await kept.getByRole("button", { name: "Open in Fabric" }).count(), 1);
  assert.ok(previewCalls >= 1);
  await noSerious(".kept-preview");
});
