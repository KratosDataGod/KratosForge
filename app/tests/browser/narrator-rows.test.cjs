// Rows of the Narrator checklist (EA-030, PB-063) checked from Chromium's accessibility tree, which is what a
// screen reader is given (see harness.cjs for how to run it). Each test names its row. A row passes when the
// focused node has the role, name and states the row expects, focus lands where the row says, and the words the
// row expects reach a live region once. What Narrator then says aloud is still Chris's pass on Windows
// (/mnt/project-files/ux/narrator-check-10min.md); the window, rail, page headings, tabs and dialogs 3.1 and 3.5
// are in narrator-tree.test.cjs.
//
// What counts as "said": new words in the window's polite region (#announce, motion.js announce), new words in the
// toast while it is already showing, or an alert as it appears (as in live-announcements.test.cjs).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;

const HOST = "https://adb-1234567890123456.7.azuredatabricks.net";
const conn = (x) => ({ label: "", key: "", host: "", account: "", method: "", cli: "", warehouse_id: "", cluster_id: "", catalog: "", schema: "", ...x });
const PROFILES = () => ({
  active: "default",
  profiles: [
    { id: "default", name: "This PC and Fabric", kind: "fabric", active: true, problems: [],
      connections: [conn({ id: "fabric", platform: "fabric", method: "app-sign-in" })] },
    { id: "team", name: "Team", kind: "databricks", active: false, problems: [], connections: [
      conn({ id: "dev", platform: "databricks", key: "profile:team:dev", host: HOST, method: "cli-profile", cli: "dev" }),
      conn({ id: "analytics", platform: "snowflake", account: "contoso-xy12345", method: "keypair", role: "ANALYST", warehouse_id: "ANALYTICS_WH", catalog: "SALES_DB" })] }],
  databricks_cli: { path: "", found: false, profiles: [] },
  snowflake_cli: { path: "", found: false, default: null, connections: [] },
});
const DBX_WARN = { schema: "connection-check@1", platform: "databricks", ok: false, signed_in: true, identity: "dev@contoso.com",
  scope: "workspace adb-1234567890123456.7.azuredatabricks.net", can: ["See 3 SQL warehouses."],
  problems: [{ field: "warehouse", reason: "You can't use the SQL warehouse Shared Serverless.", fix: "Ask a workspace admin for CAN USE on it.", code: "HTTP 403" },
    { field: "catalogs", reason: "Catalog finance is listed, but you can't read it.", fix: "Ask the catalog's owner for USE CATALOG on finance.", code: "" }],
  native: { host: HOST, metastore: "uc-westeurope", suggested: {} } };

const part = (value) => ({ schema: "databricks-catalog@1", where: "workspace", host: HOST, started: false, ok: true, signed_in: true, value, truncated: false, note: "" });
function catalog(p) {
  if (p.kind === "catalogs") return part([{ name: "main", kind: "catalog", where: "workspace" }, { name: "system", kind: "catalog", where: "workspace" }]);
  if (p.kind === "schemas") return part([{ name: "default", where: "workspace" }, { name: "sales", where: "workspace" }]);
  return part([]);
}

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings", "parity_matrix", "start_cell", "poll_cell", "interrupt_cell", "kernel_variables",
      "list_notebooks", "open_notebook", "save_notebook", "rename_notebook", "notebook_places", "notebook_listing", "notebook_search",
      "notebook_delete_check", "notebook_delete", "notebook_deleted", "pc_schedules_for", "compute_check"],
    mocks: {
      readiness_check: () => [],
      environment: () => ({ python: "Python 3 (test)", user: "dev@contoso.com", tenant: "t1" }),
      engine_profiles: PROFILES,
      connection_check: (p) => { if (p.connection === "profile:team:dev") return DBX_WARN; throw new Error("Pick a connection from the list."); },
      engine_connections: () => ({ connections: [{ key: "cli:dev", label: "dev (Databricks CLI)", source: "cli", host: HOST, warehouse_id: "",
        cluster_id: "", catalog: "", schema: "", remote_compute: "ask" }] }),
      databricks_sync_pairs: () => ({ pairs: [] }),
      databricks_catalog: catalog,
      snowflake_objects: () => ({ ok: true, schema: "snowflake-objects@1", role: "ANALYST", items: [{ name: "SALES_DB" }, { name: "FIN_DB" }], next: "", limit: 200 }),
    },
  });
  await page().waitForSelector("#rail-main .rail-item");
  await page().evaluate(() => loadSettings());
  await page().evaluate(() => {
    window.__said = [];
    const toast = document.getElementById("toast");
    let toastShown = !toast.hidden;
    new MutationObserver((list) => {
      for (const m of list) {
        const el = m.target.nodeType === 1 ? m.target : m.target.parentElement;
        if (el?.closest("#announce")) {
          const text = document.getElementById("announce").textContent;
          if (text && window.__said.at(-1) !== text) window.__said.push(text);
        }
      }
      if (!toast.hidden && toastShown && list.some((m) => toast.contains(m.target) && m.type !== "attributes")) window.__said.push(toast.textContent);
      if (!toast.hidden && !toastShown && toast.getAttribute("role") === "alert") window.__said.push(toast.textContent);
      toastShown = !toast.hidden;
    }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["hidden"] });
  });
  app.errors.length = 0;
});

after(async () => { await app?.close(); });

const said = () => page().evaluate(() => window.__said);
const hush = () => page().evaluate(() => { window.__said = []; });
// Waits until something said matches the pattern, then a little longer, and gives every match.
async function heard(pattern, settle = 600) {
  await page().waitForFunction((src) => window.__said.some((s) => new RegExp(src).test(s)), pattern.source, { timeout: 30000 })
    .catch(async () => assert.fail(`not said: ${pattern}; said: ${JSON.stringify(await said())}`));
  await page().waitForTimeout(settle);
  return (await said()).filter((s) => pattern.test(s));
}

// The accessibility tree as a screen reader gets it: the focused node, or the first node with a role.
const STATES = ["focused", "expanded", "pressed", "selected", "checked", "disabled", "readonly", "modal"];
async function axNodes() {
  const cdp = await page().context().newCDPSession(page());
  try { return (await cdp.send("Accessibility.getFullAXTree")).nodes.filter((n) => !n.ignored); } finally { await cdp.detach(); }
}
function shape(n) {
  if (!n) return null;
  const out = { role: n.role?.value, name: n.name?.value ?? "" };
  if (n.description?.value) out.description = n.description.value;
  // A state that is off is left out where a screen reader says nothing for it (not read-only, not disabled).
  for (const p of n.properties || []) if (STATES.includes(p.name) && !(["readonly", "disabled", "modal"].includes(p.name) && !p.value.value)) out[p.name] = p.value.value;
  return out;
}
async function focused() {
  const nodes = await axNodes();
  // The window itself counts as focused too; the control is the one inside it.
  return shape(nodes.filter((n) => n.role?.value !== "RootWebArea" && (n.properties || []).some((p) => p.name === "focused" && p.value.value)).at(-1));
}
async function first(role, name = null) {
  const nodes = await axNodes();
  return shape(nodes.find((n) => n.role?.value === role && (name === null || n.name?.value === name)));
}
// Tab until the focused node matches, at most `max` times, and give each stop on the way.
async function tabTo(match, max = 40) {
  const seen = [];
  for (let i = 0; i < max; i++) {
    await page().keyboard.press("Tab");
    const at = await focused();
    seen.push(at && `${at.name} (${at.role})`);
    if (at && match(at)) return { at, seen };
  }
  assert.fail(`Tab never reached it: ${seen.join(" > ")}`);
}
const fkey = () => page().evaluate(() => document.activeElement?.dataset?.fkey || document.activeElement?.getAttribute("aria-label") || null);

// ---------- 2.3.5: the Databricks catalog tree ----------

test("2.3.5 Enter on a catalog reads \"main, button, expanded\", focus stays on it, and Tab goes on to its schemas", { skip }, async () => {
  await page().evaluate(() => { dbxLastView = "databricks_catalog"; Object.assign(ucState, { conns: null, open: {}, lists: {}, pick: null, detail: null, notice: null }); go("workspaces"); });
  await page().locator('.subtabs [role="tab"]', { hasText: "Databricks" }).click();
  await page().locator(".uc-tree .uc-node-btn").first().waitFor({ timeout: 10000 });
  await page().locator('.uc-tree [data-fkey="c:main"]').focus();
  assert.deepStrictEqual(await focused(), { role: "button", name: "main", focused: true, expanded: false });
  await page().keyboard.press("Enter");
  await page().locator('.uc-tree [data-fkey="s:main/default"]').waitFor();
  assert.deepStrictEqual(await focused(), { role: "button", name: "main", focused: true, expanded: true });
  assert.strictEqual(await fkey(), "c:main");
  await page().keyboard.press("Tab");
  assert.deepStrictEqual(await focused(), { role: "button", name: "default", focused: true, expanded: false });
  assert.deepStrictEqual(app.errors, []);
});

test("2.3.5, the same tree on Snowflake: a database reads \"SALES_DB, button\", collapsed then expanded, with no triangle in its name", { skip }, async () => {
  await page().evaluate(() => { sfState.conns = null; Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null, notice: null, filter: "" }); go("snowflake_objects"); });
  const db = page().locator(".sf-tree .sf-node-btn", { hasText: "SALES_DB" });
  await db.waitFor({ timeout: 10000 });
  await db.focus();
  assert.deepStrictEqual(await focused(), { role: "button", name: "SALES_DB", focused: true, expanded: false });
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.querySelector(".sf-tree .sf-node-btn")?.getAttribute("aria-expanded") === "true");
  assert.deepStrictEqual(await focused(), { role: "button", name: "SALES_DB", focused: true, expanded: true });
  assert.deepStrictEqual(app.errors, []);
});

// ---------- 2.11.4: Settings > Connections > Check ----------

test("2.11.4 Check reads \"Check dev, button\", the result is said once, and focus stays on that Check", { skip }, async () => {
  await page().evaluate(() => { go("home"); state.user = "dev@contoso.com"; Object.assign(cx, { checks: {}, running: {}, shown: "" });
    state.settingsTab = "connections"; go("settings"); });
  await page().locator(".cx-check-list").waitFor({ timeout: 10000 });
  await page().locator('.cx-check-list [data-fkey="check:profile:team:dev"]').focus();
  assert.deepStrictEqual(await focused(), { role: "button", name: "Check dev", focused: true });
  await hush();
  await page().keyboard.press("Enter");
  await page().locator(".cx-result h2", { hasText: "Check: dev" }).waitFor();
  const result = await heard(/^Ready, with problems\. Signed in, but two things this connection names can't be used\.$/);
  assert.strictEqual(result.length, 1, `said ${result.length} times: ${JSON.stringify(await said())}`);
  // Said once: the drawn result is not a live region too, or a screen reader that reads new regions would say it twice.
  assert.strictEqual(await page().locator(".cx-result [role=status], .cx-result [aria-live]").count(), 0);
  assert.deepStrictEqual(await focused(), { role: "button", name: "Check dev", focused: true });
  assert.strictEqual(await fkey(), "check:profile:team:dev");
  assert.deepStrictEqual(app.errors, []);
});

// ---------- 2.11.5: Settings > Platform parity cells ----------

test("2.11.5 a parity cell reads its area, level and status as a pressed toggle, keeps focus, and says where the evidence went", { skip }, async () => {
  await page().evaluate(() => { go("home"); Object.assign(parityView, { platform: "fabric", mode: "levels", sel: null });
    state.settingsTab = "parity"; go("settings"); });
  const cell = page().locator(".parity-matrix button.parity-cell").first();
  await cell.waitFor({ timeout: 15000 });
  const label = await cell.getAttribute("aria-label");
  const [where] = label.split(":");
  assert.match(label, /^[^,]+, [^:]+: (Verified|Partial|Gap|Not assessed|.+)$/);
  await cell.focus();
  assert.deepStrictEqual(await focused(), { role: "button", name: label, focused: true, pressed: "false" });
  await hush();
  await page().keyboard.press("Enter");
  const evidence = await heard(new RegExp(`^The evidence for ${where.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}, is open below the matrix\\.$`));
  assert.strictEqual(evidence.length, 1, `said ${evidence.length} times`);
  assert.deepStrictEqual(await focused(), { role: "button", name: label, focused: true, pressed: "true" });
  await page().keyboard.press("Enter");  // and back: pressed again it closes, and says nothing more
  assert.deepStrictEqual(await focused(), { role: "button", name: label, focused: true, pressed: "false" });
  assert.deepStrictEqual(app.errors, []);
});

// ---------- 3.2 to 3.4: dialogs opened the way the checklist opens them ----------

test("3.2 Ctrl+K, report a problem, Enter: \"Report a problem, dialog\", \"Close, button\", then \"What happened\" and \"Sent with it…\" as text boxes", { skip }, async () => {
  await page().evaluate(() => go("home"));
  await page().locator("#view h1").first().waitFor();
  await page().locator("body").focus();
  await page().keyboard.press("Control+k");
  // "report" alone lists Profile and four reports first, so the checklist types the whole name.
  await page().keyboard.type("report a problem");
  await page().waitForFunction(() => document.querySelector("#palette [role=option]")?.textContent.includes("Report a problem"));
  await page().keyboard.press("Enter");
  await page().getByRole("dialog", { name: "Report a problem" }).waitFor();
  const dialog = await first("dialog");
  assert.strictEqual(dialog.name, "Report a problem");
  assert.strictEqual(dialog.modal, true);
  assert.deepStrictEqual(await focused(), { role: "button", name: "Close", focused: true });
  const { at } = await tabTo((n) => n.role === "textbox", 6);
  assert.deepStrictEqual(at, { role: "textbox", name: "What happened", focused: true });
  await page().keyboard.press("Tab");
  const sent = await focused();
  assert.strictEqual(sent.role, "textbox");
  assert.match(sent.name, /^(Sent with it|Details you can add) /);
  assert.strictEqual(sent.readonly, true);
  await page().keyboard.press("Escape");
  await page().locator("#dialog-root .dialog").waitFor({ state: "detached" });
  assert.deepStrictEqual(app.errors, []);
});

async function allNotebooks() {
  await page().evaluate(async () => {
    await rpc("save_notebook", { name: "Narrator check", cells: [{ type: "code", source: "1+1" }] });
    nbFiles.query = "";
    go("notebooks");
  });
  await page().getByRole("button", { name: "More actions for Narrator check" }).waitFor();
}

test("3.3 More actions reads as a menu with its first item; Rename… reads \"Rename notebook, dialog\", \"Name, edit\" with the name selected; Esc renames nothing", { skip }, async () => {
  await allNotebooks();
  const more = page().getByRole("button", { name: "More actions for Narrator check" });
  await more.focus();
  const opener = await focused();
  assert.strictEqual(opener.name, "More actions for Narrator check");
  await page().keyboard.press("Enter");
  await page().locator("#menu").waitFor();
  assert.strictEqual((await first("menu"))?.role, "menu");
  const item = await focused();
  assert.strictEqual(item.role, "menuitem");
  assert.strictEqual(item.name, await page().locator("#menu [role=menuitem]").first().innerText());
  await page().locator("#menu [role=menuitem]", { hasText: "Rename…" }).focus();
  await page().keyboard.press("Enter");
  await page().getByRole("dialog", { name: "Rename notebook" }).waitFor();
  assert.strictEqual((await first("dialog")).name, "Rename notebook");
  assert.deepStrictEqual(await focused(), { role: "textbox", name: "Name", focused: true });
  const sel = await page().evaluate(() => { const a = document.activeElement; return [a.value, a.selectionStart, a.selectionEnd]; });
  assert.deepStrictEqual(sel, ["Narrator check", 0, "Narrator check".length], "the current name is selected");
  await page().keyboard.press("Escape");
  await page().locator("#dialog-root .dialog").waitFor({ state: "detached" });
  assert.ok(!app.calls.some((c) => c.method === "rename_notebook"), "nothing is renamed");
  assert.deepStrictEqual(app.errors, []);
});

test("3.4 Delete… reads \"Delete name?, dialog\" with the sentence under the title as its description, and the focused button; Cancel deletes nothing", { skip }, async () => {
  await allNotebooks();
  await page().getByRole("button", { name: "More actions for Narrator check" }).focus();
  await page().keyboard.press("Enter");
  await page().locator("#menu [role=menuitem]", { hasText: "Delete…" }).focus();
  await page().keyboard.press("Enter");
  await page().getByRole("dialog", { name: "Delete Narrator check?" }).waitFor();
  const dialog = await first("dialog");
  assert.strictEqual(dialog.name, "Delete Narrator check?");
  assert.match(dialog.description || "", /Recently deleted/, `the description is ${JSON.stringify(dialog.description)}`);
  const at = await focused();
  assert.strictEqual(at.role, "button");
  assert.ok(["Cancel", "Delete"].includes(at.name), `focus is on ${at.name}`);
  await page().getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
  await page().locator("#dialog-root .dialog").waitFor({ state: "detached" });
  assert.ok(!app.calls.some((c) => c.method === "notebook_delete"), "nothing is deleted");
  await page().getByRole("button", { name: "More actions for Narrator check" }).waitFor();
  assert.deepStrictEqual(app.errors, []);
});

// ---------- 4: messages that appear on their own ----------

test("4.1 and 4.2 a cell's end is said without focus leaving it: \"Cell 1 succeeded\", then \"Cell 2 failed\"", { skip }, async () => {
  await page().evaluate(() => {
    loadIntoState({ name: "Narrator cells", cells: [{ type: "code", cell_id: "c1", source: "1+1", meta: {} }, { type: "code", cell_id: "c2", source: "1/0", meta: {} }] });
    go("notebook");
  });
  await page().waitForSelector(".cell .cm-content");
  for (const [n, end] of [[1, "succeeded"], [2, "failed"]]) {
    await page().locator(".cell .cm-content").nth(n - 1).focus();
    await hush();
    await page().keyboard.press(n === 1 ? "Shift+Enter" : "Control+Enter");
    const out = await heard(new RegExp(`^Cell ${n} ${end}$`));
    assert.strictEqual(out.length, 1);
    // Shift+Enter moves on to the next cell, as in Jupyter; Ctrl+Enter stays. Either way focus is in a cell, never moved by the message.
    const at = await page().evaluate(() => [...document.querySelectorAll(".cell")].findIndex((c) => c.contains(document.activeElement)) + 1);
    assert.strictEqual(at, n === 1 ? 2 : 2, `focus is in cell ${at}`);
  }
  assert.deepStrictEqual(app.errors.filter((e) => !/ZeroDivision/.test(e)), []);
});

test("4.3 a toast after a quiet spell is said politely, and an error toast is an alert, said as it appears", { skip }, async () => {
  await page().evaluate(() => { document.getElementById("toast").hidden = true; });
  await hush();
  await page().evaluate(() => toast("Saved to this PC"));
  assert.deepStrictEqual(await heard(/^Saved to this PC$/), ["Saved to this PC"]);
  assert.strictEqual(await page().locator("#toast").getAttribute("role"), "status");
  await page().evaluate(() => { document.getElementById("toast").hidden = true; });
  await hush();
  await page().evaluate(() => toast("Couldn't save", true, { quiet: true }));
  assert.deepStrictEqual(await heard(/^Couldn't save$/), ["Couldn't save"]);
  assert.strictEqual(await page().locator("#toast").getAttribute("role"), "alert");
  await page().evaluate(() => { document.getElementById("toast").hidden = true; });
});
