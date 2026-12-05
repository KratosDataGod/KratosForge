// App Studio > Fabric App (WR-775): the livestream demo path against a faked engine. The engine's answers
// come from appstudio-fabric-fixtures.json, made by rayfin_project.read_project and preflight.check on the
// santa-tracker layout for each "Where it deploys" choice. Install and sign-in must never run here.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const OPEN = require("./appstudio-fabric-fixtures.json");
const FOLDER = OPEN.unknown.folder;
const ENGINE = ["app_settings", "save_app_settings", "appstudio_home", "appstudio_create", "appstudio_open", "appstudio_change",   "appstudio_undo", "appstudio_redo", "appstudio_history", "appstudio_versions", "appstudio_save_version",   "appstudio_restore_version", "appstudio_save_as", "appstudio_export", "appstudio_import", "appstudio_preview",   "appstudio_publish_check", "appstudio_connections", "appstudio_connection_save", "appstudio_connection_delete"];
let trusted = false;
let app;
const page = () => app.page;
const axe = async (where) => { if (axeSource) assert.deepStrictEqual(await axeFindings(page(), "#view"), [], where); };

before(async () => {
  if (skip) return;
  app = await openApp({
    engine: ENGINE,
    mocks: {
      fabricapps_open: (p) => ({ ...OPEN[p.workspace_kind], trusted }),
      fabricapps_trust: () => { trusted = true; return { trusted: true }; },
      fabricapps_tools: () => ({ versions: { node: "v22.11.0", git: "2.47.0", rayfin: "0.9.3" }, signed_in: true, identity: "ana@contoso.com", problem: null }),
      fabricapps_workspaces: () => ({ workspaces: [{ id: "w-prod", name: "eagle", kind: "capacity" }, { id: "w-test", name: "kf_tenant_test", kind: "capacity" }, { id: "w-pro", name: "Team Pro", kind: "pro" }], deploy_workspaces: ["kf_tenant_test"] }),
      fabricapps_dry_run: (p) => ({ plan: { workspace: p.workspace_id, action: "create", app: "santa-tracker", items: 4, warnings: ["The site is public: anyone with the address can open it."] } }),
      fabricapps_deploy: (p) => (p.confirm_name === "kf_tenant_test"
        ? { done: true, needs_confirm: false, confirm_text: "kf_tenant_test", workspace: "kf_tenant_test", result: { status: "ok", appUrl: "https://app.fabric.microsoft.com/groups/w-test/x", other: "https://evil.example/" } }
        : { done: false, needs_confirm: true, confirm_text: "kf_tenant_test" }),
      fabricapps_install: () => { throw new Error("install must not run in the demo path"); },
      fabricapps_app_tools: () => ({ ready: false, node: null, rayfin: null, node_version: "v24.22.3", cli_version: "2.1.0" }),
      fabricapps_get_app_tools: () => { throw new Error("app tools are got only after the confirmation"); },
      fabricapps_login: () => { throw new Error("login must not run in the demo path"); },
    },
  });
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});

after(async () => { await app?.close(); });

const chip = () => page().locator(".as-chip").textContent();

test("demo path: open, preflight, Pro errors, back, trust, tools, dry run", { skip }, async () => {
  await page().locator("#rail-main .rail-item", { hasText: "Create" }).click();
  await page().locator(".tile", { hasText: "App Studio" }).click();
  await page().locator(".as-create").waitFor();
  await page().locator("button", { hasText: "Fabric App…" }).click();
  const input = page().locator("input[aria-label='App folder']");
  await input.waitFor();
  await axe("picker");
  await input.fill(FOLDER);
  await input.press("Enter");
  await page().locator(".as-fab-tiles").waitFor();
  assert.match(await page().locator(".page.appstudio h1").textContent(), /santa-tracker/);
  assert.match(await chip(), /Ready to deploy · 0 errors/);
  assert.ok(await page().locator(".as-fab-trust").isVisible(), "the trust banner shows before trust");
  await axe("opened");

  await page().locator("[role=radiogroup][aria-label='Where it deploys'] button", { hasText: "Power BI Pro" }).click();
  await page().waitForFunction(() => /3 errors/.test(document.querySelector(".as-chip")?.textContent || ""));
  assert.strictEqual(await page().locator(".as-fab-finding.error").count(), 3);
  assert.strictEqual(await page().locator("[role=radio][aria-checked=true]").textContent(), "Power BI Pro");
  await axe("pro errors");

  await page().locator("[role=radiogroup][aria-label='Where it deploys'] button", { hasText: "Fabric capacity or trial" }).click();
  await page().waitForFunction(() => /Ready to deploy/.test(document.querySelector(".as-chip")?.textContent || ""));
  assert.strictEqual(await page().locator(".as-fab-finding.error").count(), 0);

  await page().locator("button", { hasText: "Trust this project…" }).click();
  const dialog = page().locator(".dialog");
  await dialog.waitFor();
  assert.match(await dialog.textContent(), /santa-tracker/);
  await axe("trust dialog");
  await dialog.locator(".dialog-actions button", { hasText: "Trust this project" }).click();
  await page().locator(".as-fab-trust").waitFor({ state: "detached" });
  await page().locator("table.list td", { hasText: "Rayfin CLI (this project)" }).waitFor();
  assert.match(await page().locator(".as-fab-card", { hasText: "Tools on this PC" }).textContent(), /v22\.11\.0.*2\.47\.0.*0\.9\.3.*Signed in/s);

  const ws = page().locator("select[aria-label='Workspace']");
  await page().waitForFunction(() => document.querySelector("select[aria-label='Workspace']")?.value === "w-test");
  assert.strictEqual(await ws.inputValue(), "w-test", "kf_tenant_test is picked by default, never eagle");
  await axe("trusted");
  await page().locator("button", { hasText: "Run dry run" }).click();
  await page().locator(".as-fab-plan").waitFor();
  assert.match(await page().locator(".as-fab-plan").textContent(), /Dry run for kf_tenant_test\. Nothing was deployed\./);
  await axe("dry run");
  const sent = app.calls.filter((c) => c.method === "fabricapps_dry_run").at(-1).params;
  assert.deepStrictEqual(sent, { folder: FOLDER, workspace_id: "w-test" });
  assert.ok(!app.calls.some((c) => ["fabricapps_install", "fabricapps_login"].includes(c.method)));
  assert.deepStrictEqual(app.errors, []);
});

test("keyboard: one tab stop for the deploy choice, arrows move it, focus stays put after each re-render", { skip }, async () => {
  const radios = "[role=radiogroup][aria-label='Where it deploys'] [role=radio]";
  const focused = () => page().evaluate(() => document.activeElement?.getAttribute("data-fab-focus") || document.activeElement?.tagName);
  assert.deepStrictEqual(await page().locator(radios).evaluateAll((bs) => bs.map((b) => b.tabIndex)), [-1, 0, -1]);
  await page().locator(radios, { hasText: "Fabric capacity or trial" }).focus();
  await page().keyboard.press("ArrowRight");
  await page().waitForFunction(() => /3 errors/.test(document.querySelector(".as-chip")?.textContent || ""));
  assert.strictEqual(await focused(), "kind-pro");
  assert.deepStrictEqual(await page().locator(radios).evaluateAll((bs) => bs.map((b) => b.tabIndex)), [-1, -1, 0]);
  await page().keyboard.press("ArrowLeft");
  await page().waitForFunction(() => /Ready to deploy/.test(document.querySelector(".as-chip")?.textContent || ""));
  assert.strictEqual(await focused(), "kind-capacity");
  await page().locator("button", { hasText: "Check again" }).focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.activeElement?.getAttribute("data-fab-focus") === "check");
  await page().locator("button", { hasText: "Run dry run" }).focus();
  await page().keyboard.press("Enter");
  await page().waitForFunction(() => document.activeElement?.getAttribute("data-fab-focus") === "dry");
  assert.deepStrictEqual(app.errors, []);
});

test("Get the app tools asks first and says what it downloads; Cancel gets nothing", { skip }, async () => {
  const button = page().locator("button", { hasText: "Get the app tools…" });
  await button.waitFor();
  await button.click();
  const dialog = page().locator(".dialog");
  await dialog.waitFor();
  assert.match(await dialog.textContent(), /Node\.js v24\.22\.3 from nodejs\.org[\s\S]*Rayfin CLI 2\.1\.0[\s\S]*Package scripts don't run/);
  await axe("app tools dialog");
  await dialog.locator(".dialog-actions button", { hasText: "Cancel" }).click();
  await dialog.waitFor({ state: "detached" });
  assert.ok(!app.calls.some((c) => c.method === "fabricapps_get_app_tools"));
  assert.deepStrictEqual(app.errors, []);
});

test("deploy waits for the workspace's name to be typed; Cancel deploys nothing", { skip }, async () => {
  await page().locator(".as-fab-plan").waitFor();
  const deploy = page().locator("button", { hasText: "Deploy to kf_tenant_test…" });
  await deploy.click();
  const dialog = page().locator(".dialog");
  await dialog.waitFor();
  assert.match(await dialog.textContent(), /A change that would lose data stops instead of running/);
  const go = dialog.locator(".dialog-actions button", { hasText: "Deploy to kf_tenant_test" });
  assert.ok(await go.isDisabled(), "Deploy stays off until the name is typed");
  await dialog.locator("input").fill("kf_tenant_tes");
  assert.ok(await go.isDisabled());
  await axe("deploy dialog");
  await dialog.locator(".dialog-actions button", { hasText: "Cancel" }).click();
  await dialog.waitFor({ state: "detached" });
  assert.ok(!app.calls.some((c) => c.method === "fabricapps_deploy"));
  await deploy.click();
  await dialog.waitFor();
  await dialog.locator("input").fill("kf_tenant_test");
  await go.click();
  await page().locator("text=Deployed to kf_tenant_test.").waitFor();
  const sent = app.calls.filter((c) => c.method === "fabricapps_deploy").at(-1).params;
  assert.deepStrictEqual(sent, { folder: FOLDER, workspace_id: "w-test", confirm_name: "kf_tenant_test" });
  assert.strictEqual(await page().locator("button", { hasText: "Open it in Fabric" }).count(), 1);
  await axe("deployed");
  assert.deepStrictEqual(app.errors, []);
});

test("no Deploy button for a workspace other than the test one, even after its dry run", { skip }, async () => {
  await page().locator("select[aria-label='Workspace']").selectOption("w-prod");
  await page().locator("button", { hasText: "Run dry run" }).click();
  await page().locator("text=Dry run for eagle. Nothing was deployed.").waitFor();
  assert.strictEqual(await page().locator("button", { hasText: /^Deploy to/ }).count(), 0);
  await page().locator("text=In this Preview, App Studio deploys only to kf_tenant_test.").waitFor();
  assert.deepStrictEqual(app.errors, []);
});
