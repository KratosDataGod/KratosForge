// CPC-006: signed out, no page starts a sign-in on its own. Monitor's Runs once asked the engine for Fabric's
// pipeline runs, which opened an interactive sign-in while holding a lock, and every engine call after it
// waited (up to 10 minutes in the browser). Here every call goes to the real engine, signed out, with
// interactive sign-in recorded and refused (sign-in-guard/sitecustomize.py). Every rail page and every Monitor
// tab is opened; none may start a sign-in, and the engine must still answer at once. Choosing Sign in must.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const SETTLE_MS = 1500;  // after a page opens, for its reads to go out and come back
const ANSWER_MS = 15000;  // an engine that isn't stuck behind a sign-in answers well inside this

let app;
let log;
const signIns = () => (fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").filter(Boolean) : []);

before(async () => {
  if (skip) return;
  log = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "fd-sign-in-")), "sign-ins.log");
  const guard = path.join(__dirname, "sign-in-guard");
  app = await openApp({ engine: "all", engineEnv: {
    KF_SIGN_IN_LOG: log, PYTHONPATH: [guard, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) } });
});

after(async () => { await app?.close(); });

// The engine answers a call made now, rather than holding it behind a sign-in.
async function answersAtOnce(page, where) {
  const took = await page.evaluate(async (limit) => {
    const start = performance.now();
    const answer = rpc("environment").then(() => true, () => true);
    const late = new Promise((resolve) => setTimeout(() => resolve(false), limit));
    return (await Promise.race([answer, late])) ? performance.now() - start : null;
  }, ANSWER_MS);
  assert.ok(took !== null, `After ${where}, the engine didn't answer within ${ANSWER_MS / 1000} s`);
}

test("signed out, no rail page or Monitor tab starts a sign-in, and the engine keeps answering", { skip, timeout: 600000 }, async () => {
  const { page } = app;
  await page.waitForSelector("#rail .rail-item");
  assert.strictEqual(await page.evaluate(() => state.user || null), null, "the engine should start signed out");
  const views = await page.$$eval("#rail .rail-item", (items) => items.map((b) => b.title || b.textContent.trim()));
  assert.ok(views.length >= 4, `expected the rail's pages, found ${views.join(", ")}`);
  for (const [i, name] of views.entries()) {
    await page.locator("#rail .rail-item").nth(i).click();
    await page.waitForTimeout(SETTLE_MS);
    await answersAtOnce(page, `opening ${name}`);
    assert.deepStrictEqual(signIns(), [], `Opening ${name} started a sign-in`);
  }
  // Monitor's tabs, Runs first (with Preview on, as it starts): the one CPC-006 found.
  assert.ok(await page.evaluate(() => previewShown()), "Preview should be on, as it starts");
  const panels = await page.evaluate(() => { monitorPage.panel = "runs"; go("monitor");
    return [...document.querySelectorAll("#view .page.monitor [role=tab], #view .page.monitor .tabs button")].map((b) => b.textContent.trim()); });
  await page.waitForTimeout(SETTLE_MS);
  await answersAtOnce(page, "opening Monitor > Runs");
  assert.deepStrictEqual(signIns(), [], "Monitor > Runs started a sign-in");
  const note = page.locator("#view .monitor-note");
  await note.getByText("Sign in to see pipeline, copy job and dataflow runs in Fabric.").waitFor();
  assert.strictEqual(await note.getByRole("button", { name: "Sign in" }).count(), 1, "Runs offers Sign in for Fabric's runs");
  for (const [i, name] of panels.entries()) {
    await page.locator("#view .page.monitor [role=tab], #view .page.monitor .tabs button").nth(i).click();
    await page.waitForTimeout(SETTLE_MS);
    await answersAtOnce(page, `opening Monitor > ${name}`);
    assert.deepStrictEqual(signIns(), [], `Monitor > ${name} started a sign-in`);
  }
});

test("choosing Sign in on Runs does start one: the guard sees sign-ins", { skip, timeout: 120000 }, async () => {
  const { page } = app;
  await page.evaluate(() => { monitorPage.panel = "runs"; go("monitor"); });
  const button = page.locator("#view .monitor-note").getByRole("button", { name: "Sign in" });
  await button.click();
  for (let i = 0; i < 100 && !signIns().length; i++) await page.waitForTimeout(100);
  assert.strictEqual(signIns().length, 1, "Sign in should open one sign-in");
  assert.strictEqual(await page.evaluate(() => state.user || null), null, "the refused sign-in leaves Monitor signed out");
});
