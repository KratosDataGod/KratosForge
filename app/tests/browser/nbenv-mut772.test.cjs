// Notebook environments (nbenv.js): "Shared with" names the other notebooks using the environment,
// and isn't shown when only this notebook uses it; and an install that is still running when the
// dialog is closed doesn't open the dialog again when its check comes back. The engine's replies are
// mocked, and the install check is held back until the dialog is closed.
// Mutation batch 772 (docs/quality/mutation/batch-772.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const NB = "Daily sales";

const db = { notebooks: [], hold: null, asked: null };
let app;
const page = () => app.page;
const dialog = (name) => page().getByRole("dialog", { name });

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    notebook_environments: () => ({ process: true, allowed: true, source: "", current: "Data science",
      environments: [{ name: "Data science", packages: [], installed: [], notebooks: db.notebooks }] }),
    environment_install: (p) => ({ id: "j1", environment: p.name, packages: p.packages, remove: false, state: "running", log: "" }),
    environment_job: async () => {
      db.asked?.();
      if (db.hold) await db.hold;
      return { id: "j1", environment: "Data science", packages: ["rich"], remove: false, state: "done", log: "Successfully installed rich" };
    },
  } });
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  Object.assign(db, { hold: null, asked: null });
  await page().evaluate(() => { closeDialog(); closeDialog(); });
  app.calls.length = 0;
  app.errors.length = 0;
});

const open = () => page().evaluate((name) => environmentDialog({ name }), NB);

test("Shared with names the other notebooks, and only when there are any", { skip }, async () => {
  db.notebooks = [NB];
  await open();
  const d = dialog("Notebook environment");
  await d.getByText("No packages yet.").waitFor();
  assert.strictEqual(await d.getByText(/^Shared with/).count(), 0, "only this notebook uses it");
  await page().evaluate(() => closeDialog());
  db.notebooks = [NB, "Weekly sales"];
  await open();
  await dialog("Notebook environment").getByText(/^Shared with/).waitFor();
  assert.strictEqual(await dialog("Notebook environment").getByText(/^Shared with/).innerText(), "Shared with Weekly sales.");
  await page().evaluate(() => closeDialog());
  db.notebooks = [NB, "Weekly sales", "Forecast"];
  await open();
  assert.strictEqual(await dialog("Notebook environment").getByText(/^Shared with/).innerText(), "Shared with Weekly sales, Forecast.");
  assert.deepStrictEqual(app.errors, []);
});

test("an install still running when the dialog is closed doesn't open it again", { skip }, async () => {
  db.notebooks = [NB];
  let letGo;
  db.hold = new Promise((r) => { letGo = r; });
  const checked = new Promise((r) => { db.asked = r; });
  await open();
  const box = dialog("Notebook environment").getByRole("textbox", { name: "Packages to install" });
  await box.fill("rich");
  await box.press("Enter");
  await dialog("Install into Data science?").getByRole("button", { name: "Install" }).click();
  await dialog("Notebook environment").getByText("Installing...").waitFor();
  // The check goes out a second later; close the dialog while it is out.
  await checked;
  await dialog("Notebook environment").getByRole("button", { name: "Close", exact: true }).last().click();
  await dialog("Notebook environment").waitFor({ state: "detached" });
  letGo();
  // One more call there and back, then two frames, so the page has used the answer.
  await page().evaluate(async () => {
    await rpc("notebook_environments", { notebook: "x" });
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  });
  assert.strictEqual(await dialog("Notebook environment").count(), 0);
  assert.deepStrictEqual(app.errors, []);
});
