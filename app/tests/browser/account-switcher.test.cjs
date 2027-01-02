// WR-1373: the account switcher (Preview) in app/ui/settings.js, app.js, meta.js and schedules.js (see harness.cjs
// for how to run it). The account menu lists the saved accounts and says which one KratosForge works in; Switch to
// sends account_switch with that account's id and signs in again; an answer to a
// call made for the last account is never drawn; the app bar shows the organization and account as text; a danger
// or typed-name confirm says which organization it acts in; a schedule that needs an account says so and Choose
// account sends set_pc_schedule_account. axe finds nothing serious in the menu or the confirm.
// Mocks follow accounts_service.py (accounts_list, account_switch) and service.sign_in.
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, startupReads, axeFindings } = require("./harness.cjs");
// axe covers dialogs: meta.js:confirmDialog

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;
const A = { id: "aaaaaaaa-0000-0000-0000-000000000001.cccccccc-0000-0000-0000-000000000003", username: "chris@contoso.com", tenant: "cccccccc-0000-0000-0000-000000000003", organization: "Contoso" };
const B = { id: "bbbbbbbb-0000-0000-0000-000000000002.dddddddd-0000-0000-0000-000000000004", username: "chris@fabrikam.com", tenant: "dddddddd-0000-0000-0000-000000000004", organization: "Fabrikam" };
let chosen = A.id;
let slow = null;  // a promise the next list_workspaces waits on
const listing = () => ({ account: chosen, accounts: [A, B].map((a) => ({ ...a, active: a.id === chosen })), fixed_organization: false });
const mocks = {
  readiness_check: () => [],
  accounts_list: listing,
  account_switch: (p) => { chosen = p.account; return listing(); },
  sign_in: () => { const a = chosen === A.id ? A : B; return { user: a.username, tenant: a.tenant, guest: false, organization: "" }; },
  list_workspaces: async () => { if (slow) await slow; return [{ id: "w1", displayName: chosen === A.id ? "Contoso sales" : "Fabrikam ops" }]; },
  set_pc_schedule_account: (p) => ({ id: p.schedule_id, account: p.account }),
};

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["app_settings"], mocks });
  await startupReads(app);
});
after(async () => { if (app) await app.close(); });

beforeEach(async () => {
  if (skip) return;
  chosen = A.id;
  slow = null;
  await page().evaluate((me) => {
    closeMenu(); closeDialog();
    Object.assign(state, { user: me, tenant: "cccccccc-0000-0000-0000-000000000003", accounts: undefined });
    state.settings.show_preview = { value: true, source: "default" };
    go("home");
  }, A.username);
  await page().waitForSelector("#account-org");
});

const sent = (from, method) => app.calls.slice(from).filter((c) => c.method === method);

test("the app bar names the organization and account as text", { skip }, async () => {
  assert.strictEqual(await page().textContent("#account-org"), "Contoso · chris@contoso.com");
});

test("the menu lists the other account and Switch to sends its id, then signs in again", { skip }, async () => {
  const from = app.calls.length;
  await page().click("#account");
  const menu = page().locator("#menu");
  await menu.getByText("Working in Contoso as chris@contoso.com").waitFor();
  assert.ok(await menu.getByRole("menuitem", { name: "Add account" }).isVisible());
  assert.ok(await menu.getByRole("menuitem", { name: "Sign out of this account" }).isVisible());
  assert.deepStrictEqual(await axeFindings(page(), "#menu"), []);
  await menu.getByRole("menuitem", { name: "Switch to chris@fabrikam.com (Fabrikam)" }).click();
  await page().waitForFunction(() => document.getElementById("account-org")?.textContent === "Fabrikam · chris@fabrikam.com");
  assert.deepStrictEqual(sent(from, "account_switch").map((c) => c.params), [{ account: B.id }]);
  assert.ok(app.calls.slice(from).some((c) => c.method === "sign_in"));
});

test("an answer for the last account is dropped after a switch", { skip }, async () => {
  let release;
  slow = new Promise((r) => { release = r; });
  const got = page().evaluate(() => Promise.race([rpc("list_workspaces").then((r) => r[0].displayName),
    new Promise((r) => setTimeout(() => r("dropped"), 3000))]));
  await page().evaluate(() => { accountEpoch++; });
  release();
  assert.strictEqual(await got, "dropped");
});

test("a danger confirm says which organization it acts in", { skip }, async () => {
  const answer = page().evaluate(() => confirmDialog("Vacuum sales?", "Deletes old files.", "Vacuum", { danger: true, typeToConfirm: "sales" }));
  const dialog = page().locator("#dialog-root .dialog");
  await dialog.getByText("Contoso · chris@contoso.com").waitFor();
  assert.deepStrictEqual(await axeFindings(page(), "#dialog-root .dialog"), []);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  assert.strictEqual(await answer, false);
});

test("a schedule that needs an account says so, and Choose account sends the one picked", { skip }, async () => {
  await page().evaluate(() => loadAccounts());
  const from = app.calls.length;
  await page().evaluate(() => {
    const row = runsAsNote({ id: "s1", needs_account: true }, () => { window.__changed = true; });
    row.id = "runs-as"; document.body.append(row);
  });
  await page().getByText("Needs an account: it doesn't run until you choose one.").waitFor();
  const opener = page().getByRole("button", { name: "Choose the account this schedule runs as" });
  assert.strictEqual(await opener.getAttribute("aria-haspopup"), "menu");
  await opener.click();
  await page().locator("#menu").getByRole("menuitem", { name: "chris@fabrikam.com (Fabrikam)" }).click();
  await page().waitForFunction(() => window.__changed === true);
  assert.deepStrictEqual(sent(from, "set_pc_schedule_account").map((c) => c.params), [{ schedule_id: "s1", account: B.id }]);
  await page().evaluate(() => document.getElementById("runs-as").remove());
});

test("with Preview off there is no switcher and no organization line", { skip }, async () => {
  await page().evaluate(() => { state.settings.show_preview = { value: false, source: "user" }; state.accounts = undefined; closeMenu(); go("home"); });
  await page().waitForFunction(() => !document.getElementById("account-org"));
  await page().click("#account");
  const menu = page().locator("#menu");
  await menu.getByText("Signed in as chris@contoso.com").waitFor();
  assert.strictEqual(await menu.getByRole("menuitem", { name: /Switch to/ }).count(), 0);
  assert.ok(await menu.getByRole("menuitem", { name: "Sign out", exact: true }).isVisible());
  await page().evaluate(() => closeMenu());
});

test("if the Fabric view can't forget the last account it stays closed and says so", { skip }, async () => {
  await page().evaluate(() => {
    const invoke = window.__TAURI__.core.invoke;
    window.__restoreInvoke = () => { window.__TAURI__.core.invoke = invoke; };
    window.__TAURI__.core.invoke = async (cmd, args) => {
      if (cmd === "fabric_view_sign_out") throw new Error("WebView2 cookie store busy");
      return invoke(cmd, args);
    };
    window.__fdShellCalls.length = 0;
  });
  const epoch = await page().evaluate(() => accountEpoch);
  await page().evaluate((b) => switchAccount(b), B);
  await page().waitForFunction(() => document.getElementById("toast")?.textContent.includes("couldn't forget the last account's sign-in"));
  const shell = await page().evaluate(() => window.__fdShellCalls.map((c) => c.cmd));
  assert.ok(shell.includes("fabric_view_hide"), "the Fabric view is closed");
  assert.ok(!(await page().textContent("#toast")).includes("Now working"));
  assert.ok((await page().evaluate(() => accountEpoch)) >= epoch + 2, "the epoch goes up before the switch is sent and after it");
  await page().evaluate(() => window.__restoreInvoke());
});
