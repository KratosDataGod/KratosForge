// App Studio > Fabric App lines no other test reaches (WR-1005): Make the app when the engine can't make it,
// the App Studio link back out of Fabric App, and a proposed change with nothing to apply (every edit left
// out, or only questions back). Against a faked engine; nothing in Fabric.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const TEMPLATES = [{ id: "todoapp", label: "Tracker", text: "Log items" }];
let app;
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    mocks: {
      app_settings: () => ({ show_preview: true }),
      appstudio_home: () => ({ templates: [], projects: [], targets: [] }),
      appstudio_connections: () => ({ policy: { enabled: true }, providers: [], connections: [], default: "" }),
      fabricapps_apps: () => ({ templates: TEMPLATES, apps: [], tools: { ready: true, node: "v24.22.3", rayfin: "2.1.0" } }),
      fabricapps_app_tools: () => ({ ready: true, node: "v24.22.3", rayfin: "2.1.0", node_version: "v24.22.3", cli_version: "2.1.0" }),
      fabricapps_create_app: () => { throw new Error("The app folder already exists."); },
    },
  });
  await page().evaluate(() => { state.view = "appStudio"; appStudio.fabric = true; render(); });
});

after(async () => { await app?.close(); });

test("Make the app that the engine refuses says why, opens nothing and keeps the name; App Studio goes back", { skip }, async () => {
  await page().getByLabel("App name").fill("Santa Tracker");
  await page().getByRole("button", { name: "Make the app" }).click();
  await page().waitForFunction(() => /Couldn't make the app/.test(document.getElementById("toast").textContent));
  await page().waitForFunction(() => !asFab.busy);
  assert.deepStrictEqual(app.calls.filter((c) => c.method === "fabricapps_create_app").map((c) => c.params), [{ name: "Santa Tracker", template: "todoapp" }]);
  assert.ok(!app.calls.some((c) => c.method === "fabricapps_open"), "nothing opens");
  assert.strictEqual(await page().getByLabel("App name").inputValue(), "Santa Tracker", "the name stays to try again");
  assert.strictEqual(await page().evaluate(() => asFab.log), "");

  await page().locator(".as-fabric .page-head a", { hasText: "App Studio" }).click();
  await page().waitForFunction(() => !appStudio.fabric && !document.querySelector(".as-fabric"));
  assert.strictEqual(await page().evaluate(() => state.view), "appStudio");
  await page().locator("button", { hasText: "Fabric App…" }).waitFor();
  assert.deepStrictEqual(app.errors, []);
});

test("a proposal with nothing to apply says what to do next, and offers no Apply", { skip }, async () => {
  const got = await page().evaluate(() => {
    const read = (el) => [el.querySelector("[role=status]")?.textContent, [...el.querySelectorAll("button")].map((b) => b.textContent), !!el.querySelector("details")];
    const allOut = appStudioFabricProposal({ summary: "Adds a page", edits: [], left_out: [{ path: "package.json", why: "sets what the app installs" }] }, "Claude");
    const asks = appStudioFabricProposal({ summary: "", edits: [], left_out: [], questions: ["Which region?"] }, "Claude");
    return { allOut: [...read(allOut), allOut.textContent], asks: [...read(asks), asks.textContent] };
  });
  assert.deepStrictEqual(got.allOut.slice(0, 3), ["Nothing to apply, because every edit was left out. Reword the request and try again.", [], false]);
  assert.match(got.allOut[3], /Left out package\.json, because it sets what the app installs\./);
  assert.doesNotMatch(got.allOut[3], /Checked: no secrets/, "nothing was checked when nothing is proposed");
  assert.deepStrictEqual(got.asks.slice(0, 3), ["Nothing to apply yet. Answer in a new request and propose again.", [], false]);
  assert.match(got.asks[3], /Claude asksWhich region\?/);
});
