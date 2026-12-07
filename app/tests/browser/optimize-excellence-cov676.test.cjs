// Optimize > Assessment > Excellence (optimize-excellence.js), the paths the other Excellence tests leave
// out: the Preview switch off, a capped rating and a Critical Risk flag with and without its finding, an
// overall status the app has no word for, a provisional rating with no label, a severity and a dimension
// the app has no name for, a next action whose finding is gone, the scope bar's demonstration buttons,
// and moving between Excellence and Gaps with the tabs. excellence_assess is mocked.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;

const dim = (status, score, coverage, extra = {}) => ({ status, score, assured: score === null ? null : score - 10, coverage, weight: 10,
  rating: status === "rated" ? { label: "Good" } : null, ...extra });
const outcome = (control_id, dimension, outcome_, text, extra = {}) => ({ control_id, dimension, outcome: outcome_, severity: "medium",
  subject: { name: "Sales" }, text, evidence_ids: [], ...extra });

// A scorecard for workspace Sales: rated overall, nothing failed, two dimensions that couldn't be checked.
function result(overrides = {}) {
  return {
    fixture: false, assessed_at: "2026-11-19T09:30:00Z", policy_version: "2026.11",
    profile: { id: "baseline", title: "Baseline", version: "1.2" }, rule_versions: { "ARC-001": "1", "SEC-002": "1", "GOV-001": "1", "SUS-001": "1" },
    scores: {
      overall: { status: "rated", score: 81.4, assured: 70.2, coverage: 74, rating: { label: "Good" } },
      confidence: "medium", critical_risk: false,
      counts: { pass: 1, fail: 0, not_applicable: 0, not_evaluated: 2, errors: 1 },
      dimensions: {
        architecture: dim("rated", 81.4, 100),
        security: dim("not_evaluated", null, 0),
        governance: dim("rated", 0, 0),
        sustainability: dim("not_evaluated", null, 0, { label: "Sustainability" }),
      },
    },
    findings: [], next_actions: [], evidence: [],
    outcomes: [
      outcome("ARC-001", "architecture", "pass", "Bronze, silver and gold are separate lakehouses.", { evidence_ids: ["ev-gone"] }),
      outcome("SEC-002", "security", "not_evaluated", "The role assignments couldn't be read.", { needs: "workspace.roles, an admin's consent" }),
      outcome("SUS-001", "sustainability", "error", "The check stopped.", { subject: { id: "ws-1" } }),
    ],
    reads: [{ read: "role assignments", ok: false, problem: "" }, { read: "workspace settings", ok: true }],
    item_coverage: [{ item: { name: "nb_load", item_type: "Notebook" }, state: "unsupported", reason: "Its definition is encrypted." },
      { item: { name: "pl_main", item_type: "DataPipeline" }, state: "inspected" }],
    ...overrides,
  };
}

let answer;
before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    optimize_status: () => ({ allowed: true, active: null, connections: [], default_name: "FabricDesktop_Central" }),
    list_workspaces: () => [{ id: "w1", displayName: "Sales" }, { id: "w2", displayName: "Ops" }],
    excellence_assess: () => answer(),
  } });
  await page().waitForFunction(() => typeof optimizeExcellenceTabs === "function");
});
after(async () => { await app?.close(); });

// Each test starts on an empty Excellence view with Sales picked and 90 days of run history.
beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    state.user = "chris@contoso.com"; state.workspaces = null;
    state.settings = { ...(state.settings || {}), show_preview: { value: true } };
    Object.assign(optimizeExcellence, { view: "excellence", workspaceId: "w1", days: 90, result: null, running: false, error: "" });
    optimizePage.tab = "assessment"; go("home"); go("optimize");
  });
  await page().locator(".exc-empty").waitFor();
  await page().getByLabel("Workspace", { exact: true }).locator("option", { hasText: "Ops" }).waitFor({ state: "attached" });
});
const assess = async (label = "Assess") => {
  await page().locator(".exc-scope").getByRole("button", { name: label, exact: true }).click();
  await page().waitForFunction(() => !optimizeExcellence.running && (optimizeExcellence.result || optimizeExcellence.error));
};

const assessCalls = () => app.calls.filter((c) => c.method === "excellence_assess").map((c) => c.params);
const view = () => page().locator(".exc-view");
const sheet = () => page().locator("#dialog-root .dialog");
const closeSheet = async () => {
  await page().locator("#dialog-root .dialog-actions").getByRole("button", { name: "Close" }).click();
  await sheet().waitFor({ state: "detached" });
};

test("with preview features off, the assessment says how to turn it on", { skip }, async () => {
  const text = await page().evaluate(() => {
    const keep = state.settings.show_preview;
    state.settings.show_preview = { value: false };
    try {
      const body = h("div");
      optimizeExcellenceTabs(body);
      return [body.innerText || body.textContent, body.querySelectorAll(".exc-views").length];
    } finally { state.settings.show_preview = keep; }
  });
  assert.deepStrictEqual(text, ["The assessment is a Preview feature. Turn on preview features in Settings to use it.", 0]);
  assert.deepStrictEqual(app.errors, []);
});

test("a capped rating says so; Critical Risk opens its finding, or says a control failed when the finding is gone", { skip }, async () => {
  const finding = { id: "f1", severity: "critical", advisory: false, dimension: "security", title: "Tenant admins in the workspace",
    discovered: "Two tenant admins are workspace Admins", effort: "low", risk: "low", confidence_label: "Verified configuration",
    resource: { id: "ws-1" }, requirement_label: "Least privilege", why: "Admins can do anything.", solution: "Remove them.",
    steps: [], validation: "List the roles again.", rollback: "Add them back.", evidence_ids: [], references: [], rule: "SEC-001 v1" };
  answer = () => result({
    scores: { ...result().scores, critical_risk: true,
      overall: { status: "rated", score: 90, assured: 80, coverage: 95, rating: { label: "Exemplary", capped: "critical_risk" } } },
    findings: [finding],
  });
  await assess();
  const rating = page().locator(".exc-hero .exc-rating").first();
  assert.strictEqual(await rating.innerText(), "Exemplary (capped)");
  assert.strictEqual(await rating.getAttribute("title"), "Capped below Exemplary because a critical control failed");
  const crit = view().locator(".exc-crit");
  assert.match(await crit.innerText(), /A critical control failed: Two tenant admins are workspace Admins This flag stands/);
  await crit.getByRole("button", { name: "Open the finding" }).click();
  await sheet().getByText("Remove them.").waitFor();
  // Its resource has no name, so its id is shown.
  await sheet().getByText("ws-1 · Least privilege").waitFor();
  await closeSheet();

  answer = () => result({ scores: { ...result().scores, critical_risk: true }, findings: [] });
  await assess("Assess again");
  assert.match(await view().locator(".exc-crit").innerText(), /A critical control failed\. This flag stands/);
  assert.strictEqual(await view().locator(".exc-crit button").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("statuses, severities and dimensions the app has no word for show as sent", { skip }, async () => {
  answer = () => {
    const r = result();
    r.scores.overall = { status: "under_review", score: 50, assured: 40, coverage: 60, rating: null };
    r.scores.confidence = "unknown";
    r.findings = [{ id: "f9", severity: "urgent", dimension: "quantum", discovered: "Something new was found", title: "New thing" }];
    r.next_actions = [
      { finding_id: "f9", severity: "urgent", title: "New thing", solution: "Look at it.", effort: "low" },
      { finding_id: "gone", severity: "high", title: "A finding no longer listed", solution: "", effort: "medium" },
    ];
    return r;
  };
  await assess();
  const hero = page().locator(".exc-hero .exc-stat");
  assert.strictEqual(await hero.first().locator(".exc-rating").innerText(), "Not rated");
  assert.strictEqual(await hero.nth(3).locator(".exc-v-s").innerText(), "under_review");
  assert.match(await hero.nth(3).locator(".exc-h").innerText(), /^\. It needs most of the checked weight/);
  const acts = view().locator(".exc-act");
  assert.strictEqual(await acts.count(), 2);
  assert.strictEqual(await acts.first().locator(".exc-sev").innerText(), "urgent");
  assert.match(await acts.first().locator(".exc-w").innerText(), /^quantum · Look at it\. Effort: low\.$/);
  // An action whose finding is gone shows its own title and has nothing to open.
  assert.strictEqual(await acts.nth(1).locator(".exc-t").innerText(), "A finding no longer listed");
  assert.match(await acts.nth(1).locator(".exc-w").innerText(), /^ ?Effort: medium\.$/);
  assert.strictEqual(await acts.nth(1).getByRole("button").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("a provisional rating with no label still reads Provisional; its link and the tabs move between Excellence and Gaps", { skip }, async () => {
  await page().locator(".exc-views").getByRole("tab", { name: "Gaps" }).click();
  await page().getByText("Gaps lists what an assessment couldn't check. Assess a workspace first.").waitFor();
  await page().locator(".exc-inner").getByRole("button", { name: "Go to Excellence" }).click();
  await page().locator(".exc-empty").waitFor();
  assert.strictEqual(await page().locator(".exc-views [aria-selected=true]").innerText(), "Excellence");

  answer = () => { const r = result(); r.scores.overall = { status: "provisional", score: 70, assured: 50, coverage: 55, rating: null }; return r; };
  await assess();
  const chip = page().locator(".exc-hero .exc-rating.prov");
  assert.strictEqual(await chip.innerText(), "Provisional");
  assert.strictEqual(await chip.getAttribute("title"), "");
  await view().locator(".exc-info").getByRole("button", { name: "See what wasn't" }).click();
  await page().locator(".exc-inner h4", { hasText: "Reads that failed" }).waitFor();
  assert.strictEqual(await page().locator(".exc-views [aria-selected=true]").innerText(), "Gaps");
  await page().locator(".exc-views").getByRole("tab", { name: "Excellence" }).click();
  await page().locator(".exc-hero").waitFor();
  assert.deepStrictEqual(app.errors, []);
});

test("the scope bar's Try the demonstration fixture runs it, and Leave the demonstration goes back", { skip }, async () => {
  answer = () => result({ fixture: true, fixture_note: "" });
  await page().locator(".exc-scope").getByRole("button", { name: "Try the demonstration fixture" }).click();
  await page().waitForFunction(() => !optimizeExcellence.running && optimizeExcellence.result);
  assert.deepStrictEqual(assessCalls().at(-1), { demo: true });
  assert.strictEqual(await page().locator(".assess-fixture").innerText(), "DEMONSTRATION FIXTURE.");
  // A demonstration has no "Last assessed" and its Assess button stays Assess.
  assert.doesNotMatch(await page().locator(".exc-scope").innerText(), /Last assessed/);
  await page().locator(".exc-scope").getByRole("button", { name: "Assess", exact: true }).waitFor();
  await page().locator(".exc-scope").getByRole("button", { name: "Leave the demonstration" }).click();
  await page().locator(".exc-empty").waitFor();
  assert.strictEqual(await page().evaluate(() => optimizeExcellence.result), null);
  assert.deepStrictEqual(app.errors, []);
});
