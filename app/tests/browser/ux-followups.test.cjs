// Two UX follow-ups from the cov8 coverage round. The command bar (features.js) says "Nothing matches. Try fewer
// letters." when typed text matches nothing, even though it still offers the page filter. On the warehouse
// project's Compare view (whproject.js), a failed "Take the warehouse's version" says why beside the button, so
// the button can be clicked again at once: an error toast used to sit over it and take the click.
// Engine calls are answered with the engine's replies (warehouse_project_service.py); nothing reaches Fabric.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, sqlRunMocks } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const DEV = { kind: "warehouse", workspace_id: "ws1", workspace_name: "Sales Dev", item_id: "wh1", name: "WH_Gold" };
const REPO = "C:\\src\\sales-platform";
const MINE = { repo: REPO, repo_label: "sales-platform", folder: "WH_Gold.Warehouse", name: "WH_Gold" };
const FILES = [{ path: "dbo/Tables/DimCustomer.sql", git: "", version: "v1", kind: "table", schema: "dbo", name: "DimCustomer", problem: "" }];
// warehouse_compare.compare: one object only in the warehouse, so taking it asks nothing first.
const COMPARE = {
  objects: [{ kind: "view", schema: "dbo", name: "vw_Sales", state: "only_warehouse", warehouse_text: "CREATE VIEW dbo.vw_Sales AS SELECT 1 AS x\nGO\n" }],
  counts: { changed: 0, only_project: 0, only_warehouse: 1, same: 0 }, unread: [],
};

let writes = [];  // what wh_project_write answers next: an Error to throw, or the reply's lists
const lists = (o) => ({ added: [], changed: [], same: [], skipped: [], ...o });
function writeReply(p, o) {
  const l = lists(o);
  return { repo: p.repo, folder: p.folder, dry_run: !!p.dry_run, created: false, ...l,
    counts: { added: l.added.length, changed: l.changed.length, same: l.same.length, skipped: l.skipped.length } };
}

// The warehouse catalog as Fabric answers the compare's scripting queries: one view.
function catalog({ query }) {
  const cols = (...names) => names.map((name) => ({ name, type: "nvarchar" }));
  if (/FROM sys\.sql_modules AS m\nJOIN/.test(query)) {
    return { columns: cols("schema_name", "object_name", "object_type", "definition"), rows: [["dbo", "vw_Sales", "V", "CREATE VIEW dbo.vw_Sales AS SELECT 1 AS x"]] };
  }
  if (/FROM sys\.schemas AS s WHERE/.test(query)) return { columns: cols("name"), rows: [] };
  if (/FROM sys\.columns/.test(query)) {
    return { columns: cols("schema_name", "object_name", "column_name", "type_name", "max_length", "precision", "scale", "is_nullable"), rows: [] };
  }
  if (/FROM sys\.objects/.test(query)) return { columns: cols("schema_name", "object_name", "object_type"), rows: [["dbo", "vw_Sales", "V"]] };
  return { columns: cols("x"), rows: [[1]] };
}

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  const runs = sqlRunMocks(catalog);
  app = await openApp({
    engine: ["sql_format", "sql_analyze", "sql_queries_list"],
    mocks: {
      ...runs,
      sql_start: (p) => (p.dry_run ? { dry_run: true, permission: "warehouse_write", refused: null, statements: [] }
        : { ...runs.sql_start(p), target: "warehouse" }),
      sql_status: (p) => ({ ...runs.sql_status(p), target: "warehouse" }),
      list_notebooks: () => [],
      meta_project: () => ({ environments: { dev: { workspace_id: "ws1" } } }),
      wh_projects_list: () => ({ repos: [{ repo: REPO, label: "sales-platform" }], projects: [MINE] }),
      wh_project_files: ({ repo, folder }) => ({ repo, folder, branch: "main", files: FILES, sqlproj: true, platform: true, note: "" }),
      wh_project_compare: ({ repo, folder }) => ({ repo, folder, ...structuredClone(COMPARE) }),
      wh_project_write: (p) => {
        const next = writes.shift();
        if (next instanceof Error) throw next;
        return writeReply(p, next || {});
      },
    },
  });
  await page().waitForSelector("#rail-main .rail-item");
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

test("the command bar says nothing matches when typed text matches nothing, and still offers the page filter", { skip }, async () => {
  await page().evaluate(() => { document.getElementById("palette")?.remove(); closeDialog(); go("home"); });
  await page().keyboard.press("Control+k");
  const bar = page().locator("#palette");
  await bar.waitFor();
  await page().keyboard.type("zzqq no such thing");
  await bar.locator(".palette-empty", { hasText: "Nothing matches. Try fewer letters." }).waitFor({ timeout: 5000 });
  assert.strictEqual(await bar.locator(".palette-empty").innerText(), "Nothing matches. Try fewer letters.");
  assert.deepStrictEqual(await bar.locator(".palette-item").allInnerTexts(), ['Show only items matching "zzqq no such thing" on this page']);
  // Text that matches something shows no such message.
  await page().locator("#palette input").fill("settings");
  await bar.locator(".palette-item", { hasText: "Settings" }).first().waitFor();
  assert.strictEqual(await bar.locator(".palette-empty").count(), 0);
  await page().keyboard.press("Escape");
  await bar.waitFor({ state: "detached" });
  assert.deepStrictEqual(app.errors, []);
});

// Waits until the n-th write has been answered and the page has drawn what it said.
async function written(n) {
  const sent = () => app.calls.filter((c) => c.method === "wh_project_write").length;
  for (let i = 0; i < 300 && sent() < n; i++) await page().evaluate(() => new Promise(requestAnimationFrame));
  assert.strictEqual(sent(), n, `write ${n} was sent`);
  await page().evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 50)))));
}

// Whether a real click at the centre of the button reaches the button, and not something over it.
const hitsButton = (name) => page().evaluate((name) => {
  const b = [...document.querySelectorAll(".wh-cmp-actions button")].find((x) => x.textContent.trim() === name);
  const r = b.getBoundingClientRect();
  return b.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
}, name);

test("Compare: a failed Take the warehouse's version says why beside the button, which takes the next click at once", { skip }, async () => {
  await page().evaluate((wh) => { document.getElementById("palette")?.remove(); closeDialog(); openWarehouseQuery(wh); }, DEV);
  await page().waitForSelector(".warehouse-page .sql-edit .cm-editor");
  await page().getByRole("tab", { name: "Project" }).click();
  await page().locator(".wh-project").getByRole("button", { name: "Compare with WH_Gold" }).click();
  const ask = page().getByRole("dialog", { name: /Run this query in Fabric on WH_Gold\?/ });
  // The once-per-warehouse "Run in Fabric" question, when it's asked, comes before the compare view.
  await page().locator(".wh-cmp, .dialog").first().waitFor();
  if (await ask.isVisible()) await ask.getByRole("button", { name: "Run in Fabric" }).click();
  const cmp = page().locator(".wh-cmp");
  await cmp.waitFor();
  const take = cmp.getByRole("button", { name: "Take the warehouse's version" });
  await take.waitFor();
  // The "Reading WH_Gold's catalog..." note goes; only what the failed write shows is checked here.
  await page().evaluate(() => toastClose());
  const why = cmp.locator(".wh-cmp-actions [role=alert]");

  writes = [new Error("The disk is full.")];
  await take.click();
  await written(1);
  assert.ok(await hitsButton("Take the warehouse's version"), "nothing sits over the button");
  await why.getByText("Couldn't write the file. The disk is full.").waitFor({ timeout: 5000 });

  writes = [{ skipped: [{ kind: "view", name: "dbo.vw_Sales", why: "It isn't a table, view, procedure, function or schema with a name." }] }];
  await take.click({ timeout: 3000 });  // a real click, not one dispatched under whatever covers the button
  await written(2);
  assert.ok(await hitsButton("Take the warehouse's version"), "nothing sits over the button");
  await why.getByText("dbo.vw_Sales wasn't written. It isn't a table, view, procedure, function or schema with a name.").waitFor({ timeout: 5000 });
  // Picking an object in the list redraws the pane, so an earlier object's error doesn't stay under it.
  await cmp.locator(".wh-cmp-list").getByRole("button", { name: /dbo\.vw_Sales/ }).click();
  await page().waitForFunction(() => !document.querySelector(".wh-cmp-actions [role=alert]")?.textContent);

  writes = [{ added: [{ kind: "view", name: "dbo.vw_Sales", path: "dbo/Views/vw_Sales.sql" }] }];
  await take.click({ timeout: 3000 });
  await page().locator("#toast", { hasText: "Wrote dbo/Views/vw_Sales.sql from WH_Gold. Commit it in Source control." }).waitFor();
  await cmp.getByRole("button", { name: "Same 1" }).waitFor();
  assert.deepStrictEqual(app.calls.filter((c) => c.method === "wh_project_write").map((c) => c.params.objects[0].name), ["vw_Sales", "vw_Sales", "vw_Sales"]);
  assert.deepStrictEqual(app.errors, []);
});
