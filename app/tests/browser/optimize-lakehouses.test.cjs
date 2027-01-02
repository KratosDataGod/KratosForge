// OPT-007: Settings > Optimize lakehouses, the rest (app/ui/optimize.js). Check all sends one
// optimize_check_all, which writes nothing to any lakehouse, and each line then shows its result. A
// lakehouse on an older schema offers Upgrade…, which reads the plan first (optimize_upgrade_plan),
// lists exactly what it adds, and sends optimize_upgrade with approve and the plan's confirm only
// after OK. A line with rows waiting to send shows them and offers Discard…, a danger confirm that
// sends optimize_discard_pending with approve and the confirm optimize_status gave. Cancel sends
// nothing, and axe finds nothing serious on the section or the upgrade dialog.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, SETTINGS_FOLDS_OPEN, startupReads, axeSource, axeFindings } = require("./harness.cjs");
// axe covers dialogs (#1673, ui.test.cjs): the cases below run axe while these are open.
// axe covers dialogs: optimize.js:optimizeUpgradeFlow, meta.js:confirmDialog
// (Discard… opens meta.js:confirmDialog, which the discard case runs axe on.)

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");
let app;
const page = () => app.page;

const WRITES = ["optimize_upgrade", "optimize_discard_pending", "optimize_connect", "optimize_switch", "optimize_disconnect"];
const copy = (x) => JSON.parse(JSON.stringify(x));
const NOTHING = { pending: 0, pending_rows: 0, oldest: null, last_sync: "2026-12-20T12:41:00+00:00", last_error: null, last_error_at: null, dropped: 0, confirm: "" };
const WAITING = { pending: 3, pending_rows: 38, oldest: "2026-12-20T10:00:00+00:00", last_sync: null,
  last_error: "Fabric was busy (throttled)", last_error_at: "2026-12-20T11:02:00+00:00", dropped: 0, confirm: "c0ffee" };

const conn = (lakehouse_id, lakehouse_name, workspace_name, schema_version, access = "write", pending = NOTHING) =>
  ({ workspace_id: `w-${lakehouse_id}`, workspace_name, lakehouse_id, lakehouse_name, schemas: true, schema_version, access,
    checked_at: "2026-12-20T09:00:00+00:00", added_at: "2026-12-01T09:00:00+00:00", pending: copy(pending) });

// optimize_service.py _optimize_check(): what Check all says about each one.
const CHECKS = {
  "lh-central": { state: "ready", message: "Can read and write. All 17 tables found." },
  "lh-emea": { state: "upgrade", message: "Schema 2. This version of KratosForge writes schema 4. Upgrade it to keep writing here." },
  "lh-guest": { state: "newer", message: "Schema 5 is newer than this app. It opens read-only until you update KratosForge." },
  "lh-old": { state: "no_access", message: "You no longer have access to this workspace. Ask its admin, or disconnect it." },
};
const PLAN = { lakehouse_id: "lh-emea", lakehouse_name: "Optimize_EMEA", state: "upgrade", message: "This lakehouse uses an older Optimize schema.",
  upgradable: true, from: 2, to: 4, add_tables: ["fdopt_local_execution"],
  add_columns: { fdopt_recommendations: ["previous_state", "rule_id", "rule_version"] }, confirm: "feedbeef" };

let db;
function fresh() {
  return { active: "lh-central", connections: [
    conn("lh-central", "FabricDesktop_Central", "Platform", 4),
    conn("lh-emea", "Optimize_EMEA", "EMEA Data", 2, "write", WAITING),
    conn("lh-guest", "Optimize_Contoso_Guest", "Contoso", 5, "read"),
    conn("lh-old", "Optimize_Old", "Sandbox", 4, "none")] };
}
const status = () => ({ allowed: true, default_name: "FabricDesktop_Central", app_schema_version: 4, installation_id: "3b1f6c2e-0000-4000-8000-000000009a40",
  label: "", active: db.connections.find((c) => c.lakehouse_id === db.active) || null, connections: copy(db.connections) });

const mocks = {
  list_workspaces: () => [],
  xray: () => ({ result: null }),
  optimize_findings: () => [],
  optimize_recommendations: () => [],
  optimize_status: status,
  optimize_check_all: () => {
    const at = new Date().toISOString();
    for (const c of db.connections) { c.check = CHECKS[c.lakehouse_id]; c.checked_at = at; }
    return { results: db.connections.map((c) => ({ lakehouse_id: c.lakehouse_id, ...c.check })), status: status() };
  },
  optimize_upgrade_plan: () => copy(PLAN),
  optimize_upgrade: ({ confirm }) => {
    if (confirm !== PLAN.confirm) throw new Error("PermissionError: The lakehouse changed since you looked. Look at the upgrade again before confirming.");
    const c = db.connections.find((x) => x.lakehouse_id === "lh-emea");
    c.schema_version = 4; c.check = CHECKS["lh-central"];
    return { upgraded: true, lakehouse_id: "lh-emea", schema_version: 4, access: { read: true, write: true, message: "You can read and write this lakehouse." } };
  },
  optimize_discard_pending: ({ lakehouse_id }) => {
    const c = db.connections.find((x) => x.lakehouse_id === lakehouse_id);
    const rows = c.pending.pending_rows;
    c.pending = copy(NOTHING);
    return { discarded: 3, rows, lakehouse_id };
  },
};

before(async () => {
  if (skip) return;
  db = fresh();
  app = await openApp({ engine: ["app_settings", "save_app_settings", "cost_report"], mocks, storage: SETTINGS_FOLDS_OPEN });  // Optimize lakehouses opened (WR-549)
  await app.page.waitForFunction(() => typeof renderOptimize === "function" && !!state.settings);
  await startupReads(app);
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    closeMenu(); closeDialog(); const t = document.getElementById("toast"); t.hidden = true; t.textContent = "";
    go("home");
  });
});

const writes = (from) => app.calls.slice(from).filter((c) => WRITES.includes(c.method)).map((c) => ({ method: c.method, params: c.params }));
const dialogButton = (name) => page().locator(".dialog .dialog-actions button", { hasText: new RegExp(`^${name}$`) });
async function dialogTitled(title) {
  await page().waitForFunction((t) => document.querySelector(".dialog")?.getAttribute("aria-label") === t, title);
}
async function toastSays(re) {
  const h = await page().waitForFunction((src) => {
    const t = document.getElementById("toast");
    return !t.hidden && new RegExp(src).test(t.textContent) && t.textContent;
  }, re.source);
  return h.jsonValue();
}

async function settingsSection() {
  db = fresh();
  await page().waitForFunction(() => !document.querySelector(".page.settings"));
  await page().evaluate(() => { state.settingsTab = "general"; go("settings"); });
  const section = page().locator("section.settings-fold:has(h2:has-text('Optimize lakehouses'))");
  await section.locator(".opt-lakehouse").first().waitFor();
  return section;
}
const lakeLine = (section, name) => section.locator(".opt-lakehouse", { has: page().locator(".setting-text b", { hasText: name }) });

test("each line shows what waits to send; Check all reads them all, writes nothing, and shows each result", { skip }, async () => {
  const section = await settingsSection();
  // The fold's title is the group's only heading: the section's own h2 beside Check all is dropped.
  assert.strictEqual(await section.locator("h2").count(), 1);
  assert.strictEqual(await section.locator(".opt-lakehouses-head button", { hasText: "Check all" }).count(), 1);
  const emea = lakeLine(section, "Optimize_EMEA");
  assert.match(await emea.locator(".opt-pending").textContent(), /^38 rows in 3 batches are waiting to send\. Last error at .+: Fabric was busy \(throttled\)$/);
  assert.match(await lakeLine(section, "FabricDesktop_Central").locator(".opt-pending").textContent(), /^Nothing waiting to send\. Last sent /);
  // Before any Check all, the older schema is known from this PC's note, so Upgrade is already offered.
  assert.strictEqual(await emea.locator("button", { hasText: "Upgrade…" }).count(), 1);
  assert.strictEqual(await lakeLine(section, "Optimize_Contoso_Guest").locator("button", { hasText: "Upgrade…" }).count(), 0);
  const from = app.calls.length;
  await section.locator("button", { hasText: "Check all" }).click();
  assert.strictEqual(await toastSays(/^Checked/), "Checked 4 lakehouses. Nothing was written to them.");
  await page().waitForSelector(".opt-lakehouse .opt-check");
  assert.deepStrictEqual(app.calls.slice(from).map((c) => c.method).filter((m) => m.startsWith("optimize_") && m !== "optimize_status" && m !== "optimize_findings" && m !== "optimize_recommendations"),
    ["optimize_check_all"]);
  assert.deepStrictEqual(writes(from), []);
  const s2 = page().locator("section", { has: page().locator("h2:has-text('Optimize lakehouses')") });
  const check = async (name) => (await lakeLine(s2, name).locator(".opt-check").textContent()).replace(/ Checked .*$/, "");
  assert.strictEqual(await check("FabricDesktop_Central"), "CheckedCan read and write. All 17 tables found.");
  assert.strictEqual(await check("Optimize_EMEA"), "Older schemaSchema 2. This version of KratosForge writes schema 4. Upgrade it to keep writing here.");
  assert.strictEqual(await check("Optimize_Contoso_Guest"), "Read onlySchema 5 is newer than this app. It opens read-only until you update KratosForge.");
  assert.strictEqual(await check("Optimize_Old"), "No accessYou no longer have access to this workspace. Ask its admin, or disconnect it.");
});

test("Upgrade lists exactly what it adds; Cancel sends nothing, OK sends approve with the plan's confirm", { skip: noAxe }, async () => {
  const section = await settingsSection();
  let from = app.calls.length;
  await lakeLine(section, "Optimize_EMEA").locator("button", { hasText: "Upgrade…" }).click();
  await dialogTitled("Upgrade Optimize_EMEA to schema 4?");
  const items = await page().locator(".dialog .opt-upgrade li").allTextContents();
  assert.deepStrictEqual(items, ["Table fdopt_local_execution (new)", "Columns previous_state, rule_id, rule_version on fdopt_recommendations",
    "A row in fdopt_schema_version and fdopt_audit"]);
  assert.deepStrictEqual(await axeFindings(page(), ".dialog"), [], "upgrade dialog");
  await dialogButton("Cancel").click();
  assert.deepStrictEqual(writes(from), []);
  from = app.calls.length;
  await lakeLine(section, "Optimize_EMEA").locator("button", { hasText: "Upgrade…" }).click();
  await dialogTitled("Upgrade Optimize_EMEA to schema 4?");
  await dialogButton("Upgrade to schema 4").click();
  assert.strictEqual(await toastSays(/schema 4\./), "Optimize_EMEA is at schema 4. You can read and write this lakehouse.");
  assert.deepStrictEqual(writes(from), [{ method: "optimize_upgrade", params: { lakehouse_id: "lh-emea", approve: true, confirm: "feedbeef" } }]);
});

test("Discard is a danger confirm: Cancel sends nothing, OK sends approve with the rows' confirm", { skip: noAxe }, async () => {
  const section = await settingsSection();
  assert.strictEqual(await lakeLine(section, "FabricDesktop_Central").locator("button", { hasText: "Discard…" }).count(), 0, "nothing waiting, no Discard");
  let from = app.calls.length;
  await lakeLine(section, "Optimize_EMEA").locator("button", { hasText: "Discard…" }).click();
  await dialogTitled("Discard 38 rows waiting to send to Optimize_EMEA?");
  assert.match(await page().locator(".dialog .text").first().textContent(), /What's already in the lakehouse doesn't change\.$/);
  assert.ok(await dialogButton("Discard 38 rows").evaluate((b) => b.classList.contains("danger-solid")));
  assert.deepStrictEqual(await axeFindings(page(), ".dialog"), [], "discard confirm");
  await dialogButton("Cancel").click();
  assert.deepStrictEqual(writes(from), []);
  from = app.calls.length;
  await lakeLine(section, "Optimize_EMEA").locator("button", { hasText: "Discard…" }).click();
  await dialogButton("Discard 38 rows").click();
  assert.strictEqual(await toastSays(/^Discarded/), "Discarded 38 rows");
  assert.deepStrictEqual(writes(from), [{ method: "optimize_discard_pending", params: { lakehouse_id: "lh-emea", approve: true, confirm: "c0ffee" } }]);
});

test("axe finds nothing serious on the section with every kind of line", { skip: noAxe }, async () => {
  const section = await settingsSection();
  await section.locator("button", { hasText: "Check all" }).click();
  await page().waitForSelector(".opt-lakehouse .opt-check");
  await page().evaluate(() => {
    const s = [...document.querySelectorAll("section")].find((x) => x.querySelector("h2")?.textContent.startsWith("Optimize lakehouses"));
    s.id = "optimize-lakehouses";
  });
  assert.deepStrictEqual(await axeFindings(page(), "#optimize-lakehouses"), []);
});
