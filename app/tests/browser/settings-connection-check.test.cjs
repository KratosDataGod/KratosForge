// Settings > Connections > Check (Preview, connections.js, PAR-003; mockup screens 2a to 2d): one Check per
// connection, the Fabric sign-in included, and one result shape on every platform: Signed in as, Scope,
// You may, then each problem with its fix. The engine (connection_check) is a fake here: no platform is called.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const conn = (x) => ({ label: "", key: "", host: "", account: "", method: "", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "", ...x });
const PROFILES = () => ({
  active: "default",
  profiles: [
    { id: "default", name: "This PC and Fabric", kind: "fabric", active: true, problems: [],
      connections: [conn({ id: "fabric", platform: "fabric", method: "app-sign-in" })] },
    { id: "team", name: "Team", kind: "hybrid", active: false, problems: [], connections: [
      conn({ id: "dev", platform: "databricks", key: "profile:team:dev", host: HOST, method: "cli-profile", cli: "dev" }),
      conn({ id: "analytics", platform: "snowflake", account: "contoso-xy12345", method: "keypair", warehouse_id: "ANALYTICS_WH", catalog: "SALES_DB" })] }],
  databricks_cli: { path: "", found: false, profiles: [] },
  snowflake_cli: { path: "", found: false, default: null, connections: [] },
});

const FABRIC_OK = { schema: "connection-check@1", platform: "fabric", ok: true, signed_in: true, identity: "dev@contoso.com", scope: "3 Fabric workspaces",
  can: ["You can see 3 workspaces."], problems: [], native: { tenant: "contoso.onmicrosoft.com", workspaces: 3 } };
const SF_OK = { schema: "connection-check@1", platform: "snowflake", ok: true, signed_in: true, identity: "SVC_ANALYTICS", scope: "role ANALYST",
  can: ["Use role ANALYST.", "Use database SALES_DB and schema PUBLIC.", "Use warehouse ANALYTICS_WH."], problems: [],
  native: { account: "contoso-xy12345", role: "ANALYST", database: "SALES_DB", schema: "PUBLIC", warehouse: "ANALYTICS_WH" } };
const DBX_WARN = { schema: "connection-check@1", platform: "databricks", ok: false, signed_in: true, identity: "dev@contoso.com",
  scope: "workspace adb-1234567890123456.7.azuredatabricks.net",
  can: ["See 3 SQL warehouses.", "See 4 clusters, 2 of which Databricks Connect can use.", "Read Unity Catalog metastore uc-westeurope.", "See 6 catalogs."],
  problems: [{ field: "warehouse", reason: "You can't use the SQL warehouse Shared Serverless.", fix: "Ask a workspace admin for CAN USE on it, or pick another warehouse in this connection.", code: "HTTP 403" },
    { field: "catalogs", reason: "Catalog finance is listed, but you can't read it.", fix: "Ask the catalog's owner for USE CATALOG on finance.", code: "" }],
  native: { host: HOST, metastore: "uc-westeurope", suggested: {} } };
const SF_BAD = { schema: "connection-check@1", platform: "snowflake", ok: false, signed_in: false, identity: "", scope: "", can: [],
  problems: [{ field: "sign-in", reason: "Snowflake refused the key pair (\"JWT token is invalid\").", fix: "Fix the sign-in in Settings > Connections, then check again.", code: "390144" }],
  native: { account: "contoso-xy12345" } };

let app;
let world;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      engine_profiles: PROFILES,
      connection_check: (p) => {
        const out = world[p.connection];
        if (!out) throw new Error("Pick a connection from the list.");
        return out;
      },
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderConnectionsTab === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });
beforeEach(() => { world = { fabric: FABRIC_OK, "profile:team:dev": DBX_WARN, "profile:team:analytics": SF_OK }; if (app) app.calls.length = 0; });

async function openTab() {
  await page().evaluate(() => { go("home"); state.user = "dev@contoso.com"; Object.assign(cx, { checks: {}, running: {}, shown: "" });
    state.settingsTab = "connections"; go("settings"); });
  await page().locator(".cx-check-list").waitFor({ timeout: 10000 });
}
async function shot(name) {
  if (!SHOTS) return;
  const extra = await page().evaluate(() => Math.max(0, ...[...document.querySelectorAll("*")]
    .filter((el) => /auto|scroll/.test(getComputedStyle(el).overflowY)).map((el) => el.scrollHeight - el.clientHeight)));
  await page().setViewportSize({ width: 1280, height: Math.ceil(1000 + extra + 8) });
  await page().screenshot({ path: path.join(SHOTS, name) });
  await page().setViewportSize({ width: 1280, height: 1000 });
}
const row = (name) => page().locator(".cx-check-list tbody tr", { has: page().locator("b", { hasText: new RegExp(`^${name}$`) }) });
async function check(name) {
  await row(name).getByRole("button", { name: `Check ${name}` }).click();
  await page().locator(".cx-result h2", { hasText: `Check: ${name}` }).waitFor();
}

test("the list has one Check per connection, the Fabric sign-in first, and nothing checked yet", { skip }, async () => {
  await openTab();
  const card = page().locator(".cx-checks");
  assert.match(await card.textContent(), /^Connections.*Preview.*Add connection\.\.\..*Each check reads who you are and what you may do\. It starts no job, resumes no warehouse and uses no compute\./);
  assert.deepStrictEqual(await page().locator(".cx-check-list thead th").allTextContents(), ["Connection", "Platform", "Last check", "Check"]);
  const rows = await page().locator(".cx-check-list tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].slice(0, 3).map((c) => c.textContent)));
  assert.deepStrictEqual(rows, [
    ["Your sign-indev@contoso.com", "Microsoft Fabric", "Not checked"],
    ["devadb-1234567890123456.7.azuredatabricks.net", "Azure Databricks", "Not checked"],
    ["analyticscontoso-xy12345", "Snowflake", "Not checked"]]);
  assert.ok(!app.calls.some((c) => c.method === "connection_check"), "nothing is checked until Check");
  await check("Your sign-in");
  assert.deepStrictEqual(app.calls.filter((c) => c.method === "connection_check").map((c) => c.params), [{ connection: "fabric" }]);
  assert.match(await row("Your sign-in").textContent(), /Ready\s*just now/);
  await page().evaluate(() => { cx.shown = ""; cxDraw(document.querySelector(".connections")); });
  await shot("2a-check-list.png");
});

test("Ready: Signed in as, Scope and You may, with no problems", { skip }, async () => {
  await openTab();
  await check("analytics");
  const r = page().locator(".cx-result");
  assert.match(await r.locator(".row").textContent(), /Check: analytics\s*Snowflake · just now\s*Check again/);
  assert.match(await r.locator(".cx-status").textContent(), /^Ready\s*Signed in, and the role can use the warehouse and database this connection names\.$/);
  const kv = await r.locator("dl dt, dl dd").allTextContents();
  assert.deepStrictEqual(kv, ["Signed in as", "SVC_ANALYTICS (key pair)",
    "Scope", "Account contoso-xy12345 · role ANALYST · database SALES_DB · warehouse ANALYTICS_WH (not resumed)",
    "You may", "Use role ANALYST · Use database SALES_DB and schema PUBLIC · Use warehouse ANALYTICS_WH"]);
  assert.strictEqual(await r.locator("h3", { hasText: "Problems" }).count(), 0);
  assert.match(await row("analytics").locator("td").nth(2).textContent(), /^Ready\s*just now$/);
  await shot("2b-check-ready.png");
});

test("With problems: the count on the row, and each problem with its fix in the platform's words", { skip }, async () => {
  await openTab();
  await check("Your sign-in");
  await check("dev");
  assert.match(await row("dev").locator("td").nth(2).textContent(), /^2 problems\s*just now$/);
  const r = page().locator(".cx-result");
  assert.match(await r.locator(".cx-status").textContent(), /^Ready, with problems\s*Signed in, but two things this connection names can't be used\.$/);
  assert.match(await r.locator("dl").textContent(), /Signed in asdev@contoso\.com \(Databricks CLI dev\)ScopeWorkspace adb-1234567890123456\.7 · metastore uc-westeuropeYou maySee 3 SQL warehouses · See 4 clusters, 2 of which Databricks Connect can use · Read Unity Catalog metastore uc-westeurope · See 6 catalogs/);
  const probs = await r.locator(".cx-prob").evaluateAll((ps) => ps.map((p) => [p.querySelector("b").textContent, p.querySelector("span").textContent]));
  assert.deepStrictEqual(probs, [
    ["You can't use the SQL warehouse Shared Serverless.", "Ask a workspace admin for CAN USE on it, or pick another warehouse in this connection."],
    ["Catalog finance is listed, but you can't read it.", "Ask the catalog's owner for USE CATALOG on finance."]]);
  await shot("2c-check-problems.png");
});

test("Couldn't check: the platform's reason and its fix, with no identity shown", { skip }, async () => {
  world["profile:team:analytics"] = SF_BAD;
  await openTab();
  await check("Your sign-in");
  await check("analytics");
  assert.match(await row("analytics").locator("td").nth(2).textContent(), /^Couldn't check\s*just now$/);
  const r = page().locator(".cx-result");
  assert.match(await r.locator(".cx-status").textContent(), /^Couldn't check\s*Snowflake didn't accept the sign-in, so nothing else was checked\.$/);
  assert.strictEqual(await r.locator("dl").count(), 0);
  assert.match(await r.locator(".cx-prob").textContent(), /Snowflake refused the key pair \("JWT token is invalid"\)\.Fix the sign-in in Settings > Connections, then check again\./);
  await shot("2d-check-failed.png");
  // Check again runs the same check once more.
  world["profile:team:analytics"] = SF_OK;
  await r.getByRole("button", { name: "Check again" }).click();
  await page().locator(".cx-status", { hasText: "Ready" }).waitFor();
  assert.strictEqual(app.calls.filter((c) => c.method === "connection_check" && c.params.connection === "profile:team:analytics").length, 2);
});

test("a check the engine refuses leaves the row as it was", { skip }, async () => {
  world.fabric = null;
  await openTab();
  await row("Your sign-in").getByRole("button", { name: "Check Your sign-in" }).click();
  await page().locator("#toast", { hasText: "Couldn't check Your sign-in" }).waitFor();
  assert.match(await row("Your sign-in").locator("td").nth(2).textContent(), /^Not checked$/);
  assert.strictEqual(await page().locator(".cx-result").count(), 0);
});

test("Add connection... goes to the Add a connection card", { skip }, async () => {
  await openTab();
  await page().locator(".cx-checks").getByRole("button", { name: "Add connection..." }).click();
  assert.ok(await page().evaluate(() => document.activeElement?.classList.contains("cx-add")));
});

test("the Check card and its result have no serious axe findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await openTab();
  await check("dev");
  assert.deepStrictEqual(await axeFindings(page(), "#view .cx-checks"), []);
  assert.deepStrictEqual(await axeFindings(page(), "#view .cx-result"), []);
});

test("by keyboard: Check keeps the focus on its row's button while it runs and after, and so does Check again", { skip }, async () => {
  let release;
  world["profile:team:analytics"] = new Promise((r) => { release = () => r(SF_OK); });
  await openTab();
  const b = row("analytics").getByRole("button", { name: "Check analytics" });
  await b.focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.activeElement?.textContent === "Checking…");
  assert.strictEqual(await page().evaluate(() => document.activeElement.getAttribute("aria-label")), "Check analytics");
  assert.strictEqual(await b.getAttribute("aria-disabled"), "true");
  await page().keyboard.press("Enter");   // a second press while it runs starts nothing
  release();
  await page().locator(".cx-result h2", { hasText: "Check: analytics" }).waitFor();
  assert.strictEqual(app.calls.filter((c) => c.method === "connection_check").length, 1);
  assert.strictEqual(await page().evaluate(() => document.activeElement.getAttribute("aria-label")), "Check analytics");
  assert.strictEqual(await b.getAttribute("aria-disabled"), null);
  await page().locator(".cx-result button", { hasText: "Check again" }).focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.activeElement?.textContent === "Check again" && !document.activeElement.getAttribute("aria-disabled"));
  assert.strictEqual(app.calls.filter((c) => c.method === "connection_check").length, 2);
});

// A window 960 px wide, and 200% (a 1440 x 940 window at twice the size is 720 x 470 of page): the page never
// scrolls sideways, and the list and a result with problems fit the window.
for (const [name, size] of [["960 px", { width: 960, height: 800 }], ["200%", { width: 720, height: 470 }]]) {
  test(`at ${name}, the list and the result fit the window`, { skip }, async () => {
    await page().setViewportSize(size);
    try {
      await openTab();
      await check("dev");
      const m = await page().evaluate(() => {
        const view = document.querySelector("#view").getBoundingClientRect();
        const fits = (sel) => { const r = document.querySelector(sel).getBoundingClientRect(); return r.left >= view.left - 1 && r.right <= view.right + 1; };
        const btns = [...document.querySelectorAll(".cx-check-list button, .cx-result button")].every((b) => b.getBoundingClientRect().right <= view.right + 1);
        return { doc: document.documentElement.scrollWidth - window.innerWidth, list: fits(".cx-checks"), result: fits(".cx-result"), btns };
      });
      assert.deepStrictEqual(m, { doc: 0, list: true, result: true, btns: true });
    } finally {
      await page().setViewportSize({ width: 1280, height: 1000 });
    }
  });
}

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
