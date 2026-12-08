// Notebook formats (notebook-formats.js), what the other tests leave unchecked: the export sends the
// notebook's lakehouse, Share > Export opens the formats under the Share button, the command bar offers
// the exports only on a notebook, and the import dialog's folder column, its one-notebook toast, the
// Import button held while importing and given back after a failure, and a file of exactly 64 MB.
// The engine's replies are mocked; what the person sees and what was sent is checked.
// Mutation batch 783 (docs/quality/mutation/batch-783.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const CHECK = { format: "Databricks archive", notebooks: [
  { name: "Sales", source_name: "Sales", folder: "Shared/Reports", cells: 2, markdown: 0, languages: ["python"], notes: [] }] };
// A test sets these: what the import answers, and a promise that holds it back.
const db = { importFails: false, hold: null };

let app;
const page = () => app.page;
const sent = (m) => app.calls.filter((c) => c.method === m).map((c) => c.params);

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    save_notebook: () => ({ saved: true }), notebook_syntax: () => [], kernel_variables: () => [],
    notebook_export: () => ({ path: "C:/Users/me/Downloads/Sales.ipynb", notes: [] }),
    notebook_formats_import_check: () => structuredClone(CHECK),
    notebook_formats_import: async () => {
      if (db.hold) await db.hold;
      if (db.importFails) throw new Error("The notebooks folder is read-only.");
      return { created: ["Sales"] };
    },
  } });
  app.errors.length = 0;
});
after(async () => { await app?.close(); });

beforeEach(async () => {
  if (skip) return;
  Object.assign(db, { importFails: false, hold: null });
  await page().evaluate(() => {
    closeDialog(); closeMenu();
    loadIntoState({ name: "Sales", cells: [{ type: "code", cell_id: "c1", source: "x = 1", meta: {} }] });
    state.ribbonTab = "home";
    go("notebook");
  });
  await page().locator("[data-cell]").first().waitFor();
  app.calls.length = 0;
  app.errors.length = 0;
});

async function pick(name = "export.dbc", bytes = 4) {
  await page().evaluate(() => { nbfImportDialog(); });
  const input = page().getByLabel("Notebook file");
  await input.waitFor({ state: "attached" });
  await input.evaluate((el, [n, size]) => {
    const dt = new DataTransfer();
    dt.items.add(new File([new Uint8Array(size)], n));
    el.files = dt.files;
    el.dispatchEvent(new Event("change"));
  }, [name, bytes]);
}

test("the export sends the notebook's lakehouse with its cells", { skip }, async () => {
  await page().evaluate(() => { state.notebook.lakehouse = "Sales_LH"; nbfExport("ipynb"); });
  await page().getByText("Saved Sales to C:/Users/me/Downloads/Sales.ipynb").waitFor();
  assert.deepStrictEqual(sent("notebook_export").map((p) => p.lakehouse_ref), ["Sales_LH"]);
});

test("Share > Export opens the formats under the Share button", { skip }, async () => {
  const share = page().locator('[data-menu-key="ribbon-Share"]');
  await share.click();
  await page().locator("#menu").getByRole("menuitem", { name: /^Export/ }).click();
  const formats = page().locator("#menu").getByRole("menuitem", { name: "Jupyter notebook (.ipynb)", exact: true });
  await formats.waitFor();
  assert.strictEqual(await share.getAttribute("aria-expanded"), "true");
  const s = await share.boundingBox();
  const m = await page().locator("#menu").boundingBox();
  assert.ok(Math.abs(m.y - (s.y + s.height + 4)) <= 1, `menu top ${m.y}, Share bottom ${s.y + s.height}`);
  await page().keyboard.press("Escape");
});

test("the command bar offers the exports on a notebook, and not on another page", { skip }, async () => {
  const offered = async () => {
    await page().evaluate(() => openPalette("export notebook as"));
    const texts = await page().locator("#palette-list [role=option]").allInnerTexts();
    await page().keyboard.press("Escape");
    await page().locator("#palette").waitFor({ state: "detached" });
    return texts.map((t) => t.trim());
  };
  const onNotebook = await offered();
  assert.ok(onNotebook.includes("Export notebook as Web page (.html)"), onNotebook.join(" | "));
  await page().evaluate(() => go("home"));
  const elsewhere = await offered();
  assert.ok(!elsewhere.some((t) => t.startsWith("Export notebook as")), elsewhere.join(" | "));
});

test("the import preview shows each notebook's folder in the file; one import names the notebook", { skip }, async () => {
  await pick();
  const d = page().getByRole("dialog", { name: /Import Fabric or Databricks notebooks/ });
  await d.getByText("Databricks archive: 1 new notebook will be created.").waitFor();
  const row = await d.locator(".nbf-preview tbody tr").first().evaluate((tr) => [...tr.cells].map((td) => td.textContent));
  assert.deepStrictEqual(row, ["Sales", "Shared/Reports", "2 cells", "Python"]);
  await page().evaluate(() => { window.__opened = []; window.__openNotebook = openNotebook; window.openNotebook = (n) => window.__opened.push(n); });
  await d.getByRole("button", { name: "Import" }).click();
  await page().waitForFunction(() => window.__opened.length > 0);
  assert.strictEqual(await page().locator("#toast").textContent(), "Imported Sales");
  assert.deepStrictEqual(await page().evaluate(() => { window.openNotebook = window.__openNotebook; return window.__opened; }), ["Sales"]);
});

test("Import is held while importing, and given back when the import fails", { skip }, async () => {
  let release;
  db.hold = new Promise((r) => { release = r; });
  db.importFails = true;
  await pick();
  const d = page().getByRole("dialog", { name: /Import Fabric or Databricks notebooks/ });
  await d.getByText("1 new notebook will be created.", { exact: false }).waitFor();
  const go = d.getByRole("button", { name: "Import" });
  await go.click();
  assert.ok(await go.isDisabled(), "held while the import runs");
  release();
  await page().getByText("The notebooks folder is read-only.", { exact: false }).first().waitFor();
  await page().waitForFunction(() => {
    const b = [...document.querySelectorAll(".dialog button")].find((x) => x.textContent.trim() === "Import");
    return b && !b.disabled;
  });
  assert.ok(!(await go.isDisabled()), "given back after the failure");
  await page().evaluate(() => closeDialog());
});

test("a file of exactly 64 MB is read, not refused", { skip }, async () => {
  await pick("big.ipynb", 64 * 1024 * 1024);
  const d = page().getByRole("dialog", { name: /Import Fabric or Databricks notebooks/ });
  await d.getByText("1 new notebook will be created.", { exact: false }).waitFor({ timeout: 60000 });
  assert.strictEqual(await d.getByText("The file is larger than 64 MB", { exact: false }).count(), 0);
  await page().evaluate(() => closeDialog());
});
