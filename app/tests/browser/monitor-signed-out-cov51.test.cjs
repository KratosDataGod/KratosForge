// Monitor > Runs signed out (WR-1194): the engine answers signed_out and opens no sign-in; the note offers
// Sign in. A sign-in that is declined leaves the note as it is; one that works draws Runs again with the
// Fabric runs. The engine calls are fakes here.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const WS = "11111111-2222-3333-4444-555555555555";
let signedIn = false;
let declines = true;
let app;
const page = () => app.page;
const count = (m) => app.calls.filter((c) => c.method === m).length;
const note = () => page().locator("#view .monitor-note");

before(async () => {
  if (skip) return;
  app = await openApp({
    mocks: {
      history: () => [], meta_runs_all: () => ({ runs: [] }), pc_schedule_runs: () => [], pipeline_runs: () => ({ runs: [] }), fabric_runs: () => [],
      list_workspaces: () => [{ id: WS, name: "Sales Dev" }],
      sign_in: () => {
        if (declines) throw new Error("The sign-in window was closed.");
        signedIn = true;
        return { user: "ana@contoso.example", tenant: "contoso", guest: false };
      },
      fabric_pipeline_runs: () => (signedIn
        ? { pending: false, missed: 0, scanned: new Date().toISOString(), runs: [{ where: "fabric", workspace_id: WS, workspace_name: "Sales Dev",
          item_id: "item-1", name: "pl_customer_load", job_id: "j-1", state: "succeeded", native_status: "Completed",
          started: "2026-10-24T06:00:00", ended: "2026-10-24T06:04:12", seconds: 252, invoke: "Scheduled", message: "" }] }
        : { pending: false, runs: [], scope: { all_workspaces: false, workspace_ids: [] }, signed_out: true }),
    },
  });
  app.errors.length = 0;
  await page().evaluate(() => { monitorPage.panel = "runs"; go("monitor"); });
});
after(async () => { if (app) await app.close(); });

test("signed out, Runs asks to sign in for Fabric's runs and offers one Sign in", { skip }, async () => {
  await note().getByText("Sign in to see pipeline, copy job and dataflow runs in Fabric.").waitFor();
  assert.strictEqual(await note().getByRole("button", { name: "Sign in" }).count(), 1);
  assert.strictEqual(count("sign_in"), 0, "nothing signs in until the person asks");
  assert.strictEqual(await page().locator("tr.pl-run").count(), 0);
});

test("a declined sign-in keeps the note and doesn't draw Runs again", { skip }, async () => {
  const draws = count("fabric_pipeline_runs");
  await note().getByRole("button", { name: "Sign in" }).click();
  await page().waitForFunction(() => /Sign-in failed/.test(document.body.textContent));
  assert.strictEqual(count("sign_in"), 1);
  assert.strictEqual(count("fabric_pipeline_runs"), draws, "no redraw after a declined sign-in");
  assert.strictEqual(await page().evaluate(() => state.user || null), null);
  assert.strictEqual(await note().getByRole("button", { name: "Sign in" }).count(), 1);
});

test("a sign-in that works draws Runs again with the Fabric runs and no Sign in", { skip }, async () => {
  declines = false;
  await note().getByRole("button", { name: "Sign in" }).click();
  await page().locator("tr.pl-run", { hasText: "pl_customer_load" }).waitFor({ timeout: 10000 });
  assert.strictEqual(await page().evaluate(() => state.user), "ana@contoso.example");
  assert.strictEqual(await page().locator("#view .monitor-note").getByRole("button", { name: "Sign in" }).count(), 0);
  assert.doesNotMatch(await page().locator("#view").textContent(), /Sign in to see pipeline/);
});

test("no page errors", { skip }, async () => {
  assert.deepStrictEqual(app.errors, []);
});
