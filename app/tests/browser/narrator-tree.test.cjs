// The Narrator checklist's Expect rows (docs/ux/narrator-checklist.md, EA-030), read from Chromium's accessibility
// tree with the keys the checklist uses (see harness.cjs for how to run it). Narrator reads the WebView2 window
// from that tree: the focused control's role, name and state, a heading's level, a tab's place among its tab
// list's tabs. So everything a row expects to hear is checked here, on every pull request, except how Narrator
// itself speaks it, which still needs a person with Narrator on Windows.
//
// Each check is on the focused node of the tree (CDP Accessibility.getFullAXTree), reached by pressing keys,
// as a Narrator user would. A tab's place ("2 of 5") is its position among the tabs of its tab list, which is
// how Chromium tells Narrator when no aria-posinset is set; the test also checks none is set. Nothing writes:
// the engine calls are mocks or the engine's own settings and Git reads.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, animationsDone } = require("./harness.cjs");

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({
    engine: ["app_settings", "git_info"],
    mocks: {
      environment: () => ({ python: "Python 3 (test)", user: "ana@contoso.com", tenant: "t1" }),
      list_workspaces: () => [{ id: "w1", displayName: "Sales Dev", capacityId: "c1" }],
      pipeline_list: () => ({ pipelines: [], truncated: false }),
      platform_domains: () => [{ id: "d1", name: "Sales", parent_id: null }],
      platform_products: () => ({ products: [] }),
    },
  });
  await page().waitForSelector("#rail-main .rail-item");
  await page().waitForFunction(() => state.settings && "show_preview" in state.settings);
});
after(async () => { await app?.close(); });

// What the tree says about the node with focus: what Narrator reads when focus lands.
async function focused() {
  const cdp = await page().context().newCDPSession(page());
  try {
    const { result } = await cdp.send("Runtime.evaluate", { expression: "document.activeElement" });
    if (!result.objectId) return null;
    const { nodes } = await cdp.send("Accessibility.getPartialAXTree", { objectId: result.objectId, fetchRelatives: false });
    const node = nodes.find((n) => !n.ignored) || nodes[0];
    if (!node || node.role?.value === "RootWebArea") return null;
    const prop = (name) => node.properties?.find((p) => p.name === name)?.value.value;
    const out = { role: node.role?.value, name: node.name?.value || "" };
    for (const k of ["level", "selected", "pressed", "checked", "expanded"]) if (prop(k) !== undefined) out[k] = prop(k);
    return out;
  } finally {
    await cdp.detach();
  }
}

// The tab with focus: its place among its tab list's tabs, and that list's name.
const tabPlace = () => page().evaluate(() => {
  const tab = document.activeElement;
  const list = tab.closest("[role=tablist]");
  const tabs = [...list.querySelectorAll("[role=tab]")].filter((t) => t.closest("[role=tablist]") === list);
  return { list: list.getAttribute("aria-label"), at: tabs.indexOf(tab) + 1, of: tabs.length,
    set: tabs.some((t) => t.hasAttribute("aria-posinset") || t.hasAttribute("aria-setsize")) };
});

async function settle() {
  let last = -1;
  for (let t = 0; t < 3000; t += 250) {
    if (app.calls.length === last) break;
    last = app.calls.length;
    await page().waitForTimeout(250);
  }
  await animationsDone(page());
}

// Focus the top of the window, as clicking the title bar does.
const toTop = () => page().evaluate(() => {
  closeDialog();
  const start = Object.assign(document.createElement("span"), { tabIndex: -1 });
  document.body.prepend(start);
  start.focus();
  start.remove();
});

// Tab until focus is on a node `match` accepts, at most `limit` presses.
async function tabTo(match, limit = 80) {
  for (let i = 0; i < limit; i++) {
    await page().keyboard.press("Tab");
    const at = await focused();
    if (at && match(at)) return at;
  }
  return null;
}

// Enter on the page's button in the rail: what Narrator reads as the page opens.
async function openFromRail(name) {
  await toTop();
  const at = await tabTo((f) => f.role === "button" && f.name === name);
  assert.ok(at, `no "${name}" button in the rail`);
  await page().keyboard.press("Enter");
  await settle();
  return focused();
}

test("1. the window: Skip to content, the top bar, the rail and its current page", { skip }, async () => {
  await page().evaluate(() => go("home"));
  await settle();
  await toTop();
  const stops = [];
  for (let i = 0; i < 4; i++) {
    await page().keyboard.press("Tab");
    stops.push(await focused());
  }
  assert.deepStrictEqual(stops[0], { role: "link", name: "Skip to content" }, "1.1");
  assert.deepStrictEqual(stops[1], { role: "searchbox", name: "Search or run a command Ctrl+K" }, "1.2");
  assert.match(stops[2].name, /^Activity\b/, "1.2: Activity, with the number of new problems if any");
  assert.strictEqual(stops[2].role, "button");
  assert.deepStrictEqual(stops[3], { role: "button", name: "Signed in as ana@contoso.com" }, "1.2: the account button by its name");

  // 1.3: the rail is a navigation called Main, each page a button by its name, the open one marked current
  const rail = await page().evaluate(() => {
    const nav = document.querySelector("#rail nav, #rail [role=navigation]") || document.getElementById("rail");
    return { name: nav.getAttribute("aria-label"), current: [...document.querySelectorAll("#rail [aria-current]")]
      .map((b) => [b.textContent.trim(), b.getAttribute("aria-current")]) };
  });
  assert.strictEqual(rail.name, "Main", "1.3");
  assert.deepStrictEqual(rail.current, [["Home", "page"]], "1.3: the page you're on is the current page");

  // 1.4: Enter on Skip to content moves focus to the page, not the top of the window
  await toTop();
  await page().keyboard.press("Tab");
  await page().keyboard.press("Enter");
  assert.ok(await page().evaluate(() => !!document.activeElement.closest("#view, main")), "1.4: focus is in the page");
});

// Section 2: each rail page's heading on Enter, then its tabs with Right. `h1` is what every tab keeps.
const PAGES = [
  { row: "2.1", rail: "Home", h1: "Welcome back, ana" },
  { row: "2.2", rail: "Create", h1: "Create" },
  { row: "2.3", rail: "Workspaces", h1: "Workspaces", list: "Workspaces views",
    tabs: ["Your workspaces", "Fabric portal", "Power BI Preview", "Databricks Preview", "Snowflake Preview"] },
  { row: "2.4", rail: "OneLake", h1: "OneLake", list: "OneLake", tabs: ["Catalog", "Shortcuts Preview", "Access Preview"],
    h1On: { "Access Preview": "Access" } },
  { row: "2.5", rail: "Data mesh", h1: "Data mesh", list: "Data mesh",
    tabs: ["Home Preview", "Products Preview", "Requests Preview", "Domains Preview"] },
  { row: "2.6", rail: "Platform", h1: "Platform Preview", list: "Platform", tabs: ["Overview", "Set up", "Govern", "Settings"] },
  { row: "2.7", rail: "Optimize", h1: "Optimize Preview", list: "Optimize views",
    tabs: ["Overview", "Opportunities", "Assessment", "Cost and savings", "Settings history"] },
  { row: "2.8", rail: "Monitor", h1: "Monitor", list: "Monitor", tabs: ["KratosForge", "Fabric", "Databricks", "Snowflake"] },
  { row: "2.9", rail: "Academy", h1: "Academy Preview", list: "Academy",
    tabs: ["Home", "Path", "Practice", "Assessments", "Readiness", "Portfolio"] },
  { row: "2.10", rail: "Source control", h1: "Source control Preview" },
  { row: "2.11", rail: "Settings", h1: "Settings", list: "Settings",
    tabs: ["General", "Connections Preview", "Environment Preview", "Integrations Preview", "Platform parity Preview", "Editions Preview"] },
];

const heading = () => page().evaluate(() => document.querySelector("#view h1")?.textContent.trim().replace(/\s+/g, " "));

for (const p of PAGES) {
  test(`${p.row} ${p.rail}: Enter reads its heading${p.tabs ? ", and Right reads each tab with its place" : ""}`, { skip }, async () => {
    // Start each page on its first tab, as the checklist does.
    await page().evaluate((rail) => { closeDialog(); go(rail === "Home" ? "create" : "home"); }, p.rail);
    if (p.tabs) await page().evaluate(({ rail, first }) => {
      const f = [...railFeatures(), ...railFeatures(true)].find((x) => x.rail.label === rail);
      go(Object.keys(f.views)[0]);
      [...document.querySelectorAll("#view [role=tab]")].find((t) => t.textContent.trim() === first)?.click();
      go("home");
    }, { rail: p.rail, first: p.tabs[0] });
    await settle();
    const at = await openFromRail(p.rail);
    // Some headings are drawn in capitals (text-transform), and Chromium names them that way. Narrator reads
    // those in capitals, which the checklist allows, so the name is compared without case.
    assert.deepStrictEqual({ ...at, name: at?.name.toLowerCase() }, { role: "heading", name: p.h1.toLowerCase(), level: 1 }, `${p.row}.1`);
    if (!p.tabs) return;

    const first = await tabTo((f) => f.role === "tab");
    assert.ok(first, `${p.row}.2: no tab reached with Tab`);
    for (let i = 0; i < p.tabs.length; i++) {
      if (i) {
        await page().keyboard.press("ArrowRight");
        await settle();
      }
      const name = p.tabs[i];
      assert.deepStrictEqual(await focused(), { role: "tab", name, selected: true }, `${p.row}.2: tab ${i + 1}`);
      assert.deepStrictEqual(await tabPlace(), { list: p.list, at: i + 1, of: p.tabs.length, set: false }, `${p.row}.2: ${name}'s place`);
      assert.strictEqual(await heading(), p.h1On?.[name] || p.h1, `${p.row}: the heading on ${name}`);
    }
    // End and Home go to the last and first tab (2.9.2, the same tab list code on every page)
    await page().keyboard.press("Home");
    await settle();
    assert.deepStrictEqual(await focused(), { role: "tab", name: p.tabs[0], selected: true }, `${p.row}: Home`);
    await page().keyboard.press("End");
    await settle();
    assert.deepStrictEqual(await focused(), { role: "tab", name: p.tabs.at(-1), selected: true }, `${p.row}: End`);
  });
}

// Tab until focus is on a tab of the tab list called `list`.
async function tabToList(list, limit = 6) {
  for (let i = 0; i < limit; i++) {
    await page().keyboard.press("Tab");
    if (await page().evaluate((l) => document.activeElement.closest("[role=tablist]")?.getAttribute("aria-label") === l
      && document.activeElement.getAttribute("role") === "tab", list)) return true;
  }
  return false;
}

// Opens a rail page on one of its tabs, with focus on that tab.
async function onTab(rail, list, name) {
  await openFromRail(rail);
  await page().locator(`#view [role=tablist][aria-label="${list}"]`).getByRole("tab", { name, exact: true }).click();
  await settle();
  await page().locator(`#view [role=tablist][aria-label="${list}"]`).getByRole("tab", { name, exact: true }).focus();
}

test("2.3.4 Databricks views: a tab list of its own, read with places", { skip }, async () => {
  await onTab("Workspaces", "Workspaces views", "Databricks Preview");
  assert.ok(await tabToList("Databricks views"), "Tab reaches the Databricks views");
  const tabs = ["Catalog Preview", "Compute Preview", "Synced folders", "Volumes on this PC Preview"];
  await page().keyboard.press("Home");
  await settle();
  for (let i = 0; i < tabs.length; i++) {
    if (i) { await page().keyboard.press("ArrowRight"); await settle(); }
    assert.deepStrictEqual(await focused(), { role: "tab", name: tabs[i], selected: true });
    assert.deepStrictEqual(await tabPlace(), { list: "Databricks views", at: i + 1, of: tabs.length, set: false });
  }
});

test("2.3.6 a workspace row's buttons read their names", { skip }, async () => {
  await onTab("Workspaces", "Workspaces views", "Your workspaces");
  const names = await page().locator("#view .ws-list tbody tr").first().getByRole("button").evaluateAll((bs) =>
    bs.map((b) => b.getAttribute("aria-label") || b.textContent.trim()));
  for (const n of ["Show items", "Pin to the top", "Add to favorites"]) assert.ok(names.includes(n), `${n} in ${JSON.stringify(names)}`);
});

test("2.4.3 and 2.4.4: Access has its own heading; the catalog's search box reads its name", { skip }, async () => {
  await onTab("OneLake", "OneLake", "Catalog");
  const box = await tabTo((f) => f.role === "textbox" || f.role === "searchbox", 20);
  assert.deepStrictEqual(box && box.name, "Search the catalog", "2.4.4");
});

test("2.5.3 Data mesh: the View buttons say which one is shown", { skip }, async () => {
  await onTab("Data mesh", "Data mesh", "Home Preview");
  const at = await tabTo((f) => f.role === "button" && "pressed" in f, 20);
  assert.deepStrictEqual(at, { role: "button", name: "My team", pressed: "true" });
  assert.strictEqual(await page().evaluate(() => document.activeElement.closest("[role=group]")?.getAttribute("aria-label")), "View");
});

test("2.6.3 and 2.6.4 Platform: Space keeps focus on its tab; Dev, Test and Prod are buttons in a group called Environment", { skip }, async () => {
  await onTab("Platform", "Platform", "Set up");
  await page().keyboard.press("Space");
  await settle();
  assert.deepStrictEqual(await focused(), { role: "tab", name: "Set up", selected: true }, "2.6.3");
  await onTab("Platform", "Platform", "Overview");
  const at = await tabTo((f) => f.role === "button" && f.name === "Dev", 30);
  assert.ok(at, "2.6.4: Tab reaches Dev");
  assert.deepStrictEqual(await page().evaluate(() => {
    const g = document.activeElement.closest("[role=group]");
    return [g?.getAttribute("aria-label"), [...g.querySelectorAll("button")].map((b) => b.textContent.trim())];
  }), ["Environment", ["Dev", "Test", "Prod"]], "2.6.4");
});

test("2.7.3 Optimize > Assessment: Assessment views, read with places", { skip }, async () => {
  await onTab("Optimize", "Optimize views", "Assessment");
  assert.ok(await tabToList("Assessment views"), "Tab reaches the Assessment views");
  await page().keyboard.press("Home");
  await settle();
  const tabs = ["Excellence", "Opportunities", "Gaps"];
  for (let i = 0; i < tabs.length; i++) {
    if (i) { await page().keyboard.press("ArrowRight"); await settle(); }
    assert.deepStrictEqual(await focused(), { role: "tab", name: tabs[i], selected: true });
    assert.deepStrictEqual(await tabPlace(), { list: "Assessment views", at: i + 1, of: 3, set: false });
  }
});

test("2.8.3 Monitor: Problems first is a checkbox with its state", { skip }, async () => {
  await onTab("Monitor", "Monitor", "KratosForge");
  const at = await tabTo((f) => f.name === "Problems first", 40);
  assert.ok(at, "Tab reaches Problems first");
  assert.strictEqual(at.role, "checkbox");
  assert.ok("checked" in at, "its state is read");
});

test("3.1 and 3.5: ? and Ctrl+K open dialogs that read their names, then the focused control", { skip }, async () => {
  await openFromRail("Home");
  await page().keyboard.press("?");
  await page().locator("#dialog-root .dialog").waitFor();
  assert.deepStrictEqual(await focused(), { role: "button", name: "Close" }, "3.1");
  assert.strictEqual(await page().locator("#dialog-root [role=dialog]").getAttribute("aria-label"), "Keyboard shortcuts", "3.1");
  await page().keyboard.press("Escape");

  await page().keyboard.press("Control+k");
  await page().locator("#palette").waitFor();
  const box = await focused();
  assert.strictEqual(box.name, "Command bar", "3.5: the box");
  await page().keyboard.type("mon");
  await page().keyboard.press("ArrowDown");
  await page().keyboard.press("ArrowDown");
  // Focus stays in the box; Narrator follows the highlighted result through aria-activedescendant.
  const current = await page().evaluate(() => {
    const box = document.activeElement;
    const id = box.getAttribute("aria-activedescendant");
    const el = id && document.getElementById(id);
    return el ? { role: el.getAttribute("role"), name: el.textContent.trim().replace(/\s+/g, " ") } : null;
  });
  assert.ok(current?.name, "3.5: the highlighted result is named to the screen reader");
  await page().keyboard.press("Escape");
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
