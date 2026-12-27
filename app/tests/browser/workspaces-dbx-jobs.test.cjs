// Workspaces > Databricks > Jobs (Preview, dbx-jobs.js, DBX-003; mockup ux/dbx-compute-jobs, screens 2a to 2i):
// paste a Jobs API 2.2 spec, validate it on this PC (problems named, nothing sent), see what Create sends,
// then Create (paused) and Run now, each behind its own confirm and sent once. After a lost reply it says
// to check first and offers the check. The engine calls are fakes: nothing reaches a workspace.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings, animationsDone } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const PAUSED = "The job is created paused, so nothing runs on its own. Unpause it in Databricks when it's ready, and each run then bills DBUs.";
const SPEC = JSON.stringify({ name: "orders_daily",
  tasks: [{ task_key: "load", notebook_task: { notebook_path: "/Workspace/Users/dev@contoso.com/orders_load" }, existing_cluster_id: "1203-084512-abc123" },
    { task_key: "publish", depends_on: [{ task_key: "load" }], sql_task: { warehouse_id: "a1b2c3d4e5f60718", file: { path: "/Workspace/sql/publish.sql" } } }],  // pragma: allowlist secret
  schedule: { quartz_cron_expression: "0 0 6 * * ?", timezone_id: "America/Chicago" } }, null, 2);
const PROBLEMS = ["Task load has the field 'cluster_spec', which this version doesn't send. Remove it, or create this job in Databricks.",
  "Task publish depends on a task that isn't another task of this job. Name an existing task_key.",
  "schedule pause_status is UNPAUSED, which would start runs on their own. KratosForge creates every job paused, so set it to PAUSED or leave it out, and unpause the job in Databricks when it's ready."];
const UNSURE = "adb-1234567890123456.7.azuredatabricks.net didn't answer (ReadTimeout). The job may have been created, so it wasn't sent again. Check the Jobs list for 'orders_daily' before you try again.";

const plan = (spec) => { const b = JSON.parse(spec); b.schedule.pause_status = "PAUSED"; return b; };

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
      engine_connections: () => (world.noConns ? { connections: [] } : { connections: [{ key: "cli:dev", label: "dev (Databricks CLI)", source: "cli", host: HOST,
        warehouse_id: "", cluster_id: "", catalog: "", schema: "", remote_compute: "ask" }] }),
      databricks_sync_pairs: () => ({ pairs: [] }),
      databricks_job_validate: (p) => (/cluster_spec/.test(p.spec) ? { ok: false, sent: false, problems: PROBLEMS, error: "x" }
        : { ok: true, sent: false, method: "POST", path: "/api/2.2/jobs/create", body: plan(p.spec), note: PAUSED, tasks: 2, scheduled: true, name: "orders_daily" }),
      databricks_job_create: (p) => {
        if (!p.confirmed) throw new Error("not confirmed");
        if (world.createLost) return { ok: false, maybe_done: true, status: null, error: UNSURE };
        if (world.create403) return { ok: false, maybe_done: false, status: 403, error: "Databricks refused the request (HTTP 403). Ask a workspace admin to let you create jobs, and for access to the compute and notebooks it uses. Nothing was created or started." };
        return { ok: true, host: HOST, job_id: "912345678012345", name: "orders_daily", paused: true, note: PAUSED };
      },
      databricks_job_run: (p) => {
        if (!p.confirmed) throw new Error("not confirmed");
        if (world.runLost) return { ok: false, maybe_done: true, status: null, idempotency_token: p.idempotency_token || "tok-1",
          error: "adb-1234567890123456.7.azuredatabricks.net didn't answer (ReadTimeout). The run may have started, so it wasn't sent again. Check the job's runs in Monitor, or start it again with the same idempotency token, which can't start a second run." };
        return { ok: true, host: HOST, job_id: p.job_id, run_id: "4455667788", idempotency_token: p.idempotency_token || "tok-1" };
      },
      databricks_jobs_named: () => ({ ok: true, jobs: world.none ? [] : [{ job_id: "912345678012345", name: "orders_daily", created: String(new Date().setHours(23, 41, 0, 0)) }] }),
      databricks_runs: () => ({ runs: [], updates: [] }),
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderDatabricksJobs === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

async function shot(name) {
  if (!SHOTS) return;
  await animationsDone(page());
  const extra = await page().evaluate(() => Math.max(0, ...[...document.querySelectorAll("*")]
    .filter((el) => /auto|scroll/.test(getComputedStyle(el).overflowY)).map((el) => el.scrollHeight - el.clientHeight)));
  await page().setViewportSize({ width: 1280, height: Math.ceil(1000 + extra + 8) });
  await page().screenshot({ path: path.join(SHOTS, name) });
  await page().setViewportSize({ width: 1280, height: 1000 });
}

async function openJobs(w = {}, spec = SPEC) {
  world = w;
  await page().evaluate((s) => { dbxLastView = "databricks_jobs"; jobReset({ spec: s, who: "" }); ucState.conns = null; go("workspaces"); }, spec);
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().locator(w.noConns ? ".jobs .uc-status" : ".jobs section").first().waitFor({ timeout: 10000 });
}
const card = () => page().locator(".jobs section").first();
const status = () => card().locator(".uc-status").first();
const click = (label) => card().locator("button", { hasText: label }).first().click();
const dialog = () => page().locator(".dialog");
const posts = (method, from) => app.calls.slice(from).filter((c) => c.method === method);

test("2a: Jobs sits after Compute and starts with the spec, Create waiting for Validate", { skip }, async () => {
  await openJobs();
  assert.deepStrictEqual(await page().locator('.dbx-views [role="tab"]').allTextContents(),
    ["CatalogPreview", "ComputePreview", "JobsPreview", "Synced folders", "Volumes on this PCPreview"]);
  assert.strictEqual(await page().locator(".jobs .uc-banner").textContent(),
    "WorkspaceJobs are made in the Databricks workspace, not on this PC. Every job is created paused, and each write asks you first.");
  assert.strictEqual(await card().locator("h2").textContent(), "New job from a spec");
  assert.strictEqual(await card().locator(".job-steps").textContent(), "Step 1 of 3: 1. Validate on this PC›2. Create, paused›3. Run now");
  assert.strictEqual(await card().locator("textarea").inputValue(), SPEC);
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["Validate", "Create job…"]);
  assert.ok(await card().locator(".uc-btns button", { hasText: "Create job…" }).isDisabled());
  await shot("2a-jobs-spec.png");
});

// Accessibility B: what each call answered is said to screen readers (motion.js announce writes #announce).
async function said(text) {
  await page().waitForFunction((t) => document.getElementById("announce")?.textContent === t, text, { timeout: 5000 })
    .catch(async () => assert.fail(`announced ${JSON.stringify(await page().evaluate(() => document.getElementById("announce")?.textContent))}, not ${JSON.stringify(text)}`));
}

test("2b: problems are listed by name and nothing is sent", { skip }, async () => {
  const bad = SPEC.replace('"existing_cluster_id"', '"cluster_spec": {}, "existing_cluster_id"');
  const from = app.calls.length;
  await openJobs({}, bad);
  await click("Validate");
  await status().waitFor();
  assert.strictEqual(await status().textContent(), "3 problemsFix the spec and validate it again. Nothing was sent.");
  await said("3 problems. Fix the spec and validate it again. Nothing was sent.");
  assert.deepStrictEqual(await card().locator(".job-probs li").allTextContents(), PROBLEMS);
  assert.ok(await card().locator(".uc-btns button", { hasText: "Create job…" }).isDisabled());
  assert.strictEqual(posts("databricks_job_create", from).length, 0);
  await shot("2b-jobs-problems.png");
});

test("2c: a valid spec shows exactly what Create sends, paused", { skip }, async () => {
  await openJobs();
  await click("Validate");
  await status().waitFor();
  assert.strictEqual(await status().textContent(), `Valid2 tasks, with a schedule. ${PAUSED}`);
  await said(`Valid. 2 tasks, with a schedule. ${PAUSED}`);
  assert.strictEqual(await page().evaluate(() => document.activeElement?.textContent), "Validate again", "focus stays on Validate");
  assert.strictEqual(await card().locator(".job-steps").textContent(), "Step 2 of 3: ✓ Validate on this PC›2. Create, paused›3. Run now");
  assert.strictEqual(await card().locator(".job-ev .small").textContent(), "POST /api/2.2/jobs/create on adb-1234567890123456.7 · schedule set to PAUSED");
  assert.match(await card().locator(".job-ev pre").textContent(), /"pause_status": "PAUSED"/);
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["Validate again", "Create job…"]);
  await shot("2c-jobs-valid-with-plan.png");
});

test("editing the spec after Validate asks for Validate again", { skip }, async () => {
  await openJobs();
  await click("Validate");
  await status().waitFor();
  await card().locator("textarea").press("End");
  await card().locator("textarea").type(" ");
  assert.strictEqual(await card().locator(".uc-status").count(), 0);
  assert.ok(await card().locator(".uc-btns button", { hasText: "Create job…" }).isDisabled());
});

test("2d to 2g: Create asks first, makes the job paused, and Run now asks again and starts one run", { skip }, async () => {
  await openJobs();
  await click("Validate");
  await status().waitFor();
  const from = app.calls.length;
  await click("Create job…");
  await dialog().waitFor();
  assert.strictEqual(await dialog().getAttribute("aria-label"), "Create orders_daily, paused?");
  assert.match(await dialog().textContent(), /KratosForge will create orders_daily in the workspace adb-1234567890123456\.7, paused\. Creating it doesn't run it and bills nothing\./);
  assert.match(await dialog().textContent(), /This confirm is good for one create in the next 2 minutes\./);
  await shot("2d-jobs-create-confirm.png");
  await dialog().locator("button", { hasText: "Cancel" }).click();
  assert.strictEqual(posts("databricks_job_create", from).length, 0, "Cancel sends nothing");
  await click("Create job…");
  await dialog().locator("button", { hasText: "Create job" }).click();
  await page().locator('.jobs section[aria-label="Job orders_daily"]').waitFor();
  assert.deepStrictEqual(posts("databricks_job_create", from).map((c) => c.params.confirmed), [true]);
  assert.strictEqual(await card().locator(".row").first().textContent(), "orders_dailyPausedCopy job IDOpen in Databricks");
  assert.deepStrictEqual(await card().locator("dl dt, dl dd").allTextContents(), ["Job ID", "912345678012345", "Workspace", "adb-1234567890123456.7",
    "Schedule", "0 0 6 * * ? (America/Chicago), paused"]);
  assert.strictEqual(await status().textContent(), `Created${PAUSED}`);
  await said(`Created. ${PAUSED}`);
  assert.strictEqual(await page().evaluate(() => document.activeElement?.tagName + ":" + document.activeElement?.textContent), "H2:orders_daily",
    "the Create button is gone, so focus goes to the new card's heading");
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["New job", "Run now…"]);
  await shot("2e-jobs-created.png");
  await click("Run now…");
  await dialog().waitFor();
  assert.strictEqual(await dialog().getAttribute("aria-label"), "Start a run of orders_daily now?");
  assert.match(await dialog().textContent(), /KratosForge will start one run of orders_daily in the workspace adb-1234567890123456\.7 now\. It runs on the compute the job names and bills DBUs while it runs\./);
  await shot("2f-jobs-run-confirm.png");
  await dialog().locator("button", { hasText: "Start run" }).click();
  await status().filter({ hasText: "Run started" }).waitFor();
  assert.strictEqual(await status().textContent(), "Run startedRun 4455667788 started. Follow it in Monitor > Databricks.");
  await said("Run started. Run 4455667788 started. Follow it in Monitor > Databricks.");
  assert.strictEqual(await page().evaluate(() => document.activeElement?.tagName), "H2");
  assert.strictEqual(await card().locator(".job-steps").textContent(), "Step 3 of 3: ✓ Validate on this PC›✓ Create, paused›✓ Run now");
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["Open in Monitor", "New job"]);
  const runs = posts("databricks_job_run", from);
  assert.deepStrictEqual(runs.map((c) => [c.params.job_id, c.params.confirmed, c.params.idempotency_token]), [["912345678012345", true, ""]]);
  await shot("2g-jobs-run-started.png");
  await click("Open in Monitor");
  await page().waitForFunction(() => state.view === "monitor" && monitorPage.panel === "databricks");
});

test("2h and 2i: a create with no answer says check first, and the check finds the job", { skip }, async () => {
  await openJobs({ createLost: true });
  await click("Validate");
  await status().waitFor();
  const from = app.calls.length;
  await click("Create job…");
  await dialog().locator("button", { hasText: "Create job" }).click();
  await status().filter({ hasText: "Check first" }).waitFor();
  assert.strictEqual(await status().textContent(), `Check first${UNSURE}`);
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["Check for orders_daily", "Open Jobs in Databricks"]);
  assert.strictEqual(posts("databricks_job_create", from).length, 1, "never sent again");
  await shot("2h-jobs-no-answer-check-first.png");
  await click("Check for orders_daily");
  await status().filter({ hasText: "Found" }).waitFor();
  assert.match(await status().textContent(), /^FoundThe workspace has 1 job called orders_daily, created at (0?23:41|11:41 PM)\. It's most likely the one you just created, so don't create it again\.$/);
  assert.match((await card().locator("tbody tr").allTextContents())[0], /^912345678012345orders_dailyToday (0?23:41|11:41 PM)Use this job$/);
  await shot("2i-jobs-check-found-it.png");
  await click("Use this job");
  await page().locator('.jobs section[aria-label="Job orders_daily"]').waitFor();
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["New job", "Run now…"]);
  world = {};
});

test("a check that finds nothing says it wasn't created and goes back to the spec", { skip }, async () => {
  await openJobs({ createLost: true, none: true });
  await click("Validate");
  await status().waitFor();
  await click("Create job…");
  await dialog().locator("button", { hasText: "Create job" }).click();
  await click("Check for orders_daily");
  await status().filter({ hasText: "Not found" }).waitFor();
  assert.strictEqual(await status().textContent(), "Not foundThe workspace has no job called orders_daily, so it wasn't created. You can create it again.");
  await click("Back to the spec");
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["Validate again", "Create job…"]);
  world = {};
});

test("a refused create says why in Databricks' words and the spec stays", { skip }, async () => {
  await openJobs({ create403: true });
  await click("Validate");
  await status().waitFor();
  await click("Create job…");
  await dialog().locator("button", { hasText: "Create job" }).click();
  await status().filter({ hasText: "No access" }).waitFor();
  assert.match(await status().textContent(), /^No accessDatabricks refused the request \(HTTP 403\)\. Ask a workspace admin/);
  assert.strictEqual(await card().locator("textarea").inputValue(), SPEC);
  world = {};
});

test("a run with no answer keeps its token, and starting again sends the same one after a new confirm", { skip }, async () => {
  await openJobs({ runLost: true });
  await click("Validate");
  await status().waitFor();
  await click("Create job…");
  await dialog().locator("button", { hasText: "Create job" }).click();
  await page().locator('.jobs section[aria-label="Job orders_daily"]').waitFor();
  const from = app.calls.length;
  await click("Run now…");
  await dialog().locator("button", { hasText: "Start run" }).click();
  await status().filter({ hasText: "Check first" }).waitFor();
  assert.deepStrictEqual(await card().locator(".uc-btns button").allTextContents(), ["Open in Monitor", "New job", "Start again with the same token…"]);
  world = {};
  await click("Start again with the same token…");
  assert.match(await dialog().textContent(), /same run token as before/);
  await dialog().locator("button", { hasText: "Start run" }).click();
  await status().filter({ hasText: "Run started" }).waitFor();
  assert.deepStrictEqual(posts("databricks_job_run", from).map((c) => c.params.idempotency_token), ["", "tok-1"]);
});

test("Not set up: with no Databricks connection, it says where to add one", { skip }, async () => {
  await openJobs({ noConns: true });
  assert.strictEqual(await page().locator(".jobs .uc-status").textContent(),
    "Not set upThere's no Databricks workspace connection on this PC yet. Add one in Settings > Connections.");
  world = {};
});

test("an empty spec asks for one before anything is checked", { skip }, async () => {
  const from = app.calls.length;
  await openJobs({}, "");
  await click("Validate");
  assert.strictEqual(await status().textContent(), "Not sentPaste a job spec first, or open a .json file.");
  assert.strictEqual(posts("databricks_job_validate", from).length, 0);
});

test("Open a .json file puts the file's text in the spec", { skip }, async () => {
  await openJobs({}, "");
  await card().locator('input[type="file"]').setInputFiles({ name: "job.json", mimeType: "application/json", buffer: Buffer.from(SPEC) });
  await page().waitForFunction((s) => document.querySelector(".jobs textarea")?.value === s, SPEC);
});

test("by keyboard: Validate keeps the focus on its button as the card redraws", { skip }, async () => {
  await openJobs();
  await card().locator("button", { hasText: "Validate" }).focus();
  await page().keyboard.press("Enter");
  await status().waitFor();
  assert.strictEqual(await page().evaluate(() => document.activeElement?.dataset.fkey || ""), "validate");
});

test("the Jobs view has no serious axe findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  await openJobs();
  assert.deepStrictEqual(await axeFindings(page(), "#view .jobs"), []);
  await click("Validate");
  await status().waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#view .jobs"), []);
});

for (const [name, size] of [["960 px", { width: 960, height: 800 }], ["200%", { width: 720, height: 470 }]]) {
  test(`at ${name}, the switcher, spec, plan and buttons fit the window`, { skip }, async () => {
    await page().setViewportSize(size);
    try {
      await openJobs();
      await click("Validate");
      await status().waitFor();
      const m = await page().evaluate(() => {
        const view = document.querySelector("#view").getBoundingClientRect();
        const fits = (sel) => [...document.querySelectorAll(sel)].every((el) => { const r = el.getBoundingClientRect(); return r.left >= view.left - 1 && r.right <= view.right + 1; });
        return { doc: document.documentElement.scrollWidth - window.innerWidth, views: fits(".dbx-views [role=tab]"), card: fits(".jobs section"),
          spec: fits(".jobs textarea"), plan: fits(".job-ev"), btns: fits(".jobs section button") };
      });
      assert.deepStrictEqual(m, { doc: 0, views: true, card: true, spec: true, plan: true, btns: true });
    } finally {
      await page().setViewportSize({ width: 1280, height: 1000 });
    }
  });
}

test("every write was confirmed: no create or run was ever sent without confirmed", { skip }, () => {
  const writes = app.calls.filter((c) => c.method === "databricks_job_create" || c.method === "databricks_job_run");
  assert.ok(writes.length >= 4);
  assert.ok(writes.every((c) => c.params.confirmed === true));
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
