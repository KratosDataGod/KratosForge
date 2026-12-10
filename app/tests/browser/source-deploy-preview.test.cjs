// Source control > Deploy (Preview, PB-041, deploy-preview.js): the environments come from the repository's
// workspace links, Preview calls deploy_preview only (no Fabric write and no other engine call that changes
// anything), the items read as the mockup has them (the same items folded away, changes on request), and
// checks, parameters and dependencies sit beside them. With no link, the tab points to Fabric workspace.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SHOTS = process.env.SCREENSHOT_DIR;
const REPO = "C:/src/sales-analytics";
const BARE = "C:/src/unlinked";
const status = (root, name) => ({ commit: "4f1c2a9".padEnd(40, "0"), branch: "main", upstream: null, ahead: 0, behind: 0, root, name,
  staged: [], unstaged: [], untracked: [], conflicts: [], changed: 0, dirty: false, merging: false, stashes: 0, remotes: [],
  fetched_at: null, links: null, summary: "main, no uncommitted changes." });
const LINKS = { problem: "", envs: {
  test: { workspace_id: "11111111-1111-1111-1111-111111111111", workspace_name: "kf_tenant_test", folder: "workspace" },
  prod: { workspace_id: "22222222-2222-2222-2222-222222222222", workspace_name: "sales-prod", folder: "workspace" } } };
const PREVIEW = {
  workspace: { id: LINKS.envs.test.workspace_id, name: "kf_tenant_test" }, environment: "TEST", parameter_file: "parameter.yml",
  env: "test", folder: "workspace", commit: "4f1c2a9".padEnd(40, "0"), uncommitted: true, fingerprint: "f".repeat(64), ready: false, errors: 1,
  counts: { new: 1, changed: 1, same: 2, workspace_only: 1, unsupported: 1, not_compared: 0 },
  items: [
    { type: "Notebook", name: "nb_silver_orders", folder: "nb_silver_orders.Notebook", state: "changed", files: ["notebook-content.py"],
      diffs: { "notebook-content.py": ["--- workspace", "+++ source", "@@ -1 +1 @@", "-print('old')", "+print('new')"] }, reason: "", target_id: "n1" },
    { type: "Notebook", name: "nb_gold_customers", folder: "nb_gold_customers.Notebook", state: "new", files: ["notebook-content.py"], diffs: {}, reason: "", target_id: null },
    { type: "Lakehouse", name: "lh_silver", folder: "lh_silver.Lakehouse", state: "same", files: [], diffs: {}, reason: "", target_id: "l1" },
    { type: "DataPipeline", name: "pl_daily_load", folder: "pl_daily_load.DataPipeline", state: "same", files: [], diffs: {}, reason: "", target_id: "p1" },
    { type: "Dataflow", name: "ds_legacy", folder: "ds_legacy.Dataflow", state: "unsupported", files: [], diffs: {}, reason: "Fabric's definition API doesn't carry this type, so it isn't deployed.", target_id: null },
    { type: "Notebook", name: "nb_scratch_jen", folder: "", state: "workspace_only", files: [], diffs: {}, reason: "Stays as it is. Deploying won't remove it.", target_id: "n9" }],
  replacements: [
    { rule: "find_replace #1", source: "parameter.yml", kind: "find_replace", item: "nb_silver_orders.Notebook", file: "notebook-content.py", find: "dev-lh-id", replace: "test-lh-id", count: 2 },
    { rule: "find_replace #1", source: "parameter.yml", kind: "find_replace", item: "nb_gold_customers.Notebook", file: "notebook-content.py", find: "dev-lh-id", replace: "test-lh-id", count: 1 }],
  dependencies: [{ item: "nb_silver_orders.Notebook", needs: "lh_silver.Lakehouse", kind: "lakehouse", where: "in the workspace" }],
  order: ["nb_silver_orders.Notebook", "nb_gold_customers.Notebook"],
  findings: [
    { id: "dep.missing", level: "error", text: "nb_gold_customers needs a lakehouse (abc) that's neither in the source nor in kf_tenant_test.", fix: "Add it to the source, or set its id with a parameter.yml rule.", where: "nb_gold_customers.Notebook/notebook-content.py" },
    { id: "param.not-applied", level: "info", text: "KratosForge doesn't apply spark_pool from parameter.yml yet.", fix: "The pool stays as the source has it.", where: "parameter.yml" }],
};

let app;
const page = () => app.page;
const sent = (m) => app.calls.filter((c) => c.method === m).map((c) => c.params);
let current = REPO;

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 900 },
    engine: ["app_settings"],
    mocks: {
      readiness_check: () => [],
      git_info: () => ({ installed: true, version: "2.47.1", current,
        repos: [{ path: REPO, name: "sales-analytics", exists: true, kind: "notebooks", suggested: null },
          { path: BARE, name: "unlinked", exists: true, kind: "notebooks", suggested: null }],
        kinds: { notebooks: { label: "Notebooks", holds: "Notebooks.", for: "For one team." } }, notebooks_folder: "C:/nb", clone_folder: "C:/src" }),
      git_status: (p) => (p.repo === BARE ? status(BARE, "unlinked") : status(REPO, "sales-analytics")),
      fabric_git_links: (p) => (p.repo === BARE ? { problem: "", envs: {} } : LINKS),
      deploy_preview: () => PREVIEW,
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof gitDeployTab === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

test("the Deploy tab lists the linked environments and previews only when asked", { skip }, async () => {
  await page().evaluate(() => { gitPage.tab = "deploy"; go("source"); });
  const env = page().locator('.deploy-preview select[aria-label="To environment"]');
  await env.waitFor({ timeout: 10000 });
  assert.match(await page().locator('.subtabs [role="tab"][aria-selected="true"]').textContent(), /Deploy/);
  assert.deepStrictEqual(await env.locator("option").allTextContents(), ["Test · kf_tenant_test", "Prod · sales-prod"]);
  assert.strictEqual(await env.inputValue(), "test");
  assert.strictEqual(await page().locator('.deploy-preview input[aria-label="Folder in the repository"]').inputValue(), "workspace");
  assert.deepStrictEqual(sent("deploy_preview"), []);
  assert.strictEqual(await page().locator(".deploy-preview button", { hasText: /^Deploy/ }).count(), 0, "no Deploy button yet");
});

test("Preview sends the repository, environment and folder, and draws the result", { skip }, async () => {
  await page().locator(".deploy-preview button", { hasText: /^Preview$/ }).click();
  await page().locator(".deploy-items tbody tr").first().waitFor({ timeout: 10000 });
  assert.deepStrictEqual(sent("deploy_preview"), [{ repo: REPO, env: "test", folder: "workspace" }]);
  const chips = await page().locator(".deploy-summary .deploy-count").allTextContents();
  assert.deepStrictEqual(chips, ["1 error · fix before deploy", "1 new", "1 changed", "2 the same", "1 only in the workspace (kept)", "1 not supported"]);
  assert.match(await page().locator(".deploy-summary").textContent(), /commit 4f1c2a9.*Workspace kf_tenant_test \(1111.*uncommitted changes/);
  const rows = await page().locator(".deploy-items tbody tr").allTextContents();
  assert.strictEqual(rows.length, 5, "the 2 items that are the same fold into one row");
  assert.match(rows[0], /nb_silver_orders.*Notebook.*Changed.*1 file differs.*1 value set by parameter\.yml.*See changes/);
  assert.match(rows[3], /nb_scratch_jen.*Only in the workspace.*Deploying won't remove it/);
  assert.match(rows[4], /Show the 2 items that are the same/);
  assert.match(await page().locator(".deploy-findings").textContent(), /^Error · nb_gold_customers needs a lakehouse.*Info · KratosForge doesn't apply spark_pool/);
  assert.match(await page().locator(".deploy-rules").textContent(), /find_replace · dev-lh-id → test-lh-id · 2 files/);
  assert.match(await page().locator(".deploy-deps").textContent(), /nb_silver_orders → lakehouse lh_silver · in the workspace/);
  assert.ok(await page().locator(".deploy-preview button", { hasText: "Preview again" }).isVisible());
});

test("changes, the same items and every replacement open on request", { skip }, async () => {
  await page().locator(".deploy-items button", { hasText: "See changes" }).click();
  assert.match(await page().locator(".deploy-diff pre").textContent(), /-print\('old'\)\n\+print\('new'\)/);
  assert.strictEqual(await page().locator(".deploy-diff .add").count(), 1);
  await page().locator(".deploy-items button", { hasText: "Show the 2 items" }).click();
  assert.strictEqual(await page().locator(".deploy-items tbody tr").count(), 7);
  await page().locator(".deploy-preview button", { hasText: "Every replacement, file by file" }).click();
  assert.strictEqual(await page().locator(".deploy-swaps li").count(), 2);
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "source-deploy-preview.png"), fullPage: true });
});

test("the preview calls nothing that changes Fabric or the repository", { skip }, async () => {
  const methods = [...new Set(app.calls.map((c) => c.method))];
  for (const m of methods) assert.ok(!/(update|link|unlink|commit|push|write|create|delete|deploy)$/.test(m) || m === "deploy_preview", `${m} wasn't called`);
});

test("the Deploy tab has no serious axe findings", { skip: skip || (!axeSource && "axe-core is not installed") }, async () => {
  assert.deepStrictEqual(await axeFindings(page(), "#view .deploy-preview"), []);
});

test("with no workspace linked, the tab points to Fabric workspace", { skip }, async () => {
  current = BARE;
  await page().evaluate(async (bare) => { gitPage.repo = bare; gitPage.status = null; await gitLoadInfo(); gitPage.tab = "deploy"; go("source"); }, BARE);
  await page().locator(".deploy-preview .empty", { hasText: "No workspace linked yet" }).waitFor({ timeout: 10000 });
  await page().locator(".deploy-preview button", { hasText: "Go to Fabric workspace" }).click();
  await page().waitForFunction(() => gitPage.tab === "fabric");
});

test("no page errors", { skip }, () => assert.deepStrictEqual(app.errors, []));
