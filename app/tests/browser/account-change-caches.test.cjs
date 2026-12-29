// WR-653: what each page read from Fabric for one account goes when the account changes (features.js
// onAccountChange, app.js workspacesForAccount), and a read still out for that account is dropped when it
// lands after the change (features.js sameAccount): OneLake Shortcuts and Table access, the SQL query
// page and warehouse monitoring, Source control's Fabric, capacity and platform tabs, the access cache,
// Optimize's assessment and scorecard, the policy exceptions about to end, Learn's team notes, a
// workload's detail, the activity tray's Fabric jobs, Power BI's Embed Studio and the pop-out windows.
// The account changes the way Settings > Switch organization changes it (setSignedIn, then a redraw), from
// Contoso to Northwind. Every engine call is mocked, and a call made as Contoso can be held until the
// test lets it answer, after the switch. Nothing reaches Fabric.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CONTOSO = "bbbbbbbb-1111-2222-3333-444444444444";
const NORTHWIND = "aaaaaaaa-1111-2222-3333-444444444444";
const WS = { [CONTOSO]: { id: "11111111-aaaa-bbbb-cccc-00000000000a", displayName: "Contoso sales" },
  [NORTHWIND]: { id: "22222222-aaaa-bbbb-cccc-00000000000b", displayName: "Northwind ops" } };
const LH = { [CONTOSO]: "lh-contoso", [NORTHWIND]: "lh-northwind" };
const NAME = { [CONTOSO]: "contoso", [NORTHWIND]: "northwind" };
let tenant = CONTOSO;

// held[method]: while set, that method's calls made as Contoso wait for release(method) before answering.
const held = {};
function hold(method) {
  let release;
  held[method] = { promise: new Promise((r) => { release = r; }), release: () => { delete held[method]; release(); } };
}
const release = (method) => held[method]?.release();
// Each mock answers for the organization signed in when it was called; Contoso's answer can be held.
const as = (method, fn) => async (p) => {
  const t = tenant;
  if (t === CONTOSO && held[method]) await held[method].promise;
  return fn(t, p || {});
};

const lakehouse = (t) => ({ workspace_id: WS[t].id, workspace_name: WS[t].displayName, item_id: LH[t], lakehouse_id: LH[t],
  name: `lh_${NAME[t]}`, type: "Lakehouse", description: "" });
const shortcut = (t) => ({ id: `${LH[t]}|Tables/dbo/sc_${NAME[t]}`, name: `sc_${NAME[t]}`, path: "Tables/dbo", full_path: `Tables/dbo/sc_${NAME[t]}`,
  kind: "table", target_type: "OneLake", target: "Tables/dbo/orders", target_path: "Tables/dbo/orders", exposure: "identity",
  workspace_id: WS[t].id, item_id: LH[t], target_workspace_name: WS[t].displayName, target_lakehouse_name: `lh_${NAME[t]}`,
  lakehouse_id: LH[t], host_workspace_id: WS[t].id, workspace_name: WS[t].displayName, lakehouse_name: `lh_${NAME[t]}`,
  health: "healthy", health_detail: "", checked_at: null, first_seen: null, host_env: "dev", target_env: "dev",
  product: null, risks: [], same_env_target: null, used_by: [], last_change: null });

let app;
const page = () => app.page;
const calls = (from, method) => app.calls.slice(from).filter((c) => c.method === method);
async function called(from, method) {
  for (const end = Date.now() + 10000; !calls(from, method).length; await page().waitForTimeout(20)) {
    if (Date.now() > end) throw new Error(`${method} was never called`);
  }
}
// Lets the page take an answer that was released: a few turns of the event loop, and the engine's poll.
const settle = () => page().waitForTimeout(250);

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1440, height: 900 },
    mocks: {
      readiness_check: () => [],
      list_workspaces: as("list_workspaces", (t) => [WS[t]]),
      workspace_marks: () => ({ favorites: [], pins: [] }),
      meta_project: () => ({ layers: [], environments: {} }),
      catalog: as("catalog", (t) => ({ workspaces: [WS[t]], items: [lakehouse(t)], skipped: [], favorites: [] })),
      shortcut_center: as("shortcut_center", (t) => ({ pending: false, rows: [shortcut(t)], errors: {}, problems: [], needs: [], requests: [],
        counts: { total: 1, lakehouses: 1, workspaces: 1, broken: 0, unreachable: 0, not_checked: 0, connection: 0, risky: 0, changed_7d: 0, waiting: 0 },
        checked_at: null, admin: false })),
      shortcut_check: () => ({ results: [], changes: [], problems: [] }),
      access_lakehouse: as("access_lakehouse", (t, p) => ({ item_id: p.item_id, enabled: true, problem: "", tables: [], roles: [],
        people: [{ id: "u1", name: `reader_${NAME[t]}` }] })),
      access_cache: as("access_cache", (t) => ({ ready: true, can_write: false, state: "ready", message: "",
        workspaces: [{ workspace_id: WS[t].id, workspace_name: WS[t].displayName, people: [], lakehouses: [], known: true, stale: false,
          checked_at: null, changed_at: null, summary: { people: 0, groups: 0, apps: 0, guests: 0 } }] })),
      table_columns: as("table_columns", (t) => [{ name: `col_${NAME[t]}`, type: "string" }]),
      list_tables: as("list_tables", (t) => ({ dbo: [`tbl_${NAME[t]}`] })),
      wh_monitoring_status: as("wh_monitoring_status", () => ({ monitored: true, auto: true, build_allowed: true,
        database: { workspace_id: "ws-mon", item_id: "db-mon" }, querysets: {} })),
      wh_monitoring_view: () => ({ columns: [], rows: [] }),
      wh_monitoring_build: () => ({ results: [{ state: "built", queryset: "q" }] }),
      git_capacity_diff: as("git_capacity_diff", (t) => ({ who: NAME[t] })),
      git_platform_diff: as("git_platform_diff", (t) => ({ who: NAME[t] })),
      fabric_git_overview: as("fabric_git_overview", (t) => ({ who: NAME[t], linked: false })),
      optimization_assess: as("optimization_assess", (t) => ({ who: NAME[t], fixture: true })),
      excellence_assess: as("excellence_assess", (t) => ({ who: NAME[t], fixture: true })),
      optimize_status: () => ({ allowed: true, active: null, connections: [], default_name: "FabricDesktop_Central" }),
      governance_exceptions_ending: as("governance_exceptions_ending", (t) => ({ ending: [{ id: `ex-${NAME[t]}`, policy_id: `pol_${NAME[t]}`,
        target: `tbl_${NAME[t]}`, until: "2026-12-10", days_left: 3, ending: true, for_you: true }] })),
      learn_team_notes: as("learn_team_notes", (t) => ({ notes: { NB001: [{ text: `note_${NAME[t]}`, policy: "p", owner: "", version: "1", sha256: "" }] } })),
      workload_detail: as("workload_detail", (t) => { if (t === NORTHWIND) throw new Error("Not found"); return { id: "w1", name: `wl_${NAME[t]}` }; }),
      fabric_runs: as("fabric_runs", (t) => [{ job_id: `job-${NAME[t]}`, status: "InProgress", name: `nb_${NAME[t]}`, kind: "Notebook",
        workspace_name: WS[t].displayName, url: "", started_at: new Date().toISOString() }]),
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof sameAccount === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function signInTo(t) {
  tenant = t;
  await page().evaluate((tid) => { setSignedIn({ user: "chris@contoso.com", tenant: tid, guest: tid !== "bbbbbbbb-1111-2222-3333-444444444444" }); render(); }, t);
}
const viewText = () => page().locator("#view").textContent();

test("OneLake Shortcuts read for one organization are gone after the switch, with its readers, changes and rules", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => { scPage.view = "all"; catalogPage.tab = "shortcuts"; go("onelake"); });
  await page().locator("#view", { hasText: "sc_contoso" }).waitFor();
  await page().evaluate(() => Object.assign(scPage, { access: { items: {} }, changes: [], rules: { rules: {} }, moved: {} }));

  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [scPage.access, scPage.changes, scPage.rules, scPage.moved]), [null, null, null, null]);
  await page().locator("#view", { hasText: "sc_northwind" }).waitFor();
  assert.doesNotMatch(await viewText(), /sc_contoso/);
});

test("Shortcuts still being read for one organization when it switches aren't kept or drawn", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => go("home"));
  hold("shortcut_center");
  const from = app.calls.length;
  await page().evaluate(() => { scPage.view = "all"; catalogPage.tab = "shortcuts"; go("onelake"); });
  await called(from, "shortcut_center");
  await page().evaluate(() => go("home"));
  await signInTo(NORTHWIND);
  release("shortcut_center");
  await settle();
  assert.strictEqual(await page().evaluate(() => scPage.data), null, "Contoso's shortcuts aren't kept");
  await page().evaluate(() => { catalogPage.tab = "shortcuts"; go("onelake"); });
  await page().locator("#view", { hasText: "sc_northwind" }).waitFor();
  assert.doesNotMatch(await viewText(), /sc_contoso/);
});

test("Table access read for one organization's lakehouse isn't kept when it lands after the switch", { skip }, async () => {
  await signInTo(CONTOSO);
  hold("access_lakehouse");
  const from = app.calls.length;
  const drawing = page().evaluate(() => { const slot = document.body.appendChild(document.createElement("div")); return drawLakehouseAccess(slot); });
  await called(from, "access_lakehouse");
  await signInTo(NORTHWIND);
  release("access_lakehouse");
  await drawing;
  assert.strictEqual(await page().evaluate(() => accessPage.lh), null, "Contoso's data access roles aren't kept");
});

test("the access cache's rows go with the account, and a read still out isn't kept", { skip }, async () => {
  await signInTo(CONTOSO);
  const slot = () => page().evaluate(() => { const s = document.body.appendChild(document.createElement("div")); return renderAccessAll(s); });
  await slot();
  assert.strictEqual(await page().evaluate(() => accessCachePage.data.workspaces[0].workspace_name), "Contoso sales");
  await page().evaluate(() => { accessCachePage.open = accessCachePage.data.workspaces[0].workspace_id; });
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [accessCachePage.data, accessCachePage.open]), [null, null]);

  await signInTo(CONTOSO);
  hold("access_cache");
  const from = app.calls.length;
  const drawing = slot();
  await called(from, "access_cache");
  await signInTo(NORTHWIND);
  release("access_cache");
  await drawing;
  assert.strictEqual(await page().evaluate(() => accessCachePage.data), null, "Contoso's access cache isn't kept");
});

test("the SQL query page's lakehouse, columns and run consents go with the account, and late columns aren't kept", { skip }, async () => {
  await signInTo(CONTOSO);
  const refA = { workspace_id: WS[CONTOSO].id, lakehouse_id: LH[CONTOSO], name: "lh_contoso" };
  await page().evaluate((ref) => {
    Object.assign(sqlPage, { ref, tables: { dbo: ["tbl_contoso"] }, cols: { "dbo.tbl_contoso": [] }, catalog: { key: "k" }, whMonitor: { key: "k" } });
    sqlWarehouseOk.add("warehouse.wh-contoso");
    sqlChangesOn.add("warehouse.wh-contoso");
  }, refA);
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [sqlPage.ref, sqlPage.tables, sqlPage.cols, sqlPage.catalog, sqlPage.whMonitor,
    sqlWarehouseOk.size, sqlChangesOn.size]), [null, null, {}, null, null, 0, 0]);

  // Columns asked for as Contoso that answer after the switch aren't filed under the page's columns.
  await signInTo(CONTOSO);
  hold("table_columns");
  const from = app.calls.length;
  const reading = page().evaluate((ref) => { sqlPage.ref = ref; return lakehouseSqlProvider(sqlPage, ref, () => {}).columns({ schema: "dbo", name: "tbl_contoso" }); }, refA);
  await called(from, "table_columns");
  await signInTo(NORTHWIND);
  release("table_columns");
  await reading;
  assert.deepStrictEqual(await page().evaluate(() => sqlPage.cols), {}, "Contoso's columns aren't kept");
});

test("the SQL query page open for one organization sends you to OneLake after the switch, and its late table list isn't kept", { skip }, async () => {
  await signInTo(CONTOSO);
  hold("list_tables");
  const from = app.calls.length;
  await page().evaluate((ref) => openSqlQuery(ref), { workspace_id: WS[CONTOSO].id, lakehouse_id: LH[CONTOSO], name: "lh_contoso" });
  await called(from, "list_tables");
  await signInTo(NORTHWIND);
  await page().waitForFunction(() => state.view === "onelake");
  release("list_tables");
  await settle();
  assert.deepStrictEqual(await page().evaluate(() => [sqlPage.ref, sqlPage.tables]), [null, null], "Contoso's tables aren't kept");
  assert.doesNotMatch(await viewText(), /tbl_contoso|lh_contoso/);
});

test("warehouse monitoring read for one organization doesn't build views in it after the switch", { skip }, async () => {
  await signInTo(CONTOSO);
  const ref = { kind: "warehouse", workspace_id: WS[CONTOSO].id, item_id: "wh-contoso", name: "wh_contoso" };
  hold("wh_monitoring_status");
  const from = app.calls.length;
  const loading = page().evaluate((r) => { sqlPage.ref = r; sqlPage.whMonitor = { key: whMonKey(r), view: "slowest", window: "24h" }; return whMonitorLoad(r); }, ref);
  await called(from, "wh_monitoring_status");
  await signInTo(NORTHWIND);
  release("wh_monitoring_status");
  await loading;
  await settle();
  assert.deepStrictEqual(calls(from, "wh_monitoring_build"), [], "nothing is built in Contoso's workspace");
  assert.strictEqual(await page().evaluate(() => sqlPage.whMonitor), null);
});

test("Source control's Fabric, capacity and platform tabs read for one organization aren't kept for the next", { skip }, async () => {
  await signInTo(CONTOSO);
  const st = { root: "C:\\repos\\platform" };
  const methods = ["git_capacity_diff", "git_platform_diff", "fabric_git_overview"];
  methods.forEach(hold);
  const from = app.calls.length;
  const tabs = (s) => page().evaluate((x) => { gitCapacityTab(x); gitPlatformTab(x); gitFabricTab(x); }, s);
  await tabs(st);
  for (const m of methods) await called(from, m);
  await page().evaluate(() => { gitPage.fabric.status = { items: [] }; });
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [gitPage.capacity.key, gitPage.platform.key, gitPage.fabric.key, gitPage.fabric.status]),
    [null, null, null, null]);
  // Northwind opens the same repository's tabs; then Contoso's reads land.
  await tabs(st);
  await page().waitForFunction(() => gitPage.capacity.diff && gitPage.platform.diff && gitPage.fabric.overview);
  methods.forEach(release);
  await settle();
  assert.deepStrictEqual(await page().evaluate(() => [gitPage.capacity.diff.who, gitPage.platform.diff.who, gitPage.fabric.overview.who]),
    ["northwind", "northwind", "northwind"]);
});

test("Optimize's assessment and scorecard go with the account, and one still running isn't kept", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => {
    Object.assign(optimizeAssess, { workspaceId: "ws-a", result: { who: "contoso" }, share: { id: "s" } });
    Object.assign(optimizeExcellence, { workspaceId: "ws-a", result: { who: "contoso" } });
  });
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [optimizeAssess.workspaceId, optimizeAssess.result, optimizeAssess.share,
    optimizeExcellence.workspaceId, optimizeExcellence.result]), ["", null, null, "", null]);

  for (const [view, method, store] of [["opportunities", "optimization_assess", "optimizeAssess"], ["excellence", "excellence_assess", "optimizeExcellence"]]) {
    await signInTo(CONTOSO);
    await page().evaluate((v) => { optimizeExcellence.view = v; optimizePage.tab = "assessment"; go("optimize"); }, view);
    hold(method);
    const from = app.calls.length;
    await page().locator(".assess-scope button", { hasText: "Try the demonstration fixture" }).click();
    await called(from, method);
    await page().evaluate(() => go("home"));
    await signInTo(NORTHWIND);
    release(method);
    const pick = (s) => (s === "optimizeAssess" ? optimizeAssess : optimizeExcellence);
    await page().waitForFunction(`!(${pick.toString()})(${JSON.stringify(store)}).running`);
    await settle();
    assert.strictEqual(await page().evaluate(`(${pick.toString()})(${JSON.stringify(store)}).result`), null, `${method}: Contoso's answer isn't kept`);
  }
});

test("policy exceptions ending for one person aren't kept or rung for the next", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => loadEndingPolicyExceptions());
  assert.strictEqual(await page().evaluate(() => govEnding.rows.length), 1);
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [govEnding.key, govEnding.rows]), ["", []]);

  await signInTo(CONTOSO);
  hold("governance_exceptions_ending");
  const from = app.calls.length;
  const ringing = page().evaluate(() => raisePolicyExceptionNotices(null));
  await called(from, "governance_exceptions_ending");
  await signInTo(NORTHWIND);
  release("governance_exceptions_ending");
  await ringing;
  assert.deepStrictEqual(await page().evaluate(() => govEnding.rows), [], "Contoso's exceptions aren't kept");
  assert.deepStrictEqual(await page().evaluate(() => activity.items.filter((i) => /pol_contoso/.test(i.text || "")).map((i) => i.id)), [],
    "the bell doesn't ring for Contoso's exceptions");
});

test("Learn's team notes go with the account, and notes still being read aren't kept", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => learnTeamNotesCached());
  assert.ok(await page().evaluate(() => !!learnTeamNotes.NB001));
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [learnTeamNotes, learnTeamNotesLoad]), [{}, null]);

  await signInTo(CONTOSO);
  hold("learn_team_notes");
  const from = app.calls.length;
  const reading = page().evaluate(() => learnTeamNotesCached());
  await called(from, "learn_team_notes");
  await signInTo(NORTHWIND);
  release("learn_team_notes");
  await reading;
  assert.deepStrictEqual(await page().evaluate(() => learnTeamNotes), {}, "Contoso's notes aren't kept");
});

test("a workload's detail goes with the account, and one still being read isn't kept or drawn", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => { wlPage.detail = { id: "w0", name: "wl_old" }; });
  await signInTo(NORTHWIND);
  assert.strictEqual(await page().evaluate(() => wlPage.detail), null);

  await signInTo(CONTOSO);
  hold("workload_detail");
  const from = app.calls.length;
  await page().evaluate(() => { wlPage.id = "w1"; go("workload"); });
  await called(from, "workload_detail");
  await signInTo(NORTHWIND);
  await page().locator("#view", { hasText: "It couldn't be read." }).waitFor();
  release("workload_detail");
  await settle();
  assert.strictEqual(await page().evaluate(() => wlPage.detail), null, "Contoso's workload isn't kept");
  assert.doesNotMatch(await viewText(), /wl_contoso/);
  await page().evaluate(() => go("home"));
});

test("the tray's Fabric jobs go with the account and stop being followed; runs on this PC stay", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => {
    logActivity({ id: "fabric:job-old", status: "running", title: "nb_old · Notebook run", text: "In Fabric on Contoso sales", monitor: true });
    logActivity({ id: "local-run", status: "ok", title: "Local notebook run", text: "On this PC" });
    activity.pollTimer = setTimeout(() => {}, 60000);
  });
  await signInTo(NORTHWIND);
  const ids = await page().evaluate(() => activity.items.map((i) => i.id));
  assert.ok(!ids.includes("fabric:job-old"), "Contoso's Fabric job leaves the tray");
  assert.ok(ids.includes("local-run"), "this PC's run stays");
  assert.strictEqual(await page().evaluate(() => activity.pollTimer), null, "Contoso's jobs aren't followed");

  // Runs still being read as Contoso when it switches aren't put back in the tray.
  await signInTo(CONTOSO);
  hold("fabric_runs");
  const from = app.calls.length;
  const tracking = page().evaluate(() => trackFabricJobs());
  await called(from, "fabric_runs");
  await signInTo(NORTHWIND);
  release("fabric_runs");
  await tracking;
  assert.ok(!(await page().evaluate(() => activity.items.some((i) => i.id === "fabric:job-contoso"))), "Contoso's job isn't shown");
  assert.strictEqual(await page().evaluate(() => activity.pollTimer), null, "nor followed");
});

test("Embed Studio's item and Power BI's workspace go with the account", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate((ws) => {
    pbiPage.workspace = ws.id; pbiPage.failed.add(ws.id);
    pbiStudio.item = { workspace_id: ws.id, workspace_name: ws.displayName, item_id: "rpt-a", type: "Report", name: "rpt_contoso" };
  }, WS[CONTOSO]);
  await signInTo(NORTHWIND);
  assert.deepStrictEqual(await page().evaluate(() => [pbiPage.workspace, pbiPage.failed.size, pbiStudio.item]), ["", 0, null]);
});

test("pop-out windows open for one organization are docked back when the account changes", { skip }, async () => {
  await signInTo(CONTOSO);
  await page().evaluate(() => { __fdShellCalls.length = 0; popOuts.add("runs"); popOuts.add("fabric"); });
  await signInTo(NORTHWIND);
  const closed = await page().evaluate(() => __fdShellCalls.filter((c) => c.cmd === "pop_out_close").map((c) => c.args.section).sort());
  assert.deepStrictEqual(closed, ["fabric", "runs"]);
  assert.strictEqual(await page().evaluate(() => popOuts.size), 0);
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
