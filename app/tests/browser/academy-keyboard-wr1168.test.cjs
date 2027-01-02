// WR-1168: a learner's journey through Academy with the keyboard alone, as a screen reader hears it. Path's
// sections and filter keep focus, an exercise opens on its heading, Start lands in the editor, Run and Check my
// work say their result, a hint takes focus and is read, and the crumb returns to the link that opened the
// exercise. In Assessments, Review and finish, Finish exam, See answers and why and Back to results put focus
// on the new view's heading, and the Show filters and Next keep it; Back to assessments returns to the tab. A pass's
// explanation is read aloud. Check names are words, never raw ids.
// The real engine throughout, as in academy.test.cjs.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const ENGINE = ["app_settings", "save_app_settings", "academy_catalog", "academy_certifications", "academy_certification", "academy_exercise", "academy_start", "academy_save",
  "academy_run", "academy_validate", "academy_hint", "academy_explanation", "academy_reset", "academy_readiness",
  "profile_get", "learn_catalog", "academy_exam_home", "academy_exam_start", "academy_exam_open", "academy_exam_answer",
  "academy_exam_flag", "academy_exam_check", "academy_exam_heartbeat", "academy_exam_pause", "academy_exam_finish",
  "academy_exam_review"];

const SOLUTION = `CREATE OR REPLACE TABLE silver_orders AS
SELECT order_id, status, amount, loaded_at
FROM (
    SELECT *, row_number() OVER (PARTITION BY order_id ORDER BY loaded_at DESC) AS load_rank
    FROM silver_orders
) AS ranked
WHERE load_rank = 1;

SELECT order_id, status, amount FROM silver_orders ORDER BY order_id;`;

let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ENGINE, mocks: { readiness_check: () => [] } });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
  // Everything the polite region says, in order (announce() replaces its text each time).
  await page().evaluate(() => {
    window.__said = [];
    const a = document.getElementById("announce");
    new MutationObserver(() => { if (a.textContent) window.__said.push(a.textContent); }).observe(a, { childList: true, characterData: true, subtree: true });
  });
});

after(async () => { await app?.close(); });

const active = () => page().evaluate(() => {
  const el = document.activeElement;
  return { tag: el.tagName, fkey: el.dataset.fkey || null, text: el.textContent.trim(), label: el.getAttribute("aria-label"), head: el.hasAttribute("data-assess-head") };
});
const heard = () => page().evaluate(() => window.__said.splice(0));
async function press(locator, key = "Enter") {
  await locator.focus();
  await page().keyboard.press(key);
}

test("Path: a section, Show only what's left and an exercise link keep the keyboard; the crumb comes back", { skip }, async () => {
  // DP-700, whatever an earlier test chose: the chosen certification is kept on this PC (#4145).
  await page().evaluate(() => { localStorage.removeItem("academy.pack"); Object.assign(academyPage, { pack: "dp-700", planned: null, open: null, tab: "path", open2: {} }); go("academy"); });
  await page().locator(".academy-acc").nth(1).waitFor();
  await press(page().locator(".academy-acc").nth(1));
  await page().waitForFunction(() => document.querySelectorAll(".academy-acc")[1]?.getAttribute("aria-expanded") === "true");
  await page().waitForFunction(() => document.activeElement?.classList.contains("academy-acc"));
  assert.strictEqual(await page().evaluate(() => document.activeElement.getAttribute("aria-expanded")), "true");
  await press(page().locator(".academy-path-head input[type=checkbox]"), "Space");
  const onLeftBox = () => document.activeElement === document.querySelector(".academy-path-head input[type=checkbox]");
  await page().waitForFunction((f) => academyPage.left && new Function(`return (${f})()`)(), onLeftBox.toString());
  await page().keyboard.press("Space");
  await page().waitForFunction((f) => !academyPage.left && new Function(`return (${f})()`)(), onLeftBox.toString());
  // Another certification through its card's Open, then DP-700 again (#3866's cards took the picker's place).
  for (const code of ["__OTHER__", "DP-700"]) {
    const open = code === "__OTHER__" ? page().locator(".academy-cert-card:not(.planned):not(.sel) button", { hasText: "Open" }).first()
      : page().getByRole("button", { name: `Open ${code}` });
    await open.waitFor();
    const before = await page().evaluate(() => academyPage.pack);
    await press(open);
    await page().waitForFunction((b) => academyPage.pack !== b, before);
    // Focus moves to the chosen card's heading, so the change is read and the keyboard isn't sent back to the top.
    await page().waitForFunction(() => document.activeElement?.matches("h3[data-cert]") && document.activeElement.dataset.cert === academyPage.pack);
  }
  await page().locator(".academy-table a").first().waitFor();
  // Open the first exercise link: focus lands on the exercise's heading.
  const link = page().locator(".academy-table a").first();
  const id = (await link.textContent()).trim();
  await press(link);
  await page().waitForFunction((x) => document.activeElement?.tagName === "H1" && document.activeElement.textContent.startsWith(x), id);
  // The crumb takes the learner back to that same link.
  await press(page().locator(".academy-crumb a"));
  await page().waitForFunction((x) => document.activeElement?.dataset.fkey === `ex:${x}`, id);
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".page.academy"), []);
});

test("An exercise: Start lands in the editor, Run and Check my work are read, a hint takes focus and is read", { skip }, async () => {
  await page().evaluate(() => academyOpen("E37"));
  await page().locator(".academy-exercise h1").waitFor();
  assert.strictEqual((await active()).tag, "H1");
  const reset = page().locator("button", { hasText: "Start the exercise" });
  if (await reset.count()) {
    await press(reset);
  } else {
    // Started by an earlier run of the suite: reset it so Start is there again.
    await page().evaluate(() => rpc("academy_reset", { pack_id: academyPage.pack, exercise_id: "E37" }).then(() => render()));
  }
  await page().locator(".learn-editor").waitFor({ timeout: 30000 });
  await page().waitForFunction(() => document.activeElement?.classList.contains("learn-editor"));
  assert.match(await page().locator(".learn-editor").getAttribute("aria-label"), /^Your SQL for E37$/);
  await heard();
  await page().keyboard.press("Control+Enter");
  await page().waitForFunction(() => !academyPage.busy && academyPage.run, null, { timeout: 30000 });
  await page().waitForFunction(() => window.__said.length);
  assert.match((await heard()).join(" | "), /rows? in \d+ ms on this PC|The statement returns no rows/);
  // Check my work on the starter answer: not yet, said aloud, focus stays on the button.
  await press(page().locator("button", { hasText: "Check my work" }));
  await page().waitForFunction(() => academyPage.check && !academyPage.check.running, null, { timeout: 60000 });
  await page().waitForFunction(() => window.__said.some((t) => /checks pass|Passed:/.test(t)));
  assert.match((await heard()).join(" | "), /Not yet: \d+ of \d+ checks pass|Passed: \d+ of \d+ checks/);
  assert.strictEqual((await active()).text, "Check my work");
  // A hint: focus goes to the hint just shown (a note, read on focus; #4106), not the page.
  await press(page().locator(".academy-panel [role=tab]", { hasText: "Hints" }));
  await press(page().locator(".academy-panel button", { hasText: "Show a hint" }));
  await page().waitForFunction(() => academyPage.hint);
  await page().waitForFunction(() => document.activeElement?.matches(".academy-panel .learn-hint")
    && document.activeElement.textContent.startsWith("Hint 1 of"));
  // A pass: Read why this works reads the explanation aloud.
  await page().locator(".learn-editor").fill(SOLUTION);
  await press(page().locator("button", { hasText: "Check my work" }));
  await page().waitForFunction(() => academyPage.check?.passed, null, { timeout: 60000 });
  await heard();
  await press(page().locator(".academy-panel button", { hasText: "Read why this works" }));
  await page().waitForFunction(() => document.querySelector(".academy-explain p")?.textContent);
  const why = await page().locator(".academy-explain p").textContent();
  await page().waitForFunction((t) => window.__said.includes(t), why);
});

test("Check names are plain words for every grader, never a raw id", { skip }, async () => {
  const names = await page().evaluate(() => ["result_matches", "idempotent", "config_matches", "repo_matches", "quiz_score",
    "project_builds", "objects_present", "deploy_safe", "pipeline_outcome", "dag_matches", "notebook_ran", "artifact_present",
    "schema_matches", "data_quality", "delta_table"].map((k) => academyCheckName(k)));
  for (const n of names) assert.doesNotMatch(n, /_/, n);
  // A non-SQL exercise's editor isn't called "Your SQL".
  await page().evaluate(() => academyOpen("E01"));
  await page().locator(".academy-exercise h1").waitFor();
  const start = page().locator("button", { hasText: "Start the exercise" });
  if (await start.count()) await press(start);
  await page().locator(".learn-editor").waitFor({ timeout: 30000 });
  assert.strictEqual(await page().locator(".learn-editor").getAttribute("aria-label"), "Your answer for E01");
  await press(page().locator("button", { hasText: "Check my work" }));
  await page().waitForFunction(() => academyPage.check && !academyPage.check.running, null, { timeout: 60000 });
  assert.doesNotMatch(await page().locator(".academy-panel-body .learn-checks").innerText(), /config_matches/);
  for (const n of names.slice(1)) assert.notStrictEqual(n, "Score", "a check name reads as a claim");
  assert.match(await page().locator(".academy-panel-body .learn-checks").innerText(), /Settings match/);
});

test("Assessments: each new view puts focus on its heading; Show filters and Next keep it", { skip }, async () => {
  await page().evaluate(() => {
    Object.assign(assess, { mode: "home", view: null, result: null, answers: null, pick: null });
    academyPage.open = null; academyPage.tab = "assessments"; go("academy");
  });
  await page().locator(".assess-cards").waitFor();
  await press(page().locator(".assess-card .tool.primary", { hasText: "Start practice exam" }));
  await page().locator(".assess-qpanel").waitFor();
  // The exam's questions are drawn at random, and a digit only answers a choice question: move on with N (a
  // shortcut too) to the first one, so an ordering or matching question first doesn't leave "2" answering nothing.
  const choice = () => page().evaluate(() => ["single", "multiple"].includes(assess.view.items[assess.cur].type));
  for (let i = 0; !(await choice()); i++) {
    assert.ok(i < 50, "no choice question in the practice exam");
    const at = await page().evaluate(() => assess.cur);
    await press(page().locator(".assess-stem"), "n");
    await page().waitForFunction((n) => assess.cur === n + 1, at);
  }
  await press(page().locator(".assess-stem"), "2");
  await page().waitForFunction(() => assess.view.items[assess.cur].answer);
  await press(page().locator(".assess .tool", { hasText: "Review and finish" }).first());
  await page().waitForFunction(() => assess.mode === "review");
  let a = await active();
  assert.ok(a.head && a.text === "Review before finishing", JSON.stringify(a));
  // A Show filter keeps focus on itself.
  await press(page().locator(".assess-switch button").nth(2));
  await page().waitForFunction(() => assess.filter === "all");
  assert.match((await active()).text, /^All \d+$/);
  await press(page().locator(".assess button", { hasText: "Finish exam" }));
  await page().locator("#dialog-root button", { hasText: "Finish exam" }).click();
  await page().waitForFunction(() => assess.mode === "results", null, { timeout: 30000 });
  await page().waitForFunction(() => document.activeElement?.hasAttribute("data-assess-head"));
  a = await active();
  assert.match(a.text, /^\d+(\.\d+)? of 50 \(\d+%\)$/);
  assert.strictEqual(await page().evaluate(() => document.activeElement.getAttribute("role")), "heading");
  await press(page().locator(".assess button", { hasText: "See answers and why" }));
  await page().waitForFunction(() => assess.mode === "answers", null, { timeout: 30000 });
  assert.strictEqual((await active()).text, "Answers and why");
  await press(page().locator(".assess-qfoot button", { hasText: "Next" }));
  await page().waitForFunction(() => assess.answerAt === 1);
  assert.match((await active()).text, /Next/);
  await press(page().locator(".assess button", { hasText: "Back to results" }));
  await page().waitForFunction(() => assess.mode === "results");
  assert.ok((await active()).head);
  // Back to assessments puts focus on the Assessments tab.
  await press(page().locator(".assess button", { hasText: "Back to assessments" }));
  await page().waitForFunction(() => document.activeElement?.getAttribute("role") === "tab" && document.activeElement.textContent.trim() === "Assessments");
  await page().locator(".assess-cards").waitFor();
  if (axeSource) assert.deepStrictEqual(await axeFindings(page(), ".page.academy"), []);
});
