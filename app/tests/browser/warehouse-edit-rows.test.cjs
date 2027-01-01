// S35 (WR-1371): Edit rows in the SQL page's result grid, on a Fabric warehouse, in a real browser (see
// harness.cjs for how to run it). The engine is mocked: what it builds and refuses is tested in
// sidecar/tests/test_sql_grid_edit.py. These check that the page sends only rows and values (never SQL),
// shows the engine's statements before anything runs, saves through the change confirm, and keeps the
// edits when a save is rolled back; and the keyboard and screen reader paths UX asked for.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, sqlRunMocks } = require("./harness.cjs");

const DEV = { kind: "warehouse", workspace_id: "ws1", workspace_name: "Sales Dev", item_id: "wh1", name: "WH_Gold" };
const ENDPOINT = { kind: "endpoint", workspace_id: "ws1", workspace_name: "Sales Dev", item_id: "lh1", name: "Sales" };
const QUERY = "SELECT order_id, status FROM dbo.orders";
const COLUMNS = [{ name: "order_id", type: "int64" }, { name: "status", type: "string" }];
const ROWS = [[1041, "Shipped"], [1042, "Open"], [1043, null]];

let app;
let saveAs = "completed";
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;
const edits = () => app.calls.filter((c) => c.method === "sql_grid_edit").map((c) => c.params);

function planFor(p) {
  const lines = p.changes.map((c) => (c.delete ? `Delete the row with order_id ${ROWS[c.row][0]}`
    : c.insert ? "Add a row: order_id 1046" : `Row with order_id ${ROWS[c.row][0]}: status ${ROWS[c.row][1]} → ${c.set.status}`));
  const statements = p.changes.map((c) => (c.delete ? `DELETE FROM [dbo].[orders] WHERE [order_id] = ${ROWS[c.row][0]}`
    : c.insert ? "INSERT INTO [dbo].[orders] ([order_id]) VALUES (1046)"
      : `UPDATE [dbo].[orders] SET [status] = N'${c.set.status}' WHERE [order_id] = ${ROWS[c.row][0]}`));
  return { table: "dbo.orders", statements, changes: lines, unmatched: [] };
}

before(async () => {
  if (skip) return;
  const runs = sqlRunMocks(() => ({ columns: COLUMNS, rows: ROWS }));
  app = await openApp({
    engine: ["sql_format", "sql_analyze", "sql_queries_list"],
    mocks: {
      meta_project: () => ({ environments: { dev: { workspace_id: "ws1" } } }),
      ...runs,
      sql_start: (p) => (p.dry_run ? { dry_run: true, permission: "read_only", refused: null, statements: [] }
        : { ...runs.sql_start(p), target: "warehouse" }),
      sql_status: (p) => ({ ...runs.sql_status(p), target: "warehouse" }),
      sql_grid_edit_check: ({ execution }) => ({ id: execution, editable: true, table: "dbo.orders",
        columns: [{ name: "order_id", key: true, edit: true }, { name: "status", key: true, edit: true }] }),
      sql_grid_edit: (p) => {
        const grid = planFor(p);
        if (p.dry_run) {
          return { dry_run: true, permission: "warehouse_write", refused: null, grid_edit: grid,
            statements: grid.statements.map((s, i) => ({ statement: i + 1, permission: "warehouse_write", reason: `${s.split(" ")[0]} dbo.orders changes the warehouse` })) };
        }
        return saveAs === "completed"
          ? { id: "e1", state: "completed", target: "warehouse", affected: p.changes.length, committed: true, rows: 0, seconds: 0.2, grid_edit: grid }
          : { id: "e2", state: "failed", target: "warehouse", rows: 0, seconds: 0.2, failed_batch: 1, grid_edit: grid,
            error: "Statement 1 of 2 (UPDATE [dbo].[orders] ...) matched no row, not one, so the whole save was rolled back and nothing was kept." };
      },
    },
  });
  await page().evaluate((wh) => openWarehouseQuery(wh), DEV);
  await page().waitForSelector(".warehouse-page .sql-edit .cm-editor");
  app.errors.length = 0;
});

after(async () => { await app?.close(); });

async function runQuery() {
  await page().evaluate((text) => {
    const v = sqlPage.editor.view;
    v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: text }, selection: { anchor: text.length } });
  }, QUERY);
  await page().getByRole("button", { name: "Run", exact: true }).click();
  // The first run on a warehouse asks once (warehouseRunOk).
  const first = page().getByRole("dialog").getByRole("button", { name: "Run in Fabric" });
  await Promise.race([first.waitFor({ timeout: 5000 }).then(() => first.click()).catch(() => {}),
    page().waitForFunction(() => sqlPage.tabs[sqlPage.active].result?.rows?.length === 3, null, { timeout: 5000 }).catch(() => {})]);
  await page().waitForFunction(() => sqlPage.tabs[sqlPage.active].result?.rows?.length === 3);
}
const editButton = () => page().locator(".sql-edit-btn button");
const count = () => page().locator(".sql-edit-count").textContent();

test("Edit rows is off until Allow changes is checked, and says why to a keyboard too", { skip }, async () => {
  await runQuery();
  const b = editButton();
  assert.strictEqual(await b.getAttribute("aria-disabled"), "true");
  const why = await page().locator(`#${await b.getAttribute("aria-describedby")}`).textContent();
  assert.strictEqual(why, "Check Allow changes to edit rows.");
  await b.focus();
  assert.strictEqual(await page().evaluate(() => document.activeElement?.textContent), "Edit rows", "still reachable by Tab");
  await b.click({ force: true });
  assert.strictEqual(await page().locator(".sql-edit-grid").count(), 0, "clicking it does nothing but say why");
});

test("edits, a deletion and the review: the page sends rows and values, the engine's statements are shown first", { skip }, async () => {
  await page().getByRole("checkbox", { name: "Allow changes" }).check();
  await page().waitForFunction(() => !document.querySelector(".sql-edit-btn button")?.hasAttribute("aria-disabled"));
  await editButton().click();
  const keys = page().getByRole("dialog", { name: "Which columns pick out one row of dbo.orders?" });
  assert.ok(await keys.getByRole("checkbox", { name: "order_id" }).isChecked(), "a column named like an id is suggested");
  await keys.getByRole("button", { name: "Edit rows" }).click();
  const grid = page().getByRole("grid");
  await grid.waitFor();
  await page().waitForFunction(() => document.activeElement?.matches(".sql-edit-grid td"), null, { timeout: 3000 });
  // Arrow keys move; Enter edits; Enter saves the cell.
  await page().keyboard.press("ArrowDown");
  await page().keyboard.press("ArrowRight");
  assert.strictEqual(await page().evaluate(() => document.activeElement?.dataset.r + ":" + document.activeElement?.dataset.c), "1:1");
  await page().keyboard.press("Enter");
  await page().keyboard.press("Control+A");
  await page().keyboard.type("Shipped");
  await page().keyboard.press("Enter");
  const cell = page().locator('.sql-edit-grid td[data-r="1"][data-c="1"]');
  assert.match(await cell.textContent(), /Shipped.*\(was Open\)/);
  await page().waitForFunction(() => document.activeElement?.dataset.r + ":" + document.activeElement?.dataset.c === "1:1",
    null, { timeout: 3000 });  // focus stays on the cell
  assert.strictEqual(await count(), "1 change: 1 cell");
  // A key column can't be edited.
  await page().keyboard.press("ArrowLeft");
  await page().keyboard.press("Enter");
  assert.strictEqual(await page().locator(".sql-edit-input").count(), 0);
  // Delete row, by its button; Escape on the row undoes it, as the announcement says.
  await page().getByRole("button", { name: "Delete row 1" }).click();
  await page().waitForFunction(() => /order_id 1041 marked for deletion/.test(document.getElementById("announce")?.textContent || ""),
    null, { timeout: 3000 });  // the earlier "can't be edited" message may still be there at first
  assert.match(await page().locator('.sql-edit-grid tr[data-id="0"]').textContent(), /\(to delete\)/);
  assert.strictEqual(await count(), "2 changes: 1 cell, 1 row to delete");
  await page().locator('.sql-edit-grid td[data-r="0"][data-c="1"]').focus();
  await page().keyboard.press("Escape");
  assert.strictEqual(await count(), "1 change: 1 cell");
  await page().keyboard.press("Delete");
  assert.strictEqual(await count(), "2 changes: 1 cell, 1 row to delete");

  await page().getByRole("button", { name: "Review changes" }).click();
  const review = page().getByRole("dialog", { name: "Review 2 changes to dbo.orders" });
  await review.waitFor();
  assert.match(await review.textContent(), /Row with order_id 1042: status Open → Shipped.*Delete the row with order_id 1041/s);
  assert.match(await review.locator(".sql-edit-script").textContent(), /^UPDATE \[dbo\]\.\[orders\].*;\nDELETE FROM/s);
  const sent = edits().at(-1);
  const run = await page().evaluate(() => sqlPage.tabs[sqlPage.active].exec.id);
  assert.deepStrictEqual(sent, { execution: run, keys: ["order_id"], dry_run: true,
    changes: [{ row: 1, set: { status: "Shipped" } }, { row: 0, delete: true }] }, "rows and values only, never SQL");

  await review.getByRole("button", { name: "Save changes" }).click();
  const confirm = page().getByRole("dialog", { name: "Change WH_Gold?" });
  await confirm.waitFor();
  assert.match(await confirm.textContent(), /Statement 1: UPDATE dbo\.orders changes the warehouse/);
  await confirm.getByRole("button", { name: "Run the change" }).click();
  await page().waitForFunction(() => /^Saved 2 changes to dbo\.orders/.test(document.querySelector(".sql-edit-count")?.textContent || ""));
  const saved = edits().at(-1);
  assert.deepStrictEqual([saved.confirm, saved.confirm_name, saved.dry_run], [true, "WH_Gold", undefined]);
  assert.match(await page().locator(".sql-edit-grid").textContent(), /1,042Shipped/);
  assert.doesNotMatch(await page().locator(".sql-edit-grid").textContent(), /1,041/, "the deleted row is gone");
  const h = await page().evaluate(() => sqlHistory(sqlPage.ref)[0]);
  assert.deepStrictEqual([h.change, h.affected, h.state], [true, 2, "completed"]);
  await editButton().click();  // leave Edit rows: it can't start again on rows that changed since the query read them
  const describedBy = await editButton().getAttribute("aria-describedby");
  assert.match(await page().locator(`#${describedBy}`).textContent(), /Run it again to edit more rows/);
});

test("a save that's rolled back keeps the edits and says nothing was saved", { skip }, async () => {
  saveAs = "failed";
  await runQuery();
  await page().waitForFunction(() => sqlPage.tabs[sqlPage.active].edit?.check?.editable
    && !document.querySelector(".sql-edit-btn button")?.hasAttribute("aria-disabled"));
  await editButton().click();  // the keys are remembered: no dialog this time
  await page().getByRole("grid").waitFor();
  await page().waitForFunction(() => document.activeElement?.matches(".sql-edit-grid td"), null, { timeout: 3000 });
  await page().locator('.sql-edit-grid td[data-r="2"][data-c="1"]').dblclick();
  await page().keyboard.type("Open");
  await page().keyboard.press("Enter");
  assert.match(await page().locator('.sql-edit-grid td[data-r="2"][data-c="1"]').textContent(), /Open.*\(was NULL\)/);
  await page().getByRole("button", { name: "Add row" }).click();
  await page().keyboard.type("1046");
  await page().keyboard.press("Enter");
  assert.match(await page().locator(".sql-edit-grid tr.sql-edit-new").textContent(), /\(new row\).*1046/);
  await page().getByRole("button", { name: "Review changes" }).click();
  await page().getByRole("dialog", { name: "Review 2 changes to dbo.orders" }).getByRole("button", { name: "Save changes" }).click();
  await page().getByRole("dialog", { name: "Change WH_Gold?" }).getByRole("button", { name: "Run the change" }).click();
  await page().waitForSelector(".sql-edit-failed");
  assert.match(await page().locator(".sql-edit-failed").textContent(),
    /Nothing was saved\. .*matched no row.*Your 2 changes are still here\. Run again reads the rows as they are now and clears these changes/);
  assert.strictEqual(await page().locator(".sql-edit-grid tr.sql-edit-new").count(), 1, "the edits stay");
  assert.ok(edits().at(-1).changes.some((c) => c.insert?.order_id === "1046"));
  // Discard clears them; focus stays in the grid.
  await page().getByRole("button", { name: "Discard" }).click();
  assert.strictEqual(await count(), "No changes yet");
  assert.ok(await page().evaluate(() => !!document.activeElement?.closest(".sql-edit-grid")));
  saveAs = "completed";
});

test("a SQL analytics endpoint's rows can't be edited, and it says so", { skip }, async () => {
  await page().evaluate((wh) => openWarehouseQuery(wh), ENDPOINT);
  await page().waitForSelector(".warehouse-page .sql-edit .cm-editor");
  await runQuery();
  const b = editButton();
  assert.strictEqual(await b.getAttribute("aria-disabled"), "true");
  assert.strictEqual(await page().locator(`#${await b.getAttribute("aria-describedby")}`).textContent(), "A SQL analytics endpoint is read-only.");
  const run = await page().evaluate(() => sqlPage.tabs[sqlPage.active].exec.id);
  assert.ok(!app.calls.some((c) => c.method === "sql_grid_edit_check" && c.params.execution === run), "the engine isn't asked");
  assert.deepStrictEqual(app.errors, []);
});
