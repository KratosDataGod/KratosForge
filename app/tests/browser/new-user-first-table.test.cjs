// WR-1181: a new user's first notebook can't write a table until a lakehouse is attached. The cell's
// error says so and offers Add data items, and Getting started puts picking a lakehouse first until
// one has been opened (see harness.cjs for how to run it).
const { test } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;

const QUICKSTART = 'spark.createDataFrame([(1, "hello")], ["id", "msg"]).write.mode("overwrite").saveAsTable("dbo.hello_kratosforge")';

test("a cell with no lakehouse attached says why and offers Add data items, which asks to sign in first", { skip }, async () => {
  const app = await openApp({ engine: ["start_cell", "poll_cell", "kernel_variables", "kernel_complete", "interrupt_cell"],
    mocks: { save_notebook: () => ({ saved: true }) } });
  try {
    const { page } = app;
    await page.evaluate((src) => {
      loadIntoState({ name: "First", cells: [{ type: "code", cell_id: "c1", source: src, meta: {} },
        { type: "code", cell_id: "c2", source: "1 / 0", meta: {} }] });
      go("notebook");
    }, QUICKSTART);
    await page.evaluate(() => runCell(state.notebook.cells[0]));
    const out = page.locator(".output.no-lakehouse");
    await out.waitFor({ timeout: 60000 });
    assert.strictEqual(await out.locator("b").textContent(), "This cell reads or writes a table, and no lakehouse is attached.");
    assert.match(await out.textContent(), /Code that doesn't read or write tables runs without one\./);
    assert.match(await out.textContent(), /Signed out\? It asks you to sign in first\./);
    assert.strictEqual(await out.locator("details summary").textContent(), "Traceback");
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "no-lakehouse-error.png") });
    // The output keeps the engine's error, for find and export.
    const kept = await page.evaluate(() => state.notebook.cells[0].outputs.find((o) => o.type === "error"));
    assert.match(kept.evalue, /^No lakehouse is attached/);
    // The cell's own code failing still shows the plain error, with no button.
    await page.evaluate(() => runCell(state.notebook.cells[1]));
    await page.locator(".output.error .ename").filter({ hasText: "ZeroDivisionError" }).waitFor({ timeout: 60000 });
    assert.strictEqual(await page.locator(".output.no-lakehouse").count(), 1);
    // Signed out, Add data items goes to sign-in first (the harness has no sign-in, so it fails there).
    await out.getByRole("button", { name: "Add data items" }).click();
    await page.waitForFunction(() => window.__fdShellCalls.length >= 0);
    await page.locator(".toast").filter({ hasText: "Sign-in failed" }).waitFor();
    assert.deepStrictEqual(app.errors, []);
  } finally { await app.close(); }
});

test("signed in, the no-lakehouse error doesn't mention signing in", { skip }, async () => {
  const app = await openApp();
  try {
    const { page } = app;
    const text = await page.evaluate(() => {
      state.user = "test@example.com";
      return renderOutput({ type: "error", ename: "RuntimeError", evalue: "No lakehouse is attached. Use Add data items to attach one." }).textContent;
    });
    assert.match(text, /^This cell reads or writes a table, and no lakehouse is attached\./);
    assert.doesNotMatch(text, /sign in/i);
  } finally { await app.close(); }
});

test("Getting started puts picking a lakehouse first until one is opened, without a second Sign in", { skip }, async () => {
  const app = await openApp({ mocks: { list_notebooks: () => [] } });
  try {
    const { page } = app;
    await page.waitForFunction(() => state.view === "home" && !!document.querySelector(".get-started .gs-connect"), null, { timeout: 20000 });
    const row = page.locator(".get-started .gs-connect");
    assert.match(await row.textContent(), /^Connect to Fabric to write tables/);
    assert.strictEqual(await page.locator(".get-started .gs-connect + .gs-grid").count(), 1, "above the tiles");
    assert.doesNotMatch(await page.textContent(".get-started"), /Sign in/);
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "getting-started-connect.png") });
    // Signed out, the button signs in first (the harness has none), and doesn't leave Home.
    await row.getByRole("button", { name: "Pick a lakehouse" }).click();
    await page.locator(".toast").filter({ hasText: "Sign-in failed" }).waitFor();
    assert.strictEqual(await page.evaluate(() => state.view), "home");
    // Signed in, it opens the OneLake catalog.
    await page.evaluate(() => { state.user = "test@example.com"; });
    await row.getByRole("button", { name: "Pick a lakehouse" }).click();
    await page.waitForFunction(() => state.view === "onelake");
    // Once a lakehouse has been opened, the row is gone.
    await page.evaluate(() => { markDone("lakehouse"); go("home"); });
    await page.waitForFunction(() => state.view === "home" && !!document.querySelector(".get-started .gs-grid"));
    assert.strictEqual(await page.locator(".get-started .gs-connect").count(), 0);
    assert.deepStrictEqual(app.errors, []);
  } finally { await app.close(); }
});
