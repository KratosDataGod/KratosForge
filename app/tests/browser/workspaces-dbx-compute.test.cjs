// Workspaces > Databricks > Compute (Preview, dbx-compute.js, DBX-005; mockup ux/dbx-compute-jobs, screens 1a
// to 1e): a workspace's all-purpose clusters and SQL warehouses, read only. Each cluster says whether
// Databricks Connect on this PC can use it, from the engine's verdict; a cut list says so; a list Databricks
// refuses says why and the other list stays. The engine calls are fakes: nothing reaches a workspace, and the
// only Databricks call the view makes is databricks_compute.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const STOPPED = "Stopped. Starting it bills DBUs, so KratosForge would ask you first. This list never starts it.";
const CUT = "Not all are shown. KratosForge reads up to 1,000 of them, from at most 50 pages. Narrow the list in Databricks to see the rest.";
const ACCESS = "Its access mode (NONE) has no Unity Catalog, and Databricks Connect needs Dedicated or Standard access mode. Change the access mode in Databricks, or pick another cluster.";

const verdict = (v, reason = "", min = "") => ({ verdict: v, minimum_runtime: min, reason });
const cluster = (name, id, state, note, node, workers, version, mins, connect, extra = {}) => ({ id, name, state, spark_version: version,
  access_mode: "Dedicated", auto_stop_mins: mins, notes: [], kind: "cluster", state_note: note, node_type: node, driver_node_type: node,
  workers, connect, access_ok: true, ...extra });
const CLUSTERS = [
  cluster("etl-shared", "1203-084512-abc123", "RUNNING", "Running, so it bills DBUs until it stops or auto-terminates.", "Standard_D8ds_v5", "2 to 8",
    "16.4.x-scala2.12", 30, verdict("compatible")),
  cluster("ml-dev", "1118-120044-def456", "TERMINATED", STOPPED, "Standard_NC6s_v3", "1", "15.4.x-cpu-ml-scala2.12", 60,
    verdict("needs_newer_runtime", "Databricks Connect here works with Databricks Runtime 16.4 and 17.3, not 15.4. Move the cluster to 16.4 or later, or pick another cluster.", "16.4")),
  cluster("legacy-jdbc", "0901-071530-ghi789", "TERMINATED", STOPPED, "Standard_DS3_v2", "4", "custom:my-image", 0,
    verdict("unknown", "KratosForge can't read the runtime version custom:my-image, so it doesn't guess. A custom image may need checking by hand. Check the cluster's runtime in Databricks."),
    { notes: ["No auto-termination. Once started, it bills DBUs until someone stops it."] }),
  cluster("shared-legacy", "0801-000000-jkl012", "RUNNING", "Running, so it bills DBUs until it stops or auto-terminates.", "Standard_DS3_v2", "2",
    "16.4.x-scala2.12", 30, verdict("compatible"), { access_mode: "NONE", access_ok: false, notes: [ACCESS] }),
];
const warehouse = (name, id, state, size, mins) => ({ id, name, state, size, type: "PRO", serverless: false, auto_stop_mins: mins, notes: [], kind: "warehouse",
  state_note: "", spark_version: "", channel: "CHANNEL_NAME_CURRENT", dbsql_version: "", connect: verdict("not_applicable") });
const WAREHOUSES = [warehouse("Shared Serverless", "a1b2c3d4e5f60718", "RUNNING", "Small", 10), warehouse("Reporting Pro", "0f1e2d3c4b5a6978", "STOPPED", "Medium", 45)];  // pragma: allowlist secret (fake warehouse IDs from the mockup)
const REFUSED = "Couldn't list the SQL warehouses. Databricks refused the request (HTTP 403). Ask for CAN USE on the SQL warehouse.";

const answer = (w) => {
  if (w.signedOut) return { schema: "databricks-compute@1", host: HOST, signed_in: false, parts: {}, started: false,
    error: "Databricks didn't accept the sign-in for profile dev. Sign in again: databricks auth login --profile dev." };
  return { schema: "databricks-compute@1", host: HOST, signed_in: true, cap: 1000, started: false, parts: {
    clusters: w.noClusters ? { ok: true, value: [], truncated: false, note: "" }
      : { ok: true, value: CLUSTERS, truncated: !!w.cut, note: w.cut ? CUT : "" },
    warehouses: w.refused ? { ok: false, status: 403, error: REFUSED } : { ok: true, value: WAREHOUSES, truncated: false, note: "" } } };
};

// Another workspace: a second connection, or the same connection after Settings pointed it elsewhere.
const OTHER = "https://adb-9999999999999999.9.azuredatabricks.net";
const other = () => ({ schema: "databricks-compute@1", host: OTHER, signed_in: true, cap: 1000, started: false, parts: {
  clusters: { ok: true, value: [cluster("prod-etl", "0101-000000-zzz999", "RUNNING", "Running.", "Standard_D8ds_v5", "4", "17.3.x-scala2.13", 30, verdict("compatible"))],
    truncated: false, note: "" },
  warehouses: { ok: true, value: [], truncated: false, note: "" } } });
// A read of cli:dev that waits until the test lets it go.
function holdDev() {
  let release;
  world.hold = new Promise((r) => { release = r; });
  return () => { delete world.hold; release(); };
}

let app;
let world = {};
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      engine_connections: () => (world.noConns ? { connections: [] } : { connections: [{ key: "cli:dev", label: "dev (Databricks CLI)", source: "cli", host: world.host || HOST,
        warehouse_id: "", cluster_id: "", catalog: "", schema: "", remote_compute: "ask" },
      ...(world.two ? [{ key: "cli:prod", label: "prod (Databricks CLI)", source: "cli", host: OTHER, warehouse_id: "", cluster_id: "", catalog: "", schema: "", remote_compute: "ask" }] : [])] }),
      databricks_sync_pairs: () => ({ pairs: [] }),
      databricks_compute: async (p) => {
        if (world.fails) throw new Error("The engine stopped answering.");
        if (world.hold && p.connection === "cli:dev") await world.hold;
        return p.connection === "cli:prod" || world.host ? other() : answer(world);
      },
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderDatabricksCompute === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function shot(name) {
  if (!SHOTS) return;
  const extra = await page().evaluate(() => Math.max(0, ...[...document.querySelectorAll("*")]
    .filter((el) => /auto|scroll/.test(getComputedStyle(el).overflowY)).map((el) => el.scrollHeight - el.clientHeight)));
  await page().setViewportSize({ width: 1280, height: Math.ceil(1000 + extra + 8) });
  await page().screenshot({ path: path.join(SHOTS, name) });
  await page().setViewportSize({ width: 1280, height: 1000 });
}

async function openCompute(w = {}) {
  world = w;
  await page().evaluate(() => { dbxLastView = "databricks_compute"; Object.assign(cmpState, { who: "", out: null, loading: false, pick: "" }); ucState.conns = null; go("workspaces"); });
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().locator(w.noConns ? ".cmp .uc-status" : ".cmp section").first().waitFor({ timeout: 10000 });
}
const card = (label) => page().locator(`.cmp section[aria-label="${label}"]`);
const rows = (label) => card(label).locator("tbody tr");
const pickCluster = (name) => card("Clusters").locator(".cmp-name", { hasText: name }).click();
const detail = () => page().locator('.cmp section[aria-label^="Cluster "]');

test("1a: Compute sits after Catalog, says it only reads, and lists clusters, a cluster's detail and SQL warehouses", { skip }, async () => {
  app.calls.length = 0;
  const rail = await page().locator(".rail-item").count();
  await openCompute();
  assert.strictEqual(await page().locator(".rail-item").count(), rail);
  assert.deepStrictEqual(await page().locator('.dbx-views [role="tab"]').allTextContents(), ["CatalogPreview", "ComputePreview", "JobsPreview", "Synced folders", "Volumes on this PCPreview"]);
  assert.strictEqual(await page().locator('.dbx-views [aria-selected="true"]').textContent(), "ComputePreview");
  assert.strictEqual(await page().locator('select[aria-label="Workspace"] option:checked').textContent(), "dev (adb-1234567890123456.7)");
  assert.strictEqual(await page().locator(".cmp .uc-banner").textContent(),
    "Read onlyThe workspace's clusters and SQL warehouses, read with your sign-in. Nothing here starts, stops or changes them, so reading bills no DBUs.");
  assert.deepStrictEqual(await card("Clusters").locator(".row").first().textContent(), "Clusters4");
  assert.deepStrictEqual(await card("Clusters").locator("th").allTextContents(), ["Name", "State", "Size", "Runtime", "Databricks Connect"]);
  assert.deepStrictEqual(await rows("Clusters").allTextContents(), [
    "etl-sharedRunningStandard_D8ds_v5 · 2 to 8 workers16.4.x-scala2.12Works with Databricks Connect",
    "ml-devStoppedStandard_NC6s_v3 · 1 worker15.4.x-cpu-ml-scala2.12Needs Runtime 16.4 or later",
    "legacy-jdbcStoppedStandard_DS3_v2 · 4 workerscustom:my-imageCan't tell",
    "shared-legacyRunningStandard_DS3_v2 · 2 workers16.4.x-scala2.12Needs another access mode"]);
  assert.strictEqual(await card("Clusters").locator(".cmp-foot").textContent(), "Job clusters are left out. They start and stop with their jobs.");
  const d = detail();
  assert.strictEqual(await d.getAttribute("aria-label"), "Cluster etl-shared");
  assert.strictEqual(await d.locator(".row").first().textContent(), "etl-sharedRunningCopy cluster ID");
  assert.strictEqual(await d.locator(".cmp-note").textContent(), "Running, so it bills DBUs until it stops or auto-terminates.");
  assert.deepStrictEqual(await d.locator("dl dt, dl dd").allTextContents(), ["Cluster ID", "1203-084512-abc123", "Node type", "Standard_D8ds_v5 (driver the same)",
    "Workers", "2 to 8", "Auto-terminate", "After 30 min idle", "Runtime", "16.4.x-scala2.12", "Access mode", "Dedicated"]);
  assert.strictEqual(await d.locator(".uc-status").textContent(),
    "Works with Databricks ConnectA notebook on this PC can run on this cluster with Databricks Connect. Pick it in the notebook's engine picker.");
  assert.strictEqual(await d.locator(".uc-status").getAttribute("class"), "uc-status pass");
  assert.deepStrictEqual(await card("SQL warehouses").locator("th").allTextContents(), ["Name", "State", "Size", "Channel", "Auto-stop"]);
  assert.deepStrictEqual(await rows("SQL warehouses").allTextContents(), ["Shared ServerlessRunningSmallCurrentAfter 10 min idle",
    "Reporting ProStoppedMediumCurrentAfter 45 min idle"]);
  assert.strictEqual(await card("SQL warehouses").locator(".cmp-foot").textContent(),
    "A SQL warehouse runs SQL, not Databricks Connect. Use it from a SQL cell with the Databricks SQL warehouse engine.");
  await shot("1a-compute-list.png");
});

test("1b: a cluster on an older runtime names the lowest runtime that works", { skip }, async () => {
  await openCompute();
  await pickCluster("ml-dev");
  const d = detail();
  await page().waitForFunction(() => document.querySelector('.cmp section[aria-label^="Cluster "]')?.getAttribute("aria-label") === "Cluster ml-dev");
  assert.strictEqual(await d.locator(".cmp-note").textContent(), STOPPED);
  assert.strictEqual(await d.locator(".uc-status").textContent(), `Needs Runtime 16.4 or later${CLUSTERS[1].connect.reason}`);
  assert.strictEqual(await d.locator(".uc-status").getAttribute("class"), "uc-status wrn");
  assert.strictEqual(await card("Clusters").locator('.cmp-name[aria-current="true"]').textContent(), "ml-dev");
  assert.strictEqual(await card("Clusters").locator("tr.selected .cmp-name").textContent(), "ml-dev");
  await shot("1b-compute-needs-newer-runtime.png");
});

test("1c: a runtime it can't read is Can't tell, never a guess, and no auto-termination is called out", { skip }, async () => {
  await openCompute();
  await pickCluster("legacy-jdbc");
  await page().waitForFunction(() => document.querySelector('.cmp section[aria-label^="Cluster "]')?.getAttribute("aria-label") === "Cluster legacy-jdbc");
  const d = detail();
  assert.strictEqual(await d.locator(".uc-status").textContent(), `Can't tell${CLUSTERS[2].connect.reason}`);
  assert.match(await d.locator("dl").textContent(), /Auto-terminateNever/);
  assert.deepStrictEqual(await d.locator("p.small").allTextContents(), ["No auto-termination. Once started, it bills DBUs until someone stops it."]);
  await shot("1c-compute-can-t-tell.png");
});

test("an access mode without Unity Catalog rules the cluster out, whatever its runtime", { skip }, async () => {
  await openCompute();
  await pickCluster("shared-legacy");
  await page().waitForFunction(() => document.querySelector('.cmp section[aria-label^="Cluster "]')?.getAttribute("aria-label") === "Cluster shared-legacy");
  const d = detail();
  assert.strictEqual(await d.locator(".uc-status").textContent(), `Needs another access mode${ACCESS}`);
  assert.match(await d.locator("dl").textContent(), /Access modeNONE/);
  assert.strictEqual(await d.locator("p.small").count(), 0, "the access note is said once, in the status");
});

test("1d: a cut list says so, and a refused list says why while the other stays", { skip }, async () => {
  await openCompute({ cut: true, refused: true });
  assert.strictEqual(await card("Clusters").locator(".row").first().textContent(), "Clusters4 shown");
  assert.strictEqual(await rows("Clusters").last().textContent(), CUT);
  assert.strictEqual(await rows("Clusters").last().locator("td").getAttribute("colspan"), "5");
  const s = card("SQL warehouses").locator(".uc-status");
  assert.strictEqual(await s.textContent(), `No access${REFUSED} The clusters above were still read.`);
  assert.strictEqual(await card("SQL warehouses").locator("table").count(), 0);
  await shot("1d-compute-cut-list-one-list-refused.png");
});

test("1e: Not set up: with no Databricks connection, it says where to add one and reads nothing", { skip }, async () => {
  const from = app.calls.length;
  await openCompute({ noConns: true });
  assert.strictEqual(await page().locator(".cmp .uc-status").textContent(),
    "Not set upThere's no Databricks workspace connection on this PC yet. Add one in Settings > Connections.");
  assert.deepStrictEqual(await page().locator(".cmp .uc-detail button").allTextContents(), ["Open Connections"]);
  assert.strictEqual(app.calls.slice(from).filter((c) => c.method === "databricks_compute").length, 0);
  await shot("1e-compute-no-connection.png");
  world = {};
});

test("a failed sign-in says so in the engine's words, with no lists", { skip }, async () => {
  await openCompute({ signedOut: true });
  assert.strictEqual(await page().locator(".cmp .uc-status").textContent(),
    "Not signed inDatabricks didn't accept the sign-in for profile dev. Sign in again: databricks auth login --profile dev.");
  assert.strictEqual(await page().locator(".cmp table").count(), 0);
  world = {};
});

test("an engine error says Not read, and Refresh reads again", { skip }, async () => {
  await openCompute({ fails: true });
  assert.match(await page().locator(".cmp .uc-status").textContent(), /^Not read/);
  world = {};
  const from = app.calls.length;
  await page().locator(".cmp button", { hasText: "Refresh" }).click();
  await card("Clusters").locator("table").waitFor();
  assert.strictEqual(app.calls.slice(from).filter((c) => c.method === "databricks_compute").length, 1);
});

test("empty lists say there's nothing you can see", { skip }, async () => {
  await openCompute({ noClusters: true });
  assert.strictEqual(await card("Clusters").locator("p.muted-text").first().textContent(), "You can't see any all-purpose clusters in this workspace.");
  assert.strictEqual(await detail().count(), 0);
  world = {};
});

test("Copy cluster ID copies the ID", { skip }, async () => {
  await openCompute();
  await page().evaluate(() => { window.__copied = []; navigator.clipboard.writeText = async (t) => { window.__copied.push(t); }; });
  await detail().locator("button", { hasText: "Copy cluster ID" }).click();
  await page().waitForFunction(() => window.__copied.length === 1);
  assert.deepStrictEqual(await page().evaluate(() => window.__copied), ["1203-084512-abc123"]);
});

test("by keyboard: Enter on a cluster's name opens its detail and keeps the focus on that name", { skip }, async () => {
  await openCompute();
  const name = card("Clusters").locator(".cmp-name", { hasText: "ml-dev" });
  await name.focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.querySelector('.cmp section[aria-label^="Cluster "]')?.getAttribute("aria-label") === "Cluster ml-dev");
  assert.strictEqual(await page().evaluate(() => document.activeElement?.dataset.fkey || ""), "k:1118-120044-def456");
});

test("the Compute view has no serious axe findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await openCompute({ refused: true });
  assert.deepStrictEqual(await axeFindings(page(), "#view .cmp"), []);
  await openCompute();
  assert.deepStrictEqual(await axeFindings(page(), "#view .cmp"), []);
});

test("Compute and Catalog keep the same workspace, and the tab remembers Compute", { skip }, async () => {
  await openCompute();
  await page().locator('.dbx-views [role="tab"]', { hasText: "Synced folders" }).click();
  await page().waitForFunction(() => state.view === "databricks_sync");
  await page().locator('.dbx-views [role="tab"]', { hasText: "Compute" }).click();
  await page().waitForFunction(() => state.view === "databricks_compute");
  await page().evaluate(() => go("home"));
  await page().evaluate(() => go("workspaces"));
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().waitForFunction(() => state.view === "databricks_compute");
});

// A window 960 px wide, and 200% (a 1440 x 940 window at twice the size is 720 x 470 of page): the page never
// scrolls sideways, and the switcher, cards and buttons fit the window (wide tables scroll inside their card).
for (const [name, size] of [["960 px", { width: 960, height: 800 }], ["200%", { width: 720, height: 470 }]]) {
  test(`at ${name}, the view switcher, cards and buttons fit the window`, { skip }, async () => {
    await page().setViewportSize(size);
    try {
      await openCompute({ cut: true });
      const m = await page().evaluate(() => {
        const view = document.querySelector("#view").getBoundingClientRect();
        const fits = (sel) => [...document.querySelectorAll(sel)].every((el) => { const r = el.getBoundingClientRect(); return r.left >= view.left - 1 && r.right <= view.right + 1; });
        return { doc: document.documentElement.scrollWidth - window.innerWidth, views: fits(".dbx-views [role=tab]"), cards: fits(".cmp section"),
          btns: fits('.cmp section[aria-label^="Cluster "] button'), wraps: fits(".cmp .table-wrap") };
      });
      assert.deepStrictEqual(m, { doc: 0, views: true, cards: true, btns: true, wraps: true });
    } finally {
      await page().setViewportSize({ width: 1280, height: 1000 });
      world = {};
    }
  });
}

const clusterNames = () => card("Clusters").locator(".cmp-name").allTextContents();
const settle = () => page().evaluate(() => new Promise((r) => setTimeout(r, 300)));

test("a workspace switch while a read is out never shows the old workspace's answer", { skip }, async () => {
  await openCompute({ two: true });
  const release = holdDev();
  await page().locator(".cmp button", { hasText: "Refresh" }).click();
  await page().locator(".cmp .loading, .cmp [aria-busy]").first().waitFor().catch(() => {});
  await page().locator('select[aria-label="Workspace"]').selectOption("cli:prod");
  await card("Clusters").locator(".cmp-name", { hasText: "prod-etl" }).waitFor();
  release();
  await settle();
  assert.deepStrictEqual(await clusterNames(), ["prod-etl"]);
  await page().locator('select[aria-label="Workspace"]').selectOption("cli:dev");
  await card("Clusters").locator(".cmp-name", { hasText: "etl-shared" }).waitFor();
  world = {};
});

test("Refresh does nothing while a read is out, and says so", { skip }, async () => {
  await openCompute();
  const release = holdDev();
  const from = app.calls.length;
  const refresh = page().locator(".cmp button", { hasText: "Refresh" });
  await refresh.click();
  await page().waitForFunction(() => document.querySelector(".cmp .uc-head button[aria-disabled='true']"));
  assert.strictEqual(await refresh.getAttribute("aria-disabled"), "true");
  await refresh.click({ force: true });
  release();
  await card("Clusters").locator("table").waitFor();
  assert.strictEqual(app.calls.slice(from).filter((c) => c.method === "databricks_compute").length, 1);
  assert.strictEqual(await refresh.getAttribute("aria-disabled"), null);
  world = {};
});

test("leaving while a read is out and coming back shows the answer, not a stuck loading line", { skip }, async () => {
  await openCompute();
  const release = holdDev();
  await page().locator(".cmp button", { hasText: "Refresh" }).click();
  await page().evaluate(() => go("home"));
  await page().evaluate(() => go("workspaces"));
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().waitForFunction(() => state.view === "databricks_compute");
  release();
  await card("Clusters").locator(".cmp-name", { hasText: "etl-shared" }).waitFor({ timeout: 5000 });
  world = {};
});

test("coming back after Settings points the connection at another workspace reads that workspace", { skip }, async () => {
  await openCompute();
  assert.ok((await clusterNames()).includes("etl-shared"));
  const from = app.calls.length;
  world = { host: OTHER };
  await page().evaluate(() => go("home"));
  await page().evaluate(() => go("workspaces"));
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await card("Clusters").locator(".cmp-name", { hasText: "prod-etl" }).waitFor({ timeout: 10000 });
  assert.deepStrictEqual(await clusterNames(), ["prod-etl"]);
  assert.strictEqual(await page().locator('select[aria-label="Workspace"] option:checked').textContent(), "dev (adb-9999999999999999.9)");
  assert.strictEqual(app.calls.slice(from).filter((c) => c.method === "databricks_compute").length, 1);
  world = {};
});

test("only reads: the view's only Databricks calls are the connections list and databricks_compute", { skip }, () => {
  const dbx = new Set(app.calls.map((c) => c.method).filter((m) => /databricks|engine_/.test(m)));
  assert.deepStrictEqual([...dbx].sort(), ["databricks_compute", "databricks_sync_pairs", "engine_connections"]);
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
