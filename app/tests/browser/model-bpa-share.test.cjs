// Share with your team on the Best practices card (meta.js bpaShare), from the UX mockup approved
// 2026-11-29: the dialog shows the engine's own words and sends back its confirm; shared, waiting and
// refused each say what happened; no central lakehouse, read-only access and a check with Info findings
// only leave the button off with a reason. Fabric, the engine and the central lakehouse are mocked.
// axe covers dialogs: meta.js:bpaShare
const { test, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");  // the cases that run axe
const LH = "LH_Optimize";
const TEXT = `Adds 2 findings and 2 recommendations from this model's best practices check to ${LH}, about 1 item in 1 workspace: `
  + "their names and ids, what was found and why, and the evidence and impact figures, with anything that looks like a secret removed. "
  + "No code or data, and everyone who can read the lakehouse sees them, whatever they can open in Fabric.";
const WOULD = { findings: 2, recommendations: 2, items: 1, workspaces: 1, shared: 0, confirm: "c0ffee", lakehouse: LH,
  connected: true, access: "write", request_id: "bpa-1", errors: 1, warnings: 1, text: TEXT };
const CONNECTED = { allowed: true, active: { lakehouse_id: "l1", workspace_id: "w1", lakehouse_name: LH, access: "write" }, connections: [] };

const PLAN = { layer: "gold", layers: ["gold"], name: "SM_Gold", workspace_name: "Sales Test", workspace_id: "ws",
  lakehouse: "LH_Gold", existing: { id: "m1", url: "https://app.fabric.microsoft.com/x" }, tables: [], relationships: [] };
const FINDINGS = [
  { severity: "Error", category: "Performance", rule: "Hide foreign keys", object_type: "Column", object: "'FactSales'[customer_sk]",
    description: "Foreign keys should be hidden.", url: "" },
  { severity: "Warning", category: "Formatting", rule: "Mark primary keys", object_type: "Column", object: "'DimCustomer'[customer_sk]",
    description: "Set IsKey on the primary key column.", url: "" },
  { severity: "Info", category: "Maintenance", rule: "Add descriptions", object_type: "Table", object: "'FactSales'",
    description: "Visible objects should have a description.", url: "" }];
const last = (requestId, findings = FINDINGS, extra = {}) => ({ request_id: requestId, checked_at: new Date().toISOString(), package: "semantic-link-labs",
  version: "0.17.1", no_tables: false, counts: { Error: 1, Warning: 1, Info: 1 }, findings, ...extra });
const status = (requestId, findings, extra) => ({ model: "SM_Gold", model_id: "m1", env: "test", workspace_id: "ws", workspace_name: "Sales Test",
  version: "0.17.1", last: last(requestId, findings, extra), running: null, failed: null });

const apps = [];
// Each test opens the app with its own mocks and its own check id, so what one test shared doesn't show in the next.
async function open({ requestId, findings, lastExtra, optimize = CONNECTED, preview = () => WOULD, share = () => ({ ...WOULD, shared: 2, queued: 0 }) }) {
  const calls = [];
  const app = await openApp({ mocks: { meta_model_plan: () => PLAN,
    meta_model_ossie_models: () => ({ env: "test", models: [{ id: "m1", name: "SM_Gold" }] }),
    meta_model_directlake_setup: () => ({ env: "test", sku: "F32", capacity_sku: "F32", skus: ["F32"] }),
    model_bpa_status: () => status(requestId, findings, lastExtra),
    optimize_status: () => optimize,
    model_bpa_share_preview: (p) => { calls.push(["preview", p]); return preview(p); },
    model_bpa_share: (p) => { calls.push(["share", p]); return share(p); } } });
  apps.push(app);
  await app.page.setViewportSize({ width: 1280, height: 1100 });
  await app.page.waitForFunction(() => typeof renderModelTab === "function" && !!document.querySelector(".rail-item"));
  await app.page.evaluate(async () => {
    await loadSettings();
    state.user = { name: "Chris" };
    Object.assign(state.meta, { env: "test", tab: "model" });
    state.view = "metadata";
    const body = document.createElement("div");
    body.id = "model-under-test";
    document.querySelector("main, #main, body").prepend(body);
    await renderModelTab(body);
  });
  const card = app.page.locator("#model-under-test .bpa-card");
  await card.locator(".bpa-out").waitFor();
  return { app, page: app.page, card, calls, button: card.locator(".bpa-share-acts button"), line: card.locator(".bpa-share-line") };
}
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true }); };
const live = (page) => page.waitForFunction(() => {
  const b = document.querySelector("#model-under-test .bpa-share-acts button");
  return b && !b.disabled;
});

after(async () => { for (const app of apps) await app.close(); });

test("Share asks first: the dialog shows the engine's own words and sends back its confirm", { skip: noAxe }, async () => {
  const { app, page, card, calls, button, line } = await open({ requestId: "bpa-share-1" });
  await live(page);
  assert.equal(await button.textContent(), "Share with your team...");
  assert.equal(await button.getAttribute("title"), "Add this check's Error and Warning findings to Optimize > Opportunities");
  // Share sits beside Check in Fabric.
  assert.deepStrictEqual(await card.locator(".row").first().locator("button").allTextContents(), ["Share with your team...", "Check in Fabric"]);
  await button.click();
  const dlg = page.locator(".dialog");
  await dlg.waitFor();
  const text = await dlg.textContent();
  assert.match(text, new RegExp(`Share 2 findings to ${LH}\\?`));
  assert.ok(text.includes(TEXT), "the engine's sentence, word for word");
  assert.match(text, /Best practices findings carry no saving\./);
  for (const k of ["Findings", "Recommendations", "Items", "Workspaces"]) assert.ok(text.includes(k), k);
  assert.deepStrictEqual(calls, [["preview", { env: "test", layer: "gold", name: "SM_Gold" }]], "asking writes nothing");
  if (axeSource) assert.deepStrictEqual(await axeFindings(page, "#dialog-root"), []);
  await shot(page, "bpa-share-confirm");
  await dlg.getByRole("button", { name: "Share 2 findings" }).click();
  await card.locator(".assess-share-state.ok").waitFor();
  assert.deepStrictEqual(calls.at(-1), ["share", { env: "test", layer: "gold", name: "SM_Gold", approve: true, confirm: "c0ffee" }]);
  assert.match(await line.textContent(), new RegExp(`Shared to ${LH} at .+\\. 1 error and 1 warning\\. Your team sees them in Opportunities\\.`));
  assert.equal(await button.textContent(), "Shared");
  assert.ok(await button.isDisabled());
  assert.ok(await line.getByRole("button", { name: "Open Opportunities" }).isVisible());
  assert.deepStrictEqual(app.errors, []);
  await shot(page, "bpa-share-shared");
});

test("Cancel writes nothing", { skip }, async () => {
  const { page, calls, button, line } = await open({ requestId: "bpa-share-2" });
  await live(page);
  await button.click();
  await page.locator(".dialog").getByRole("button", { name: "Cancel" }).click();
  await page.locator(".dialog").waitFor({ state: "detached" });
  assert.deepStrictEqual(calls.map((c) => c[0]), ["preview"]);
  assert.equal(await line.textContent(), "");
  assert.ok(!(await button.isDisabled()));
});

test("if the findings changed, the engine asks again and the dialog says so", { skip }, async () => {
  let first = true;
  const { page, card, calls, button } = await open({ requestId: "bpa-share-3",
    preview: () => ({ ...WOULD, confirm: first ? "c0ffee" : "beef" }),
    share: () => {
      if (first) { first = false; throw new Error(`PermissionError: What would be added changed since you looked. ${TEXT}`); }
      return { ...WOULD, shared: 2, queued: 0 };
    } });
  await live(page);
  await button.click();
  await page.locator(".dialog").getByRole("button", { name: "Share 2 findings" }).click();
  await page.waitForSelector(".dialog .assess-share-state.warn");
  assert.match(await page.locator(".dialog").textContent(), /The findings changed since you looked/);
  await page.locator(".dialog").getByRole("button", { name: "Share 2 findings" }).click();
  await card.locator(".assess-share-state.ok").waitFor();
  assert.equal(calls.at(-1)[1].confirm, "beef", "the new confirm, not the old one");
});

test("waiting and refused each say what happened", { skip }, async () => {
  const waiting = await open({ requestId: "bpa-share-4", share: () => ({ ...WOULD, shared: 0, queued: 2, error: "timed out" }) });
  await live(waiting.page);
  await waiting.button.click();
  await waiting.page.locator(".dialog").getByRole("button", { name: "Share 2 findings" }).click();
  await waiting.card.locator(".assess-share-state.wait").waitFor();
  assert.match(await waiting.line.textContent(), new RegExp(`Waiting to share\\. ${LH} can't be reached right now, so the 2 findings wait on this PC`));
  assert.equal(await waiting.button.textContent(), "Waiting to share");
  assert.ok(await waiting.button.isDisabled());
  await shot(waiting.page, "bpa-share-waiting");

  const refused = await open({ requestId: "bpa-share-5", share: () => { throw new Error("You need Contributor on its workspace."); } });
  await live(refused.page);
  await refused.button.click();
  await refused.page.locator(".dialog").getByRole("button", { name: "Share 2 findings" }).click();
  await refused.card.locator(".assess-share-state.warn[role=alert]").waitFor();
  assert.match(await refused.line.textContent(), /Couldn't share\..*Contributor.*Nothing was shared\./);
  assert.ok(await refused.line.getByRole("button", { name: "Try again" }).isVisible());
  assert.deepStrictEqual(refused.app.errors, []);
});

test("with no central lakehouse or read-only access, Share is off and the line says why", { skip: noAxe }, async () => {
  const none = await open({ requestId: "bpa-share-6", optimize: { allowed: true, active: null, connections: [] } });
  await none.card.locator("#bpa-share-why").waitFor();
  assert.ok(await none.button.isDisabled());
  assert.equal(await none.button.getAttribute("aria-describedby"), "bpa-share-why");
  assert.match(await none.line.textContent(), /Sharing needs a central lakehouse\..*Settings > Optimize lakehouses/);
  if (axeSource) assert.deepStrictEqual(await axeFindings(none.page, "#model-under-test"), []);
  await shot(none.page, "bpa-share-no-lakehouse");

  const read = await open({ requestId: "bpa-share-7", optimize: { ...CONNECTED, active: { ...CONNECTED.active, access: "read" } } });
  await read.card.locator("#bpa-share-why").waitFor();
  assert.ok(await read.button.isDisabled());
  assert.match(await read.line.textContent(), new RegExp(`You can read but not write to ${LH}\\.`));
  assert.deepStrictEqual(read.calls, [], "nothing asked or written");
});

test("a check with Info findings only shows Share off with a reason, and a check with none has no Share", { skip }, async () => {
  const info = await open({ requestId: "bpa-share-8", findings: FINDINGS.filter((f) => f.severity === "Info") });
  await info.card.locator("#bpa-share-why").waitFor();
  assert.ok(await info.button.isDisabled());
  assert.match(await info.line.textContent(), /Nothing to share\. Only Error and Warning findings go to Opportunities, and this check found Info findings only\./);
  await shot(info.page, "bpa-share-info-only");

  const clean = await open({ requestId: "bpa-share-9", findings: [] });
  assert.equal(await clean.button.count(), 0);
  assert.equal(await clean.line.count(), 0);
});

// WR-1271: a rule that failed inside semantic-link-labs is named under the findings, so a short list isn't read as a pass.
test("rules the check couldn't evaluate are named under the tiles", { skip }, async () => {
  const VIEWS = "Avoid using views when using Direct Lake mode";
  const { app, card } = await open({ requestId: "bpa-share-not-evaluated", findings: [],
    lastExtra: { counts: { Error: 0, Warning: 0, Info: 0 },
      not_evaluated: [{ rule: VIEWS, error: "ValueError: cannot call `vectorize` on size 0 inputs unless `otypes` is set" }] } });
  const note = card.locator(".bpa-not-evaluated");
  assert.deepStrictEqual(await note.locator("p").allTextContents(), ["1 rule couldn't check every object, so its findings may be incomplete:",
    "Fix what the error names, such as refreshing a Direct Lake model in Fabric, then run the check again."]);
  assert.equal(await note.locator("li").textContent(), `${VIEWS} (ValueError: cannot call \`vectorize\` on size 0 inputs unless \`otypes\` is set)`);
  assert.equal((await card.locator(".pass-box").textContent()).trim(), "Nothing found in the objects that were checked.");
  assert.deepStrictEqual(app.errors, []);
  await shot(app.page, "bpa-not-evaluated");
});

test("a check where every rule ran shows no not-evaluated note", { skip }, async () => {
  const { card } = await open({ requestId: "bpa-share-all-evaluated", lastExtra: { not_evaluated: [] } });
  assert.equal(await card.locator(".bpa-not-evaluated").count(), 0);
});
