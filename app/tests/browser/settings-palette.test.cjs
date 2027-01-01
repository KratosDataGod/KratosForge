// The command bar finds Settings' buttons by name (WR-519; see harness.cjs for how to run it): Ctrl+K, a few
// words a person would type, Enter. Each command does what its button on Settings does: the same dialog opens
// (with its own confirms inside), the same file opens, or the same tab. All of it by keyboard alone.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, SETTINGS_FOLDS_OPEN } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    storage: SETTINGS_FOLDS_OPEN,
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings", "support_bundle_preview"],
    mocks: {
      readiness_check: () => [],
      environment: () => ({ python: "Python 3 (test)", user: "dev@contoso.com", tenant: "t1" }),
      meta_alerts: () => ({ set: false }),
      organization_status: () => ({ fixed: false, guest: false, current: null, home_domain: "contoso.com", recent: [] }),
      local_writes: () => ({ files: 0, bytes: 0, tpch: [] }),
      local_writes_reveal: () => ({ shown: "C:\\Users\\me\\AppData\\Local\\FabricDesktop\\local-writes" }),
      engine_profiles: () => ({ active: "default", profiles: [{ id: "default", name: "This PC and Fabric", kind: "fabric", active: true, problems: [],
        connections: [{ id: "fabric", platform: "fabric", label: "", key: "", host: "", account: "", method: "app-sign-in", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "" }] }],
        databricks_cli: { path: "", found: false, profiles: [] }, snowflake_cli: { path: "", found: false, default: null, connections: [] } }),
    },
  });
  await page().waitForSelector("#rail-main .rail-item");
  await page().evaluate(async () => {
    await loadSettings();
    state.user = "dev@contoso.com";
    // The shell's update check, as when the update server can't be reached: the dialog says so.
    const invoke = window.__TAURI__.core.invoke;
    window.__TAURI__.core.invoke = async (cmd, args) => { if (cmd === "check_for_update") throw "The update server didn't answer."; return invoke(cmd, args); };
  });
  app.errors.length = 0;
});

after(async () => { await app?.close(); });

// Ctrl+K from the page, the words typed, and the first result: what Enter would run.
async function find(words) {
  await page().evaluate(() => { closeDialog(); document.getElementById("palette")?.remove(); go("home"); });
  await page().locator("#view h1").first().waitFor();
  await page().locator("body").focus();
  await page().keyboard.press("Control+k");
  await page().keyboard.type(words);
  await page().waitForTimeout(150);
  return page().locator("#palette .palette-item").first().innerText();
}
const dialogName = async () => {
  await page().locator("#dialog-root .dialog").waitFor();
  return page().getByRole("dialog").getAttribute("aria-label")
    || page().evaluate(() => document.getElementById(document.querySelector("#dialog-root [role=dialog]").getAttribute("aria-labelledby"))?.textContent);
};
async function closeIt() {
  await page().keyboard.press("Escape");
  await page().locator("#dialog-root .dialog").waitFor({ state: "detached" });
}
// The dialog the same-named button on Settings > General opens, by keyboard.
async function buttonOpens(name) {
  await page().evaluate(() => { state.settingsTab = "general"; go("settings"); });
  // Keyboard shortcuts, Save support bundle and Guide for IT admins are in Help and about's More help menu.
  if (["Keyboard shortcuts", "Save support bundle", "Guide for IT admins"].includes(name)) {
    await page().locator("#view").getByRole("button", { name: "More help", exact: true }).focus();
    await page().keyboard.press("Enter");
    await page().locator("#menu").getByRole("menuitem", { name, exact: true }).focus();
  } else await page().locator("#view").getByRole("button", { name, exact: true }).focus();
  await page().keyboard.press("Enter");
  const shown = await dialogName();
  await closeIt();
  return shown;
}

const DIALOGS = [
  ["support bundle", "Save support bundle", "Save support bundle", "Save support bundle"],
  ["check for updates", "Check for updates", "Check for updates", "Check for updates"],
  ["incident alerts", "Set up incident alerts", "Incident alerts", "Set up"],
  ["switch organization", "Switch organization", "Switch organization", "Switch organization"],
  ["motion effects", "Preview motion effects", "Living Experience", "Preview effects"],
];
for (const [words, label, dialog, button] of DIALOGS) {
  test(`Ctrl+K "${words}" finds ${label}, and Enter opens the dialog its button opens`, { skip }, async () => {
    assert.match(await find(words), new RegExp(`^${label}`));
    await page().keyboard.press("Enter");
    assert.match(await dialogName(), new RegExp(`^${dialog}`));
    // Focus is in the dialog, as from the button, so the rest is by keyboard too.
    assert.ok(await page().evaluate(() => document.getElementById("dialog-root").contains(document.activeElement)), "focus isn't in the dialog");
    await closeIt();
    assert.match(await buttonOpens(button), new RegExp(`^${dialog}`));
    assert.deepStrictEqual(app.errors, []);
  });
}

test("Guide for IT admins opens the permissions guide, as its button does", { skip }, async () => {
  assert.match(await find("it admin"), /^Guide for IT admins/);
  await page().evaluate(() => { window.__fdShellCalls.length = 0; });
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => window.__fdShellCalls.some((c) => c.cmd === "open_doc"));
  assert.deepStrictEqual(await page().evaluate(() => window.__fdShellCalls.filter((c) => c.cmd === "open_doc").map((c) => c.args)), [{ page: "permissions.md" }]);
});

test("the folder of local writes opens in File Explorer, as Open folder does", { skip }, async () => {
  assert.match(await find("local writes"), /^Open the folder of local writes/);
  app.calls.length = 0;
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.getElementById("toast").textContent.startsWith("Opened"));
  assert.deepStrictEqual(app.calls.filter((c) => c.method === "local_writes_reveal").map((c) => c.params), [{}]);
});

test("Open Settings: Connections and Open Settings: Environment open their tab, selected", { skip }, async () => {
  for (const [words, label, tab] of [["settings connections", "Open Settings: Connections", "Connections"], ["settings environment", "Open Settings: Environment", "Environment"]]) {
    assert.match(await find(words), new RegExp(`^${label}`));
    await page().keyboard.press("Enter");
    const selected = page().locator('.page.settings [role="tab"][aria-selected="true"]');
    await selected.waitFor();
    assert.match(await selected.textContent(), new RegExp(`^${tab}`));
  }
  assert.deepStrictEqual(app.errors, []);
});

test("with preview features hidden, the Preview-only commands aren't offered; signed out, Switch organization isn't", { skip }, async () => {
  const labels = () => page().evaluate(() => paletteItems("").map((i) => i.label));
  await page().evaluate(() => { state.settings.show_preview.value = false; });
  try {
    const off = await labels();
    for (const l of ["Open Settings: Connections", "Open Settings: Environment", "Switch organization"]) assert.ok(!off.includes(l), `${l} is offered`);
    assert.ok(off.includes("Save support bundle"));
  } finally { await page().evaluate(() => { state.settings.show_preview.value = true; }); }
  await page().evaluate(() => { state.user = null; });
  try { assert.ok(!(await labels()).includes("Switch organization")); } finally { await page().evaluate(() => { state.user = "dev@contoso.com"; }); }
});
