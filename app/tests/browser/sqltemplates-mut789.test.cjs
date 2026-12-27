// SQL from a template (sqltemplates.js), what the other tests leave unchecked: the gallery opening on its
// first group, a built-in template's description in its detail and in a copy, Open held while a field
// is empty, the new template's field limits and where it is saved, a repository template edited without
// a group of its own, an import refused said as an error, a SQL analytics endpoint offered each of the security
// templates that only read, and a name or a list of names is checked at
// its 128 character limit, for an empty name in the list and for a ] in it. The template calls are
// mocked; what the person sees is checked.
// Mutation batch 789 (docs/quality/mutation/batch-789.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const ENDPOINT = { kind: "endpoint", name: "LH_Silver", workspace_id: "ws1", item_id: "lh1" };

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    sql_templates_list: () => ({ places: [{ id: "mine", label: "My templates" }, { id: "repo1", label: "sales-repo" }], notes: [], templates: [
      { place: "mine", place_label: "My templates", name: "top.sql", title: "Top rows", group: "", description: "", endpoint: false, sql: "SELECT 1" },
      { place: "repo1", place_label: "sales-repo", name: "repo.sql", title: "Repo one", group: "", description: "", endpoint: false, sql: "SELECT 2" }] }),
    sql_analyze: () => ({ outcome: { status: "no_known_problems", text: "No known problems." }, diagnostics: [] }),
    sql_template_export: () => { throw new Error("PermissionError: Downloads is full."); },
    sql_template_import: () => { throw new Error("PermissionError: My templates is read-only."); },
  } });
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => { closeDialog(); closeDialog(); });
  app.errors.length = 0;
});

test("the gallery opens on its first group, with that group's templates", { skip }, async () => {
  await page().evaluate((ref) => openSqlTemplates(ref, () => {}), { kind: "warehouse", workspace_id: "ws1", item_id: "wh1", name: "WH_Gold" });
  const dialog = page().locator(".sqlt-dialog");
  await dialog.locator(".sqlt-card").first().waitFor();
  assert.strictEqual(await dialog.locator('.sqlt-group[aria-current="true"]').innerText(), "Tables");
  assert.deepStrictEqual(await dialog.locator(".sqlt-group.on").allInnerTexts(), ["Tables"]);
  assert.strictEqual(await dialog.locator(".sqlt-card b").first().innerText(), "Create a table");
  await page().evaluate(() => closeDialog());
});

const WH = { kind: "warehouse", workspace_id: "ws1", item_id: "wh1", name: "WH_Gold" };

test("a template shows its description, which a copy keeps; an emptied field holds Open", { skip }, async () => {
  await page().evaluate((ref) => openSqlTemplates(ref, () => {}), WH);
  const dialog = page().locator(".sqlt-dialog");
  const detail = dialog.locator(".sqlt-detail");
  await detail.getByRole("heading", { name: "Create a table" }).waitFor();
  assert.strictEqual(await detail.locator("p.muted-text").first().innerText(), "A new table with typed columns");
  const openBtn = detail.getByRole("button", { name: "Open in a new tab" });
  assert.ok(await openBtn.isEnabled());
  await detail.getByLabel("schema name").fill("");
  assert.ok(await openBtn.isDisabled(), "an empty field holds Open");
  await detail.getByRole("button", { name: "Make a copy" }).click();
  assert.strictEqual(await dialog.getByLabel("Description", { exact: true }).inputValue(), "A new table with typed columns");
  assert.strictEqual(await dialog.getByLabel("Title", { exact: true }).getAttribute("maxlength"), "100");
  assert.strictEqual(await dialog.getByLabel("Group", { exact: true }).getAttribute("maxlength"), "200");
  const saveTo = dialog.getByLabel("Save to");
  assert.deepStrictEqual(await saveTo.locator("option").allInnerTexts(), ["My templates (this PC)", "sales-repo (Git: sql-templates folder)"]);
  assert.strictEqual(await saveTo.inputValue(), "mine");
  await page().evaluate(() => closeDialog());
});

test("editing a repository's template leaves its group empty when it has none of its own", { skip }, async () => {
  await page().evaluate((ref) => openSqlTemplates(ref, () => {}), WH);
  const dialog = page().locator(".sqlt-dialog");
  await dialog.getByRole("button", { name: "sales-repo", exact: true }).click();
  await dialog.locator(".sqlt-card", { hasText: "Repo one" }).click();
  await dialog.locator(".sqlt-detail").getByRole("button", { name: "Edit" }).click();
  await dialog.getByRole("heading", { name: "Edit Repo one" }).waitFor();
  assert.strictEqual(await dialog.getByLabel("Group", { exact: true }).inputValue(), "");
  assert.strictEqual(await dialog.getByLabel("Save to").inputValue(), "repo1", "it stays in its repository");
  await page().evaluate(() => closeDialog());
});

test("an import that is refused is said as an error", { skip }, async () => {
  await page().evaluate(() => { toastClose(); openSqlTemplates({ kind: "warehouse", workspace_id: "ws1", item_id: "wh1", name: "WH_Gold" }, () => {}); });
  const picker = page().getByLabel("Choose a template file");
  await picker.waitFor({ state: "attached" });
  await picker.evaluate((el) => {
    const dt = new DataTransfer();
    dt.items.add(new File(["SELECT 1"], "mine.sql"));
    el.files = dt.files;
    el.dispatchEvent(new Event("change"));
  });
  const t = page().locator("#toast");
  await t.getByText("Couldn't import the template: PermissionError: My templates is read-only.").waitFor();
  assert.strictEqual(await t.getAttribute("role"), "alert");
  await page().evaluate(() => closeDialog());
});

test("your template's Export, refused, is said as an error; its Delete asks in red", { skip }, async () => {
  await page().evaluate(() => { toastClose(); openSqlTemplates({ kind: "warehouse", workspace_id: "ws1", item_id: "wh1", name: "WH_Gold" }, () => {}); });
  const dialog = page().locator(".sqlt-dialog");
  await dialog.getByRole("button", { name: "My templates", exact: true }).click();
  await dialog.locator(".sqlt-card", { hasText: "Top rows" }).click();
  await dialog.locator(".sqlt-detail").getByRole("button", { name: "Export" }).click();
  const t = page().locator("#toast");
  await t.getByText("Couldn't export the template: PermissionError: Downloads is full.").waitFor();
  assert.strictEqual(await t.getAttribute("role"), "alert");
  await dialog.locator(".sqlt-detail").getByRole("button", { name: "Delete" }).click();
  const confirm = page().getByRole("dialog", { name: "Delete template" });
  assert.match(await confirm.getByRole("button", { name: "Delete" }).getAttribute("class"), /danger-solid/);
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await page().locator(".sqlt-dialog").waitFor();
  await page().evaluate(() => closeDialog());
});

test("a SQL analytics endpoint is offered the three security templates that only read", { skip }, async () => {
  await page().evaluate((ref) => openSqlTemplates(ref, () => {}), ENDPOINT);
  const dialog = page().locator(".sqlt-dialog");
  await dialog.getByRole("button", { name: "Security", exact: true }).click();
  await dialog.locator(".sqlt-card").first().waitFor();
  assert.deepStrictEqual(await dialog.locator(".sqlt-card b").allInnerTexts(),
    ["Grant read on a schema", "Column-level security", "Row-level security"]);
  await page().evaluate(() => closeDialog());
  assert.deepStrictEqual(app.errors, []);
});

test("a name and a list of names are checked at 128 characters, for an empty name, and for ]", { skip }, async () => {
  const out = await page().evaluate(() => {
    const n128 = "a".repeat(128), n129 = "a".repeat(129);
    return [
      sqlTemplateProblem("sysname", n128), sqlTemplateProblem("sysname", n129),
      sqlTemplateProblem("columns", `Id, ${n128}`), sqlTemplateProblem("columns", `Id, ${n129}`),
      sqlTemplateProblem("columns", "Id,,Name"), sqlTemplateProblem("columns", "Id, Na]me"),
    ];
  });
  const NAME = "Use a name of up to 128 characters without ] or a line break.";
  const LIST = "List names separated by commas, without ].";
  assert.deepStrictEqual(out, ["", NAME, "", LIST, LIST, LIST]);
});
