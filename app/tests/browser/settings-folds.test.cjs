// WR-549: Settings > General keeps what most people change open and folds the rest to one line each.
// Folded groups aren't drawn, each remembers being opened, and a group holding a setting IT's policy sets
// says so on its folded line. Runs the real engine with a policy file (see harness.cjs for how to run it).
const { test, after } = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
after(async () => { await app?.close(); });

const FOLDS = ["Layout", "Living Experience", "Editor", "Notifications", "Advanced"];

async function open(storage = {}) {
  await app?.close();
  const programData = fs.mkdtempSync(path.join(os.tmpdir(), "fd-policy-"));
  fs.mkdirSync(path.join(programData, "FabricDesktop"));
  fs.writeFileSync(path.join(programData, "FabricDesktop", "policy.json"), JSON.stringify({ sql_page_rows: 2000 }));
  process.env.ProgramData = programData;
  try {
    app = await openApp({ engine: ["app_settings", "save_app_settings"], storage });
  } finally {
    delete process.env.ProgramData;
  }
  await app.page.evaluate(() => { state.settingsTab = "general"; go("settings"); });
  await app.page.waitForSelector(".page.settings section.advanced");
  return app.page;
}
const toggle = (p, name) => p.locator(".page.settings button.fold-toggle", { hasText: name }).first();

test("the rarely changed groups start folded, with nothing inside them drawn", { skip }, async () => {
  const p = await open();
  for (const name of FOLDS) {
    assert.strictEqual(await toggle(p, name).getAttribute("aria-expanded"), "false", name);
    const body = p.locator(".page.settings section.foldable", { has: toggle(p, name) }).locator("> .fold-body");
    assert.ok(!(await body.isVisible()), `${name} is folded`);
  }
  // Each group's title is still a heading, with its button inside it, so Narrator's heading list finds it.
  for (const name of FOLDS) assert.ok(await p.getByRole("heading", { level: 2, name: new RegExp(`^${name}`) }).isVisible(), `${name} heading`);
  for (const label of ["Stable", "Preview"]) assert.ok(await p.getByRole("radio", { name: new RegExp(`^${label}`) }).isVisible(), label);
  assert.ok(await p.getByRole("button", { name: "Check for updates" }).isVisible());
  assert.ok(!(await p.getByRole("button", { name: "What's new in this build" }).isVisible()), "in More update options");
  assert.ok(!(await p.getByRole("button", { name: "Preview effects" }).isVisible()), "in Living Experience");
  assert.ok(!(await p.getByRole("button", { name: "Keyboard shortcuts" }).count()), "in More help");
  assert.deepStrictEqual(app.errors, []);
});

test("an opened group stays open on the next visit", { skip }, async () => {
  const p = await open();
  await toggle(p, "Editor").click();
  assert.ok(await p.getByRole("combobox", { name: "Font size" }).isVisible());
  assert.strictEqual(await p.evaluate(() => localStorage.getItem("fd.fold.settings.editor")), "0");
  await p.evaluate(() => { go("home"); go("settings"); });
  await p.waitForSelector(".page.settings section.advanced");
  assert.strictEqual(await toggle(p, "Editor").getAttribute("aria-expanded"), "true");
  assert.ok(await p.getByRole("combobox", { name: "Font size" }).isVisible());
  await toggle(p, "Editor").click();
  assert.strictEqual(await p.evaluate(() => localStorage.getItem("fd.fold.settings.editor")), "1");
});

test("a folded group holding a policy-set value says so on its line, and the others don't", { skip }, async () => {
  const p = await open();
  const head = (name) => p.locator(".page.settings section.foldable > .fold-head").filter({ has: p.locator("h2", { hasText: new RegExp(`^${name}$`) }) });
  assert.match(await head("Advanced").textContent(), /Your organization sets some of these/);
  // The note sits beside the heading and describes the fold button, so the heading stays "Advanced".
  const noteId = await toggle(p, "Advanced").getAttribute("aria-describedby");
  assert.strictEqual(await p.locator(`#${noteId}`).textContent(), "Your organization sets some of these");
  assert.strictEqual((await head("Advanced").locator("h2").textContent()).trim(), "Advanced");
  assert.doesNotMatch(await head("Editor").textContent(), /Your organization sets/);
  assert.doesNotMatch(await head("Layout").textContent(), /Your organization sets/);
});

test("More help lists Keyboard shortcuts, Save support bundle and Guide for IT admins", { skip }, async () => {
  const p = await open();
  await p.getByRole("button", { name: "More help", exact: true }).click();
  const items = await p.locator("#menu [role=menuitem]").allTextContents();
  assert.deepStrictEqual(items.map((t) => t.trim()), ["Keyboard shortcuts", "Save support bundle", "Guide for IT admins"]);
  await p.keyboard.press("Escape");
});
