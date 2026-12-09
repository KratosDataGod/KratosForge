// The Metrics across models card (meta.js metricsAcrossCard), from the OSSIE-009a UX mockup Chris approved
// 2026-12-09: Share asks first in a dialog with the count per rule and the engine's own words, then sends back
// its confirm; a partial check names the models it couldn't read; nothing found, too many models and refused
// each say what happened. Fabric, the engine and the central lakehouse are mocked.
// axe covers dialogs: meta.js:metricsAcrossCard
const { test, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");  // the cases that run axe
const LH = "LH_Optimize";
const TEXT = `Adds 4 findings and 4 recommendations from the semantic models check to ${LH}, about 3 items in 1 workspace: `
  + "metric, table and model names and ids as they are written, what was found and why, with anything that looks like a secret removed. "
  + "No expression text or data, and everyone who can read the lakehouse sees them, whatever they can open in Fabric.";
const RULES = { "semantic.metric-conflict": 1, "semantic.duplicate-measure": 2, "semantic.duplicate-table": 1 };
const WOULD = { findings: 4, recommendations: 4, items: 3, workspaces: 1, shared: 0, confirm: "c0ffee", lakehouse: LH,
  connected: true, access: "write", rules: RULES, unread: [], text: TEXT };
const CONNECTED = { allowed: true, active: { lakehouse_id: "l1", workspace_id: "w1", lakehouse_name: LH, access: "write" }, connections: [] };
const PLAN = { layer: "gold", layers: ["gold"], name: "SM_Gold", workspace_name: "Sales Test", workspace_id: "ws",
  lakehouse: "LH_Gold", existing: { id: "m1", url: "https://app.fabric.microsoft.com/x" }, tables: [], relationships: [] };
const MANY = Array.from({ length: 205 }, (_, i) => ({ id: `m${i}`, name: `SM_${i < 3 ? "Sales" : "Other"}_${i}` }));

const apps = [];
async function open({ optimize = CONNECTED, preview = () => WOULD, share = () => ({ ...WOULD, shared: 4, queued: 0 }), models = MANY } = {}) {
  const calls = [];
  const app = await openApp({ mocks: { meta_model_plan: () => PLAN,
    meta_model_ossie_models: () => ({ env: "test", models }),  // other cards on the tab list models too
    meta_model_directlake_setup: () => ({ env: "test", sku: "F32", capacity_sku: "F32", skus: ["F32"] }),
    model_bpa_status: () => ({ model: "SM_Gold", model_id: "m1", env: "test", last: null, running: null, failed: null }),
    optimize_status: () => optimize,
    model_semantic_share_preview: (p) => { calls.push(["preview", p]); return preview(p); },
    model_semantic_share: (p) => { calls.push(["share", p]); return share(p); } } });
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
  const card = app.page.locator("#model-under-test .sem-card");
  await card.waitFor();
  return { app, page: app.page, card, calls, button: card.locator(".sem-share-acts button"), line: card.locator(".sem-share-line") };
}
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true }); };
const live = (page) => page.waitForFunction(() => {
  const b = document.querySelector("#model-under-test .sem-share-acts button");
  return b && !b.disabled;
});
// Each test runs in its own app, but the card keeps its last state per environment for the page's life.
const fresh = (page) => page.evaluate(() => { for (const k of Object.keys(semShared)) delete semShared[k]; });

after(async () => { for (const app of apps) await app.close(); });

test("Share asks first: counts per rule, the engine's own words, then its confirm", { skip: noAxe }, async () => {
  const { app, page, card, calls, button, line } = await open();
  await live(page);
  assert.match(await card.locator("b").first().textContent(), /Metrics across models/);
  assert.equal(await button.textContent(), "Share with your team...");
  assert.equal(await button.getAttribute("title"), "Compare the semantic models in Sales Test and add what's found to Optimize > Opportunities");
  assert.deepStrictEqual(calls, [], "nothing is read until you ask");
  await button.click();
  const dlg = page.locator(".dialog");
  await dlg.waitFor();
  const text = await dlg.textContent();
  assert.match(text, new RegExp(`Share 4 findings to ${LH}\\?`));
  assert.ok(text.includes(TEXT), "the engine's sentence, word for word");
  assert.match(text, /These findings carry no saving\./);
  assert.deepStrictEqual(await dlg.locator(".sem-rule-tiles dt").allTextContents(), ["Metric conflicts", "Duplicate measures", "Duplicate tables"]);
  assert.deepStrictEqual(await dlg.locator(".sem-rule-tiles dd").allTextContents(), ["1", "2", "1"]);
  assert.equal(await dlg.locator("[role=alert]").count(), 0, "a full check has no partial note");
  assert.deepStrictEqual(calls, [["preview", { env: "test" }]], "asking writes nothing");
  if (axeSource) assert.deepStrictEqual(await axeFindings(page, "#dialog-root"), []);
  await shot(page, "sem-share-confirm");
  await dlg.getByRole("button", { name: "Share 4 findings" }).click();
  await card.locator(".assess-share-state.ok").waitFor();
  assert.deepStrictEqual(calls.at(-1), ["share", { env: "test", approve: true, confirm: "c0ffee" }]);
  assert.match(await line.textContent(),
    new RegExp(`Shared to ${LH} at .+\\. 1 metric conflict, 2 duplicate measures and 1 duplicate table from 3 models\\. Your team sees them in Opportunities\\.`));
  assert.equal(await button.textContent(), "Shared");
  assert.ok(await button.isDisabled());
  assert.ok(await line.getByRole("button", { name: "Open Opportunities" }).isVisible());
  if (axeSource) assert.deepStrictEqual(await axeFindings(page, "#model-under-test"), []);
  assert.deepStrictEqual(app.errors, []);
  await fresh(page);
});

test("Cancel writes nothing", { skip }, async () => {
  const { page, calls, button, line } = await open();
  await live(page);
  await button.click();
  await page.locator(".dialog").getByRole("button", { name: "Cancel" }).click();
  await page.locator(".dialog").waitFor({ state: "detached" });
  assert.deepStrictEqual(calls.map((c) => c[0]), ["preview"]);
  assert.equal(await line.textContent(), "");
  assert.ok(!(await button.isDisabled()));
});

test("a partial check names the models it couldn't read, in the dialog and after sharing", { skip }, async () => {
  const unread = ["SM_Broken", "SM_Locked"];
  const { page, card, button, line } = await open({ preview: () => ({ ...WOULD, unread }) });
  await live(page);
  await button.click();
  const dlg = page.locator(".dialog");
  await dlg.waitFor();
  assert.match(await dlg.textContent(), /2 of 5 models couldn't be read, so this check is partial\. Left out: SM_Broken and SM_Locked\. Share now, or cancel and check again later\./);
  await shot(page, "sem-share-partial");
  await dlg.getByRole("button", { name: "Share 4 findings" }).click();
  await card.locator(".assess-share-state.ok").waitFor();
  assert.match(await line.textContent(), /from 3 of 5 models\. SM_Broken and SM_Locked couldn't be read, so they weren't checked\./);
  await fresh(page);
});

test("if the findings changed, the engine asks again and the dialog says so", { skip }, async () => {
  let first = true;
  const { page, card, calls, button } = await open({
    preview: () => ({ ...WOULD, confirm: first ? "c0ffee" : "beef" }),
    share: () => {
      if (first) { first = false; throw new Error(`PermissionError: What would be added changed since you looked. ${TEXT}`); }
      return { ...WOULD, shared: 4, queued: 0 };
    } });
  await live(page);
  await button.click();
  await page.locator(".dialog").getByRole("button", { name: "Share 4 findings" }).click();
  await page.waitForSelector(".dialog .assess-share-state.warn");
  assert.match(await page.locator(".dialog").textContent(), /The findings changed since you looked/);
  await page.locator(".dialog").getByRole("button", { name: "Share 4 findings" }).click();
  await card.locator(".assess-share-state.ok").waitFor();
  assert.equal(calls.at(-1)[1].confirm, "beef", "the new confirm, not the old one");
  await fresh(page);
});

test("nothing found says so and opens no dialog", { skip }, async () => {
  const { page, card, calls, button, line } = await open({ preview: () => ({ ...WOULD, findings: 0, confirm: "", rules: {}, items: 3 }) });
  await live(page);
  await button.click();
  await card.locator(".assess-share-state.ok").waitFor();
  assert.match(await line.textContent(), /Nothing to share\. The 3 models in Sales Test have no metric conflicts, duplicate measures or duplicate tables\./);
  assert.equal(await page.locator(".dialog").count(), 0);
  assert.deepStrictEqual(calls.map((c) => c[0]), ["preview"]);
  await shot(page, "sem-share-none");
  await fresh(page);
});

test("too many models: choose the ones to check, at most 200, and only those are read", { skip: noAxe }, async () => {
  const tooMany = "ValueError: Sales Test has 205 semantic models, and one check reads at most 200. Choose the models to check.";
  const { app, page, card, calls, button, line } = await open({ preview: (p) => { if (!p.names) throw new Error(tooMany); return WOULD; } });
  await live(page);
  await button.click();
  await card.locator(".assess-share-state.warn[role=alert]").waitFor();
  assert.match(await line.textContent(), /Too many models for one check\. Sales Test has 205 semantic models, and one check reads at most 200\. Choose the models to check\./);
  await shot(page, "sem-share-many");
  await line.getByRole("button", { name: "Choose models..." }).click();
  const dlg = page.locator(".dialog");
  await dlg.waitFor();
  assert.match(await dlg.textContent(), /Choose models to check/);
  assert.match(await dlg.textContent(), /0 of 205 chosen\. One check reads at most 200\./);
  const go = dlg.getByRole("button", { name: /^Check/ });
  assert.ok(await go.isDisabled(), "nothing chosen, nothing to check");
  if (axeSource) assert.deepStrictEqual(await axeFindings(page, "#dialog-root"), []);
  await dlg.getByLabel("Filter models").fill("sales");
  assert.equal(await dlg.locator(".sem-pick input[type=checkbox]").count(), 3);
  for (const box of await dlg.locator(".sem-pick input[type=checkbox]").all()) await box.check();
  assert.match(await dlg.textContent(), /3 of 205 chosen\./);
  assert.equal(await go.textContent(), "Check 3 models");
  await shot(page, "sem-share-choose");
  await go.click();
  await page.locator(".dialog").getByRole("button", { name: "Share 4 findings" }).waitFor();
  assert.deepStrictEqual(calls.filter((c) => c[0] === "preview").at(-1)[1], { env: "test", names: ["SM_Sales_0", "SM_Sales_1", "SM_Sales_2"] });
  await page.locator(".dialog").getByRole("button", { name: "Share 4 findings" }).click();
  await card.locator(".assess-share-state.ok").waitFor();
  assert.deepStrictEqual(calls.at(-1), ["share", { env: "test", names: ["SM_Sales_0", "SM_Sales_1", "SM_Sales_2"], approve: true, confirm: "c0ffee" }]);
  assert.deepStrictEqual(app.errors, []);
  await fresh(page);
});

test("choosing more than one check reads keeps Check off", { skip }, async () => {
  const { page, card, button, line } = await open({ preview: () => { throw new Error("ValueError: Sales Test has 205 semantic models, and one check reads at most 200. Choose the models to check."); } });
  await live(page);
  await button.click();
  await card.locator(".assess-share-state.warn[role=alert]").waitFor();
  await line.getByRole("button", { name: "Choose models..." }).click();
  const dlg = page.locator(".dialog");
  await dlg.waitFor();
  await dlg.locator(".sem-pick input[type=checkbox]").evaluateAll((boxes) => boxes.forEach((b) => { b.checked = true; b.dispatchEvent(new Event("change")); }));
  assert.match(await dlg.textContent(), /205 of 205 chosen\./);
  assert.ok(await dlg.getByRole("button", { name: /^Check/ }).isDisabled());
  await dlg.getByRole("button", { name: "Cancel" }).click();
  await fresh(page);
});

test("waiting and refused each say what happened", { skip }, async () => {
  const waiting = await open({ share: () => ({ ...WOULD, shared: 0, queued: 4, error: "timed out" }) });
  await live(waiting.page);
  await waiting.button.click();
  await waiting.page.locator(".dialog").getByRole("button", { name: "Share 4 findings" }).click();
  await waiting.card.locator(".assess-share-state.wait").waitFor();
  assert.match(await waiting.line.textContent(), new RegExp(`Waiting to share\\. ${LH} can't be reached right now, so the 4 findings wait on this PC`));
  assert.equal(await waiting.button.textContent(), "Waiting to share");
  assert.ok(await waiting.button.isDisabled());
  await fresh(waiting.page);

  const refused = await open({ share: () => { throw new Error("You need Contributor on its workspace."); } });
  await live(refused.page);
  await refused.button.click();
  await refused.page.locator(".dialog").getByRole("button", { name: "Share 4 findings" }).click();
  await refused.card.locator(".assess-share-state.warn[role=alert]").waitFor();
  assert.match(await refused.line.textContent(), /Couldn't share\..*Contributor.*Nothing was shared\./);
  assert.ok(await refused.line.getByRole("button", { name: "Try again" }).isVisible());
  assert.deepStrictEqual(refused.app.errors, []);
  await fresh(refused.page);
});

test("with no central lakehouse or read-only access, Share is off and the line says why", { skip: noAxe }, async () => {
  const none = await open({ optimize: { allowed: true, active: null, connections: [] } });
  await none.card.locator("#sem-share-why").waitFor();
  assert.ok(await none.button.isDisabled());
  assert.equal(await none.button.getAttribute("aria-describedby"), "sem-share-why");
  assert.match(await none.line.textContent(), /Sharing needs a central lakehouse\..*Settings > Optimize lakehouses/);
  if (axeSource) assert.deepStrictEqual(await axeFindings(none.page, "#model-under-test"), []);
  await shot(none.page, "sem-share-no-lakehouse");

  const read = await open({ optimize: { ...CONNECTED, active: { ...CONNECTED.active, access: "read" } } });
  await read.card.locator("#sem-share-why").waitFor();
  assert.ok(await read.button.isDisabled());
  assert.match(await read.line.textContent(), new RegExp(`You can read but not write to ${LH}\\.`));
  assert.deepStrictEqual(read.calls, [], "nothing asked or written");
});
