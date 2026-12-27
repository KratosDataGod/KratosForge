// Cell comments (notebook-comments.js), what the other tests leave unchecked: threads on one cell
// listed by when they were started, the panel staying shut until it is opened, the badge's hover
// text, Comments taking the place of Validate, a comment on several lines, a markdown cell's comment
// being on the whole cell, Edit sending nothing when the text is the same or the box is cancelled,
// and deleting a one-comment thread. The engine's replies are mocked; what the person sees and what
// was sent is checked.
// Mutation batch 782 (docs/quality/mutation/batch-782.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CELLS = [
  { type: "code", cell_id: "c1", source: "a = 1\nb = 2\nc = 3", meta: {} },
  { type: "code", cell_id: "c2", source: "d = 4", meta: {} },
  { type: "markdown", cell_id: "c3", source: "# Notes\nmore text", meta: {} },
];
const ME = { name: "Chris", id: "u1" };
// On cell 1, "Later" was started after "Earlier" and has a reply; it comes first in the file.
const THREADS = [
  { id: "t2", cell_id: "c1", resolved: false, comments: [
    { id: "k2", text: "Later", author: "Ana", author_id: "u2", at: "2026-11-01T10:00:00Z" },
    { id: "k3", text: "A reply", author: "Ana", author_id: "u2", at: "2026-11-01T10:30:00Z" }] },
  { id: "t1", cell_id: "c1", resolved: false, lines: [1, 2], quote: "a = 1\nb = 2", comments: [
    { id: "k1", text: "Earlier", author: "Chris", author_id: "u1", at: "2026-11-01T09:00:00Z" }] },
  { id: "t3", cell_id: "c2", resolved: false, comments: [
    { id: "k4", text: "Only one", author: "Chris", author_id: "u1", at: "2026-11-01T11:00:00Z" }] },
];

let app;
const page = () => app.page;
const pane = () => page().locator(".commentspane");
const sent = (m) => app.calls.filter((c) => c.method === m).map((c) => c.params);
// Polls a condition on what was sent (no fixed wait), for up to 5 seconds.
async function until(ok) {
  for (let i = 0; i < 100 && !ok(); i++) await new Promise((r) => setTimeout(r, 50));
  assert.ok(ok());
}

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    save_notebook: () => ({ saved: true }),
    notebook_comments_list: () => ({ threads: structuredClone(THREADS), me: ME }),
    notebook_comment_edit: () => ({ threads: structuredClone(THREADS), me: ME }),
    notebook_comment_delete: () => ({ threads: structuredClone(THREADS).filter((t) => t.id !== "t3"), me: ME }),
    notebook_validate_list: () => [],
    notebook_validate_check: () => ({ problems: [] }),
    notebook_cleanup_plan: () => ({ tidy: [], suggestions: [] }),
  } });
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  await page().evaluate((cells) => {
    closeDialog(); closeDialog();
    loadIntoState({ name: "Review", cells: structuredClone(cells) });
    state.ribbonTab = "view";
    go("notebook");
  }, CELLS);
  await page().locator("[data-cell]").nth(1).locator(".comment-badge").waitFor();
  app.calls.length = 0;
  app.errors.length = 0;
});

test("the panel stays shut until it is opened, even after the comments are read and the notebook is drawn again", { skip }, async () => {
  await page().evaluate(() => renderNotebook());
  await page().locator("[data-cell]").nth(1).locator(".comment-badge").waitFor();
  assert.strictEqual(await pane().count(), 0);
  assert.strictEqual(await page().getByRole("button", { name: "Comments", exact: true }).getAttribute("aria-pressed"), "false");
});

test("threads on one cell are listed by when they were started, not by their latest reply", { skip }, async () => {
  await page().locator("[data-cell]").first().locator(".comment-badge").click();
  await pane().getByText("Cell 1 only").waitFor();
  assert.deepStrictEqual(await pane().locator(".comment-thread").evaluateAll((ts) => ts.map((t) => t.querySelector(".comment-text").textContent)), ["Earlier", "Later"]);
  assert.deepStrictEqual(app.errors, []);
});

test("a cell's badge says how many open threads it has on hover", { skip }, async () => {
  const one = page().locator("[data-cell]").nth(1).locator(".comment-badge");
  const two = page().locator("[data-cell]").first().locator(".comment-badge");
  assert.strictEqual(await one.getAttribute("title"), "1 open comment thread");
  assert.strictEqual(await two.getAttribute("title"), "2 open comment threads");
  const bb = await one.locator("svg").boundingBox();
  assert.strictEqual(bb.width, 14);
});

test("opening Comments closes Validate, and the Comments panel shows", { skip }, async () => {
  await page().evaluate(() => openValidate(state.notebook));
  await page().locator(".validatepane").waitFor();
  await page().evaluate(() => openComments(state.notebook));
  await pane().locator(".comment-thread").first().waitFor();
  assert.strictEqual(await page().locator(".validatepane").count(), 0);
});

test("a thread on several lines says which lines in the panel", { skip }, async () => {
  await page().evaluate(() => openComments(state.notebook));
  await pane().locator('[data-thread="t1"]').getByText("Cell 1, lines 1-2", { exact: true }).waitFor();
});

test("opening Validate after Comments puts Validate in its place", { skip }, async () => {
  await page().evaluate(() => openComments(state.notebook));
  await pane().locator(".comment-thread").first().waitFor();
  await page().evaluate(() => openValidate(state.notebook));
  await page().locator(".validatepane").waitFor();
  assert.strictEqual(await pane().count(), 0);
});

test("the command bar offers the comment commands on a notebook, and not on another page", { skip }, async () => {
  const offered = async () => {
    await page().evaluate(() => openPalette("comment"));
    const texts = await page().locator("#palette-list [role=option]").allInnerTexts();
    await page().keyboard.press("Escape");
    await page().locator("#palette").waitFor({ state: "detached" });
    return texts.map((t) => t.trim());
  };
  const onNotebook = await offered();
  assert.ok(onNotebook.includes("Show comments on this notebook"), onNotebook.join(" | "));
  assert.ok(onNotebook.includes("Comment on the selected cell"), onNotebook.join(" | "));
  await page().evaluate(() => go("home"));
  const elsewhere = await offered();
  assert.ok(!elsewhere.includes("Show comments on this notebook"), elsewhere.join(" | "));
  assert.ok(!elsewhere.includes("Comment on the selected cell"), elsewhere.join(" | "));
});

test("a comment on several lines of code says which lines", { skip }, async () => {
  await page().evaluate(() => {
    const cell = state.notebook.cells[0];
    editors.get(cell.id).dispatch({ selection: { anchor: 0, head: 11 } });  // "a = 1\nb = 2"
  });
  await page().evaluate(() => { addComment(state.notebook, state.notebook.cells[0]); });
  const d = page().getByRole("dialog", { name: "Comment on cell 1" });
  await d.getByText("On lines 1-2.", { exact: false }).waitFor();
  await d.getByRole("button", { name: "Cancel" }).click();
  await d.waitFor({ state: "detached" });
});

test("a comment on a markdown cell is on the whole cell, even with text selected in it", { skip }, async () => {
  const cell = page().locator("[data-cell]").nth(2);
  await cell.dblclick();
  await page().waitForFunction(() => !!editors.get(state.notebook.cells[2].id));
  await page().evaluate(() => {
    const c = state.notebook.cells[2];
    editors.get(c.id).dispatch({ selection: { anchor: 0, head: 7 } });
  });
  await page().evaluate(() => { addComment(state.notebook, state.notebook.cells[2]); });
  const d = page().getByRole("dialog", { name: "Comment on cell 3" });
  await d.getByText("On the cell.", { exact: false }).waitFor();
  await d.getByRole("button", { name: "Cancel" }).click();
  await d.waitFor({ state: "detached" });
});

test("Edit sends nothing when the text is unchanged or the box is cancelled", { skip }, async () => {
  await page().evaluate(() => openComments(state.notebook));
  const t3 = pane().locator('[data-thread="t3"]');
  await t3.getByRole("button", { name: "Edit" }).click();
  const d = page().getByRole("dialog", { name: "Edit comment" });
  await d.getByRole("button", { name: "Save" }).click();
  await d.waitFor({ state: "detached" });
  await t3.getByRole("button", { name: "Edit" }).click();
  await d.getByRole("button", { name: "Cancel" }).click();
  await d.waitFor({ state: "detached" });
  // A third, real edit is sent, so the two above had their chance to send.
  await t3.getByRole("button", { name: "Edit" }).click();
  await d.locator("textarea").fill("Only one, edited");
  await d.getByRole("button", { name: "Save" }).click();
  await d.waitFor({ state: "detached" });
  await until(() => sent("notebook_comment_edit").length > 0);
  assert.deepStrictEqual(sent("notebook_comment_edit").map((p) => p.text), ["Only one, edited"]);
});

test("deleting a thread with one comment says '1 comment'", { skip }, async () => {
  await page().evaluate(() => openComments(state.notebook));
  await pane().locator('[data-thread="t3"]').getByRole("button", { name: "Delete" }).click();
  const confirm = page().getByRole("dialog", { name: "Delete this thread?" });
  assert.match(await confirm.innerText(), /The thread and its 1 comment are removed from the notebook file\./);
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await confirm.waitFor({ state: "detached" });
});
