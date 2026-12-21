// App Studio > Fabric App > Start a new Fabric App (WR-777) against a faked engine: without the app tools, Make
// the app waits for Get the app tools; with them, a starting point and a name make the app in KratosForge's own
// folder and open it. No folder to pick, no terminal, nothing in Fabric.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const OPEN = require("./appstudio-fabric-fixtures.json");
const TEMPLATES = [{ id: "todoapp", label: "Tracker", text: "Log items" }, { id: "gettingstartedauth", label: "Starter with sign-in", text: "One page" },
  { id: "dataapp", label: "Report companion", text: "Analytics" }];
let ready = false;
let apps = [];
let app;
const page = () => app.page;
const axe = async (where) => { if (axeSource) assert.deepStrictEqual(await axeFindings(page(), "#view"), [], where); };

before(async () => {
  if (skip) return;
  app = await openApp({
    mocks: {
      app_settings: () => ({ show_preview: true }),
      appstudio_home: () => ({ templates: [], projects: [], targets: [] }),
      appstudio_connections: () => ({ policy: { enabled: true }, providers: [], connections: [], default: "" }),
      fabricapps_apps: () => ({ templates: TEMPLATES, apps, tools: { ready, node: ready ? "v24.22.3" : null, rayfin: ready ? "2.1.0" : null } }),
      fabricapps_app_tools: () => ({ ready, node: null, rayfin: null, node_version: "v24.22.3", cli_version: "2.1.0" }),
      fabricapps_get_app_tools: () => { ready = true; return { ready: true, node: "v24.22.3", rayfin: "2.1.0", node_version: "v24.22.3", cli_version: "2.1.0" }; },
      fabricapps_create_app: (p) => {
        apps = [{ slug: "santa-tracker", name: p.name, template: p.template, folder: OPEN.unknown.folder, installed: true }];
        return { slug: "santa-tracker", name: p.name, template: p.template, folder: OPEN.unknown.folder, installed: true, problem: null };
      },
      fabricapps_open: () => ({ ...OPEN.unknown, trusted: true }),
      fabricapps_tools: () => ({ versions: { node: "v24.22.3", git: null, rayfin: "2.1.0" }, signed_in: false, identity: null, problem: null }),
    },
  });
  await page().evaluate(() => { state.view = "appStudio"; appStudio.fabric = true; render(); });
});

after(async () => { await app?.close(); });

test("a new app: get the app tools, pick a starting point, name it, and it opens", { skip }, async () => {
  const make = page().getByRole("button", { name: "Make the app" });
  await make.waitFor();
  await page().getByLabel("App name").fill("Santa Tracker");
  assert.strictEqual(await make.isDisabled(), true, "waits for the app tools");
  await axe("no tools");
  await page().locator(".as-fab-new").getByRole("button", { name: "Get the app tools…" }).click();
  await page().locator(".dialog .dialog-actions button", { hasText: "Get the app tools" }).click();
  await page().waitForFunction(() => !document.querySelector(".as-fab-new .as-fab-apptools"));
  const radios = page().getByRole("radiogroup", { name: "Starting point" }).getByRole("radio");
  assert.deepStrictEqual(await radios.allInnerTexts().then((t) => t.map((x) => x.split("\n")[0])), ["Tracker", "Starter with sign-in", "Report companion"]);
  await radios.nth(0).focus();
  await page().keyboard.press("ArrowRight");
  await page().waitForFunction(() => document.activeElement?.getAttribute("data-fab-focus") === "tpl-gettingstartedauth");
  await page().getByLabel("App name").fill("Santa Tracker");
  await axe("ready to make");
  await page().getByRole("button", { name: "Make the app" }).click();
  await page().locator(".as-fab-tiles").waitFor();
  const sent = app.calls.filter((c) => c.method === "fabricapps_create_app").map((c) => c.params);
  assert.deepStrictEqual(sent, [{ name: "Santa Tracker", template: "gettingstartedauth" }]);
  assert.deepStrictEqual(app.calls.filter((c) => c.method === "fabricapps_open").at(-1).params.folder, OPEN.unknown.folder);
  assert.deepStrictEqual(app.errors, []);
});

test("your apps are listed to open again", { skip }, async () => {
  await page().locator("button", { hasText: "Open another folder" }).click();
  await page().getByRole("region", { name: "Your Fabric Apps" }).waitFor();
  await page().getByRole("button", { name: "Open Santa Tracker" }).click();
  await page().locator(".as-fab-tiles").waitFor();
  assert.deepStrictEqual(app.errors, []);
});
