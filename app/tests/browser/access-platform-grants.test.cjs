// PB-146: OneLake > Access > Databricks and Snowflake (Preview), in a real browser (see harness.cjs for how to
// run it). The tab lists the Databricks and Snowflake connections from Settings, sends exactly the connections
// and objects entered (a line is a table unless it starts with its kind), shows who holds what with the flags
// in warning ink (advisory, not red), says which connection and role read each platform, lists objects that
// couldn't be read, and sends no write. axe finds nothing serious and there are no page errors.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, startupReads, axeSource, axeFindings } = require("./harness.cjs");

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;
const WRITES = ["access_set_role", "access_save_role", "access_delete_role"];

// engines_service.access_platform_grants: grants_review.review(parts) | {not_signed_in}.
const REVIEW = {
  schema: "kratosforge.grants-review/1", read_only: true,
  platforms: [
    { platform: "databricks", connection: "Contoso dev", read_as: "the account signed in to adb-123.azuredatabricks.net", objects: 2, unread: 1 },
    { platform: "snowflake", connection: "Contoso prod", read_as: "role SECURITYADMIN", objects: 1, unread: 0 },
  ],
  people: [
    { platform: "databricks", connection: "Contoso dev", read_as: "", principal: "dana@contoso.com", kind: "user",
      grants: [{ object: "main.sales.orders", object_kind: "table", privileges: ["MODIFY", "SELECT"] }],
      flags: ["Can change main.sales.orders directly (MODIFY). Granting it to a group is easier to review."] },
    { platform: "snowflake", connection: "Contoso prod", read_as: "", principal: "LOADER", kind: "role",
      grants: [{ object: "SALES.RAW.ORDERS", object_kind: "table", privileges: ["INSERT"], grant_option: ["INSERT"] }],
      flags: ["Can pass on INSERT on SALES.RAW.ORDERS to other roles (WITH GRANT OPTION)"] },
    { platform: "databricks", connection: "Contoso dev", read_as: "", principal: "data-engineers", kind: "group",
      grants: [{ object: "main.sales.orders", object_kind: "table", privileges: ["SELECT"] }], flags: [] },
  ],
  flagged: 2,
  unread: [{ platform: "databricks", connection: "Contoso dev", kind: "table", name: "main.hr.salaries",
    error: "The account signed in to adb-123.azuredatabricks.net can't read the grants on main.hr.salaries. Ask its owner or a metastore admin for MANAGE or ownership, or review it in Catalog Explorer." }],
  not_signed_in: [],
};

const mocks = {
  engine_connections: () => ({ connections: [{ key: "cli:dev", name: "Contoso dev", host: "adb-123.azuredatabricks.net" }] }),
  engine_profiles: () => ({ profiles: [{ id: "team", connections: [{ id: "prod", label: "Contoso prod", platform: "snowflake", account: "contoso", role: "SECURITYADMIN" }] }] }),
  access_platform_grants: () => JSON.parse(JSON.stringify(REVIEW)),
};

before(async () => {
  if (skip) return;
  app = await openApp({ mocks });
  await startupReads(app);
  await page().evaluate(() => { state.user = "chris@contoso.com"; });
});
after(async () => { if (app) await app.close(); });
beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => { accessPage.grants = { dbx: "", sf: "", dbxObjects: "", sfObjects: "", read: null, reading: false, conns: null }; go("home"); });
});

async function openTab() {
  await page().evaluate(() => { catalogPage.tab = "access"; accessPage.view = "platforms"; go("onelake"); });
  await page().getByLabel("Unity Catalog objects").waitFor();
}

test("the tab is a view of Access, with no Preview tag (WR-1375), that says it's read only", { skip }, async () => {
  await openTab();
  const seg = page().getByRole("group", { name: "Show" });
  assert.match(await seg.innerText(), /Databricks and Snowflake/);
  assert.doesNotMatch(await seg.innerText(), /Preview/, "no Preview tag (WR-1375)");
  assert.match(await page().locator("#view .page-head .sub").innerText(),
    /^Who holds grants on your Databricks and Snowflake objects, read with each connection\. It's read only, so change grants in Catalog Explorer or in Snowflake\.$/);
  assert.strictEqual(await page().getByLabel("Databricks connection").inputValue(), "cli:dev");
  assert.strictEqual(await page().getByLabel("Snowflake connection").inputValue(), "profile:team:prod");
});

test("Read grants sends exactly the connections and objects entered, and shows who holds what", { skip }, async () => {
  await openTab();
  await page().getByLabel("Unity Catalog objects").fill("main.sales.orders\nschema main.sales\n\n");
  await page().getByLabel("Snowflake objects").fill("view sales.raw.daily");
  const from = app.calls.length;
  await page().getByRole("button", { name: "Read grants" }).click();
  await page().getByText("2 grants to look at.").waitFor();
  await page().waitForFunction(() => /^Grants read for 3 people, groups or roles\. 2 grants to look at\.$/
    .test(document.getElementById("announce")?.textContent || ""));
  assert.ok(await page().evaluate(() => document.activeElement?.classList.contains("grant-results")),
    "focus moves to the results the redraw put in place of the button");
  const calls = app.calls.slice(from).filter((c) => c.method === "access_platform_grants").map((c) => c.params);
  assert.deepStrictEqual(calls, [{ databricks: "cli:dev", snowflake: "profile:team:prod",
    databricks_objects: [{ kind: "table", name: "main.sales.orders" }, { kind: "schema", name: "main.sales" }],
    snowflake_objects: [{ kind: "view", name: "sales.raw.daily" }] }]);
  assert.deepStrictEqual(app.calls.slice(from).filter((c) => WRITES.includes(c.method)), []);
  const text = await page().locator("#view .estate").last().innerText();
  assert.match(text, /Read as Databricks Contoso dev: the account signed in to adb-123\.azuredatabricks\.net; Snowflake Contoso prod: role SECURITYADMIN\./);
  assert.match(text, /Each one is flagged next to its person, group or role\./);
  assert.match(text, /SALES\.RAW\.ORDERS: INSERT \(with grant option: INSERT\)/);
  assert.match(text, /1 object couldn't be read in full\.\s*main\.hr\.salaries: The account signed in/);
  const flag = page().locator(".grant-flag").first();
  const [color, danger] = await flag.evaluate((el) => [getComputedStyle(el).color,
    getComputedStyle(document.documentElement).getPropertyValue("--danger").trim()]);
  assert.notStrictEqual(color, danger);  // advisory: warning ink, not the failure red
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".page"), []);
});

test("with no objects named for a platform, that platform isn't sent", { skip }, async () => {
  await openTab();
  await page().getByLabel("Snowflake objects").fill("sales.raw.orders");
  const from = app.calls.length;
  await page().getByRole("button", { name: "Read grants" }).click();
  await page().getByText("2 grants to look at.").waitFor();
  const [params] = app.calls.slice(from).filter((c) => c.method === "access_platform_grants").map((c) => c.params);
  assert.deepStrictEqual(params, { databricks: "", databricks_objects: [], snowflake: "profile:team:prod",
    snowflake_objects: [{ kind: "table", name: "sales.raw.orders" }] });
});
