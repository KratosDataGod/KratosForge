// A notebook saved in VS Code and edited here, against the real engine (Preview, WR-506): changes on one
// side merge on their own; a cell edited on both sides, deleted on one side and edited on the other, or
// cells moved on both, are each picked side by side, and only a pick for every one saves (vscode.js nbSyncMerge).
// A file saved again in VS Code while the person picks is shown again; a failed save keeps the edits and the
// picks; a running cell gets the whole-notebook question; a narrow window stacks the two sides.
// axe covers dialogs: vscode.js:nbSyncMerge
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const { playwright, openApp, axeSource, axeFindings, animationsDone } = require("./harness.cjs");

const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");  // the cases that run axe

const ENGINE = ["list_notebooks", "open_notebook", "save_notebook", "notebook_sync_merge", "notebook_disk_stamp", "notebook_places",
  "compute_check", "kernel_variables", "notebook_versions", "notebook_version"];
const NAME = "Sales clean";
const CHOOSER = "This notebook changed in both places";
const OLD = "This notebook changed outside KratosForge";
const CELLS = ["# Load\ndf = load()", "# Parameters\nday = 1", "# Clean\ndf = df.dropna()", "# Join regions\ndf = join(df)", "# Summary chart\nplot(df)"];

let app;
const page = () => app.page;

function notebookFile() {
  const found = fs.readdirSync(app.engineHome, { recursive: true }).find((p) => path.basename(p) === `${NAME}.ipynb`
    && !p.split(path.sep).includes("notebook-versions"));
  return path.join(app.engineHome, found);
}
const onDisk = () => JSON.parse(fs.readFileSync(notebookFile(), "utf8")).cells.map((c) => [].concat(c.source).join(""));

// What VS Code does: rewrites the file.
function saveOutside(change) {
  const file = notebookFile();
  const nb = JSON.parse(fs.readFileSync(file, "utf8"));
  change(nb.cells);
  fs.writeFileSync(file, JSON.stringify(nb, null, 1));
}

// Each test starts from the five cells saved and open here, with preview features shown.
async function startClean(preview = true) {
  await page().evaluate(async ({ name, cells, preview }) => {
    closeDialog();
    state.settings = { ...(state.settings || {}), show_preview: { value: preview } };
    if (state.notebook) { state.notebook.dirty = false; state.notebook.diskConflict = false; }
    await rpc("save_notebook", { name, cells: cells.map((source) => ({ type: "code", source })) });
    await openNotebook(name);
  }, { name: NAME, cells: CELLS, preview });
  await page().waitForFunction(() => state.notebook && !state.notebook.dirty && !state.notebook.diskConflict);
}

// Edits here, then saves, as autosave would.
async function editHere(change) {
  await page().evaluate((change) => { new Function("cells", change)(state.notebook.cells); state.notebook.dirty = true; saveNotebook(); },
    change.toString().replace(/^\(?cells\)? => \{?|\}$/g, ""));
}

before(async () => {
  if (skip) return;
  app = await openApp({ viewport: { width: 1440, height: 900 }, engine: ENGINE });
});

after(async () => { if (app) await app.close(); });

test("a change on each side, in different cells, merges and saves without asking", { skip }, async () => {
  await startClean();
  saveOutside((cells) => { cells[0].source = ["# Load\ndf = load(fast=True)"]; });
  await editHere("cells[4].source = '# Summary chart\\nplot(df, title=\"Sales\")';");
  await page().getByText(`Merged the changes saved in VS Code with yours in ${NAME}. Both versions are under Versions.`, { exact: true }).first().waitFor();
  assert.deepStrictEqual(onDisk(), ["# Load\ndf = load(fast=True)", CELLS[1], CELLS[2], CELLS[3], '# Summary chart\nplot(df, title="Sales")']);
  assert.ok(await page().evaluate(() => !state.notebook.dirty && !state.notebook.diskConflict));
  // The toast comes once the merge is on disk, before the notebook is read back (nbSyncSave), so the
  // screen shows the merge a moment later.
  await page().waitForFunction(() => state.notebook.cells[0].source === "# Load\ndf = load(fast=True)");
  assert.strictEqual(await page().getByRole("dialog").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("a cell edited on both sides is shown side by side, and Save waits for a pick", { skip: noAxe }, async () => {
  await startClean();
  saveOutside((cells) => { cells[2].source = ["# Clean\ndf = df.dropna().drop_duplicates()"]; });
  await editHere("cells[2].source = '# Clean\\ndf = df.dropna(subset=[\"order_id\"])';");
  const dialog = page().getByRole("dialog", { name: CHOOSER });
  await dialog.waitFor();
  await dialog.getByText("Edited on both sides").waitFor();
  assert.ok(await dialog.getByRole("button", { name: "Save" }).isDisabled());
  await dialog.getByText("Pick 1 more to save.").waitFor();
  assert.ok(fs.readFileSync(notebookFile(), "utf8").includes("drop_duplicates"), "nothing saved over VS Code's edit yet");
  assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
  if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "notebook-sync-merge.png") });
  await dialog.getByRole("radio", { name: "Keep both" }).check();
  await dialog.getByRole("button", { name: "Save" }).click();
  await dialog.waitFor({ state: "detached" });
  await page().waitForFunction(() => !state.notebook.dirty && !state.notebook.diskConflict);
  const cells = JSON.parse(fs.readFileSync(notebookFile(), "utf8")).cells;
  assert.deepStrictEqual(cells.slice(2, 4).map((c) => [].concat(c.source).join("")),
    ['# Clean\ndf = df.dropna(subset=["order_id"])', "# Clean\ndf = df.dropna().drop_duplicates()"]);  // mine, then VS Code's
  assert.strictEqual(cells[3].metadata["application/vnd.databricks.v1+cell"]?.title, "From VS Code");
  assert.strictEqual(await page().getByRole("dialog").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("a cell deleted in VS Code and edited here, and cells moved on both sides, each get a pick", { skip: noAxe }, async () => {
  await startClean();
  saveOutside((cells) => { cells.splice(4, 1); cells.unshift(cells.splice(1, 1)[0]); });  // deleted Summary chart; Parameters to the top
  await editHere("cells[4].source = '# Summary chart\\nplot(df, x=\"region\")'; cells.splice(2, 0, cells.splice(3, 1)[0]);");
  const dialog = page().getByRole("dialog", { name: CHOOSER });
  await dialog.getByText("Deleted in VS Code, edited here").waitFor();
  await dialog.getByText("Reordered on both sides").waitFor();
  await dialog.getByText("This cell was deleted in VS Code.").waitFor();
  await dialog.getByText("Pick 2 more to save.").waitFor();
  assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
  await dialog.getByRole("button", { name: "Use all VS Code's" }).click();
  await dialog.getByText("Every difference has a pick.").waitFor();
  await dialog.getByRole("button", { name: "Save" }).click();
  await dialog.waitFor({ state: "detached" });
  await page().waitForFunction(() => !state.notebook.dirty && !state.notebook.diskConflict);
  assert.deepStrictEqual(onDisk(), [CELLS[1], CELLS[0], CELLS[2], CELLS[3]]);  // VS Code's order, the chart deleted
  assert.deepStrictEqual(app.errors, []);
});

test("Cancel changes nothing: the edits stay on screen, unsaved", { skip }, async () => {
  await startClean();
  saveOutside((cells) => { cells[1].source = ["# Parameters\nday = 2"]; });
  await editHere("cells[1].source = '# Parameters\\nday = 3';");
  const dialog = page().getByRole("dialog", { name: CHOOSER });
  await dialog.waitFor();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  assert.ok(await page().evaluate(() => state.notebook.dirty && state.notebook.diskConflict));
  assert.strictEqual(await page().evaluate(() => state.notebook.cells[1].source), "# Parameters\nday = 3");
  assert.strictEqual(onDisk()[1], "# Parameters\nday = 2");
  const kinds = await page().evaluate(() => rpc("notebook_versions", { name: "Sales clean" }).then((l) => l.versions.map((v) => v.kind)));
  assert.ok(kinds.includes("changed outside") && kinds.includes("not saved"), kinds.join(","));
});

test("with preview features hidden, the whole-notebook question is asked as before", { skip }, async () => {
  await startClean(false);
  saveOutside((cells) => { cells[0].source = ["# Load\ndf = load(2)"]; });
  await editHere("cells[4].source = '# Summary chart\\nplot(df, 2)';");
  await page().getByRole("dialog", { name: OLD }).waitFor();
  assert.strictEqual(await page().getByRole("dialog", { name: CHOOSER }).count(), 0);
});

// The chooser for a cell edited on both sides (cell 3, "Clean").
async function bothEdited(theirs = "df = df.dropna().drop_duplicates()") {
  saveOutside((cells) => { cells[2].source = [`# Clean\n${theirs}`]; });
  await editHere("cells[2].source = '# Clean\\ndf = df.dropna(subset=[\"order_id\"])';");
  const dialog = page().getByRole("dialog", { name: CHOOSER });
  await dialog.getByText("Edited on both sides").waitFor();
  return dialog;
}

test("VS Code saving the notebook again while the person picks shows it again, and no pick applies to what wasn't shown", { skip: noAxe }, async () => {
  await startClean();
  let dialog = await bothEdited();
  saveOutside((cells) => { cells[2].source = ["# Clean\ndf = df.dropna(how=\"all\")"]; });  // saved again in VS Code
  await dialog.getByRole("button", { name: "Use all VS Code's" }).click();
  await dialog.getByRole("button", { name: "Save" }).click();
  dialog = page().getByRole("dialog", { name: CHOOSER });
  await dialog.getByText("VS Code saved this notebook again, so the differences now show its latest version. Pick a version for each one again.").waitFor();
  await dialog.getByText('df = df.dropna(how="all")').waitFor();
  assert.strictEqual(await dialog.getByText("drop_duplicates").count(), 0, "the older VS Code version isn't shown");
  assert.strictEqual(onDisk()[2], '# Clean\ndf = df.dropna(how="all")', "nothing saved over the newer file");
  await dialog.getByText("Pick 1 more to save.").waitFor();  // the earlier pick doesn't carry over
  assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
  await dialog.getByRole("radio", { name: "Keep mine" }).check();
  await dialog.getByRole("button", { name: "Save" }).click();
  await dialog.waitFor({ state: "detached" });
  await page().waitForFunction(() => !state.notebook.dirty && !state.notebook.diskConflict);
  assert.strictEqual(onDisk()[2], '# Clean\ndf = df.dropna(subset=["order_id"])');
  assert.strictEqual(await page().getByRole("dialog").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});

test("a merge that fails to save keeps the edits here, the file and the picks, and Save can be tried again", { skip }, async () => {
  await startClean();
  const dialog = await bothEdited();
  await page().evaluate(() => {
    const real = window.__TAURI__.core.invoke;
    window.__restoreInvoke = () => { window.__TAURI__.core.invoke = real; };
    window.__TAURI__.core.invoke = (cmd, args) => (cmd === "rpc" && args.method === "notebook_sync_merge"
      ? Promise.reject(new Error("The disk is full.")) : real(cmd, args));
  });
  try {
    await dialog.getByRole("radio", { name: "Keep mine" }).check();
    await dialog.getByRole("button", { name: "Save" }).click();
    await page().getByText("Couldn't save the merged notebook: The disk is full.").first().waitFor();
    assert.ok(await dialog.isVisible(), "the chooser stays open");
    assert.ok(await dialog.getByRole("radio", { name: "Keep mine" }).isChecked(), "the pick is kept");
    await dialog.getByText("Every difference has a pick.").waitFor();
    assert.ok(!(await dialog.getByRole("button", { name: "Save" }).isDisabled()), "Save can be tried again");
    assert.ok(await page().evaluate(() => state.notebook.dirty && state.notebook.diskConflict));
    assert.strictEqual(await page().evaluate(() => state.notebook.cells[2].source), '# Clean\ndf = df.dropna(subset=["order_id"])');
    assert.strictEqual(onDisk()[2], "# Clean\ndf = df.dropna().drop_duplicates()");
  } finally {
    await page().evaluate(() => window.__restoreInvoke());
  }
  await dialog.getByRole("button", { name: "Save" }).click();  // tried again, once the disk has room
  await dialog.waitFor({ state: "detached" });
  await page().waitForFunction(() => !state.notebook.dirty && !state.notebook.diskConflict);
  assert.strictEqual(onDisk()[2], '# Clean\ndf = df.dropna(subset=["order_id"])');
});

test("while a cell is running, the whole-notebook question is asked instead, since the screen can't be replaced", { skip }, async () => {
  await startClean();
  await page().evaluate(() => { state.notebook.cells[0].status = "running"; });
  try {
    saveOutside((cells) => { cells[2].source = ["# Clean\ndf = df.dropna().drop_duplicates()"]; });
    await editHere("cells[2].source = '# Clean\\ndf = df.dropna(subset=[\"order_id\"])';");
    const old = page().getByRole("dialog", { name: OLD });
    await old.getByText("A cell is running. Stop it to load the other version.").waitFor();
    assert.strictEqual(await page().getByRole("dialog", { name: CHOOSER }).count(), 0);
    assert.ok(await old.getByRole("button", { name: "Load its version" }).isDisabled());
    assert.strictEqual(onDisk()[2], "# Clean\ndf = df.dropna().drop_duplicates()");
  } finally {
    await page().evaluate(() => { state.notebook.cells[0].status = "idle"; closeDialog(); });
  }
});

test("while the whole-notebook question is already open, a later save doesn't stack the chooser over it", { skip }, async () => {
  await startClean();
  await page().evaluate(() => { state.notebook.cells[0].status = "running"; });
  try {
    saveOutside((cells) => { cells[2].source = ["# Clean\ndf = df.dropna().drop_duplicates()"]; });
    await editHere("cells[2].source = '# Clean\\ndf = df.dropna(subset=[\"order_id\"])';");
    const old = page().getByRole("dialog", { name: OLD });
    await old.waitFor();
    await page().evaluate(() => { state.notebook.cells[0].status = "idle"; });  // the cell ends; the question stays open
    saveOutside((cells) => { cells[1].source = ["# Parameters\nday = 9"]; });
    await editHere("cells[3].source = '# Join regions\\ndf = join(df, how=\"left\")';");
    await page().waitForTimeout(300);
    assert.strictEqual(await page().getByRole("dialog").count(), 1);
    assert.strictEqual(await page().getByRole("dialog", { name: CHOOSER }).count(), 0);
    assert.ok(await old.isVisible(), "the open question is left as it is");
    assert.strictEqual(onDisk()[1], "# Parameters\nday = 9");  // nothing saved over either VS Code save
  } finally {
    await page().evaluate(() => { state.notebook.cells[0].status = "idle"; closeDialog(); });
  }
});

test("at 960 px wide the two sides stay side by side, with nothing scrolling sideways", { skip: noAxe }, async () => {
  await startClean();
  await page().setViewportSize({ width: 960, height: 900 });
  try {
    const dialog = await bothEdited();
    await animationsDone(page());  // measured once the dialog has finished coming in
    const [here, there] = await dialog.locator(".sync-conf").first().locator(".sync-side").all();
    const a = await here.boundingBox();
    const b = await there.boundingBox();
    assert.ok(Math.abs(a.y - b.y) < 1 && b.x >= a.x + a.width - 1, JSON.stringify({ a, b }));
    assert.ok(await page().evaluate(() => {
      const box = document.querySelector(".dialog");
      return box.scrollWidth <= box.clientWidth + 1 && document.documentElement.scrollWidth <= window.innerWidth;
    }), "no sideways scroll");
    assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
    if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "notebook-sync-merge-960.png") });
    await dialog.getByRole("button", { name: "Cancel" }).click();
  } finally {
    await page().setViewportSize({ width: 1440, height: 900 });
  }
});

test("in a narrow window the two sides stack, with mine on top, and nothing scrolls sideways", { skip: noAxe }, async () => {
  await startClean();
  await page().setViewportSize({ width: 600, height: 900 });
  try {
    const dialog = await bothEdited();
    await animationsDone(page());  // measured once the dialog has finished coming in
    const [here, there] = await dialog.locator(".sync-conf").first().locator(".sync-side").all();
    const a = await here.boundingBox();
    const b = await there.boundingBox();
    assert.ok(Math.abs(a.x - b.x) < 1 && b.y >= a.y + a.height - 1, JSON.stringify({ a, b }));
    assert.match(await here.locator(".sync-side-head").innerText(), /Here, in KratosForge/);
    assert.ok(await page().evaluate(() => {
      const box = document.querySelector(".dialog");
      return box.scrollWidth <= box.clientWidth + 1 && document.documentElement.scrollWidth <= window.innerWidth;
    }), "no sideways scroll");
    assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
    if (SHOTS) await page().screenshot({ path: path.join(SHOTS, "notebook-sync-merge-narrow.png") });
    await dialog.getByRole("button", { name: "Cancel" }).click();
  } finally {
    await page().setViewportSize({ width: 1440, height: 900 });
  }
});
