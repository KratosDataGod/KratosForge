// Every row of tabs works with the keyboard (UX-012, #961): Right selects and focuses the next tab on
// rows that were plain buttons before (Monitor, Platform, Data mesh, OneLake).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

let app;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;

before(async () => {
  if (skip) return;
  app = await openApp({ engine: ["app_settings"], viewport: { width: 1440, height: 900 }, mocks: { readiness_check: () => [] } });
  // The app's start redraws the page it is on once the engine has answered (startMain: environment, settings
  // and the metadata project, then render(), then sync_pc_schedules). Under load that redraw landed in the
  // middle of a tab row's check and the row was briefly gone, so wait for it first.
  for (const end = Date.now() + 20000; !app.calls.some((c) => c.method === "sync_pc_schedules"); await new Promise((r) => setTimeout(r, 25))) {
    if (Date.now() > end) throw new Error("the app's start never finished (no sync_pc_schedules call)");
  }
});
after(async () => { if (app) await app.close(); });

async function arrowRight(open, list, what) {
  await page().evaluate(open);
  const tabs = page().locator(list).getByRole("tab");
  await tabs.first().waitFor();
  const names = await tabs.allInnerTexts();
  assert.ok(names.length > 1, `${what} has more than one tab`);
  const first = await page().locator(list).locator('[role=tab][aria-selected="true"]').innerText();
  await page().locator(list).locator('[role=tab][aria-selected="true"]').focus();
  await page().keyboard.press("ArrowRight");
  await page().waitForFunction(([l, f]) => {
    const on = document.querySelector(`${l} [role=tab][aria-selected="true"]`);
    return on && on.innerText !== f && document.activeElement === on;
  }, [list, first]);
  assert.strictEqual(await page().locator(list).getAttribute("role"), "tablist", `${what} is a tablist`);
}

test("Right moves to the next tab on rows that weren't tablists before", { skip }, async () => {
  await arrowRight(() => go("monitor"), ".monitor-tabs", "Monitor");
  await arrowRight(() => go("platform"), "#view .subtabs", "Platform");
  await arrowRight(() => go("metadata"), ".meta-groups", "Data mesh");
  await arrowRight(() => go("onelake"), ".onelake-tabs .tab-group", "OneLake");
  assert.deepStrictEqual(app.errors, []);
});

// Settings' row (General, Connections, Integrations) is drawn only while Preview features show (#1061).
test("Settings' tab row moves with Right, Home and End", { skip }, async () => {
  await page().evaluate(() => { state.settingsTab = "general"; go("settings"); });
  const list = "#view .subtabs";
  await page().locator(`${list} [role=tab]`).first().waitFor();
  assert.strictEqual(await page().locator(list).getAttribute("role"), "tablist", "Settings' row is a tablist");
  const on = (name) => page().waitForFunction((n) => {
    const t = document.querySelector('#view .subtabs [role=tab][aria-selected="true"]');
    return t && t.innerText.startsWith(n) && document.activeElement === t;
  }, name);
  await page().locator(`${list} [role=tab][aria-selected="true"]`).focus();
  await page().keyboard.press("ArrowRight");
  await on("Connections");
  await page().keyboard.press("Home");
  await on("General");
  await page().keyboard.press("End");
  await on("Platform parity");
  assert.deepStrictEqual(app.errors, []);
});

test("focus follows a tab row that redraws a moment after the click", { skip }, async () => {
  await page().evaluate(() => {
    const host = document.createElement("div");
    host.id = "late-tabs";
    let on = 0;
    const draw = () => host.replaceChildren(h("div", { role: "tablist", "aria-label": "Late" }, ["One", "Two", "Three"].map((t, i) =>
      h("button", { role: "tab", "aria-selected": String(i === on), onclick: () => setTimeout(() => { on = i; draw(); }, 300) }, t))));
    draw();
    document.body.append(host);
  });
  await page().locator('#late-tabs [aria-selected="true"]').focus();
  await page().keyboard.press("ArrowRight");
  await page().waitForFunction(() => document.activeElement?.textContent === "Two" && document.activeElement.getAttribute("aria-selected") === "true");
  await page().evaluate(() => document.getElementById("late-tabs").remove());
});

// Enter or Space on a tab, the selected one too, selects it and keeps focus on it: the row redraws on
// the click, and focus fell to the page's body on every rail page with tabs (WR-511, narrator checklist 2.6.3).
test("Enter and Space on a tab keep focus on it when the row redraws, on every rail page with tabs", { skip }, async () => {
  const pages = await page().evaluate(() => [...railFeatures(), ...railFeatures(true)].map((f) => Object.keys(f.views || {})[0]));
  const rows = [];
  for (const view of pages) {
    await page().evaluate((v) => { closeDialog(); go("home"); go(v); }, view);
    const list = page().locator("#view [role=tablist]").first();
    if (!(await list.count()) || (await list.locator("[role=tab]").count()) < 2) continue;
    rows.push(view);
    const selected = list.locator('[role=tab][aria-selected="true"]');
    const kept = (what) => page().waitForFunction(() => {
      const t = document.activeElement;
      return t?.getAttribute("role") === "tab" && t.getAttribute("aria-selected") === "true" && t.closest("#view");
    }, null, { timeout: 3000 }).catch(async () => assert.fail(`${view}: ${what} left focus on ${await page().evaluate(() => {
      const a = document.activeElement;
      return `${a?.tagName} ${a?.getAttribute("role") || ""} "${(a?.textContent || "").trim().slice(0, 30)}" in view ${state.view}`;
    })}`));
    for (const key of ["Enter", " "]) {
      await selected.focus();
      const name = await selected.innerText();
      await page().keyboard.press(key);
      await kept(`${key === " " ? "Space" : key} on the selected tab`);
      assert.strictEqual(await page().evaluate(() => document.activeElement.innerText), name, `${view}: the same tab stays selected`);
    }
    // An unselected tab (reached with the mouse, or focused by a screen reader) is selected by Enter, and keeps focus.
    const other = list.locator('[role=tab]:not([aria-selected="true"])').first();
    const want = await other.innerText();
    await other.focus();
    await page().keyboard.press("Enter");
    await kept("Enter on another tab");
    assert.strictEqual(await page().evaluate(() => document.activeElement.innerText), want, `${view}: Enter selects the tab it's on`);
  }
  assert.ok(rows.length >= 7, `checked ${rows.join(", ")}`);
  assert.deepStrictEqual(app.errors, []);
});

// A tab that opens another page gets the page change's focus (focusPage: the page's h1, or the page itself when
// it has none, as Fabric portal): in a row of tabs focus comes back to the tab. Focus that went somewhere of its
// own, such as a heading outside the page, is left there.
test("a tab that opens another page keeps focus on the tab, and focus put outside the page is left alone", { skip }, async () => {
  const onTab = (name) => page().waitForFunction((n) => {
    const t = document.activeElement;
    return t?.getAttribute("role") === "tab" && t.getAttribute("aria-selected") === "true" && t.textContent.startsWith(n);
  }, name, { timeout: 3000 });
  await page().evaluate(() => { closeDialog(); go("workspaces"); });
  await page().locator('#view [role=tablist][aria-label="Workspaces views"] [role=tab][aria-selected="true"]').focus();
  await page().keyboard.press("ArrowRight");
  await onTab("Fabric portal");
  assert.strictEqual(await page().evaluate(() => state.view), "fabric", "Fabric portal opened");
  await page().evaluate(() => go("workspaces"));

  // A row whose tabs each draw a page with a level 1 heading, focused the way focusPage focuses it.
  const row = (focusOutside) => page().evaluate((outside) => {
    const view = document.getElementById("view");
    const draw = (on) => {
      view.replaceChildren(h("h1", { tabindex: "-1" }, `Page ${on + 1}`), h("div", { role: "tablist", "aria-label": "Pages" },
        ["One", "Two"].map((t, i) => h("button", { role: "tab", "aria-selected": String(i === on), onclick: () => {
          draw(i);
          (outside ? document.getElementById("outside-h1") : view.querySelector("h1")).focus();
        } }, t))));
    };
    if (outside) document.body.append(h("h1", { id: "outside-h1", tabindex: "-1" }, "Elsewhere"));
    draw(0);
  }, focusOutside);
  await row(false);
  await page().locator('#view [aria-label="Pages"] [aria-selected="true"]').focus();
  await page().keyboard.press("ArrowRight");
  await onTab("Two");
  await row(true);
  await page().locator('#view [aria-label="Pages"] [aria-selected="true"]').focus();
  await page().keyboard.press("ArrowRight");
  await page().waitForTimeout(400);  // the refocus tries for up to a second while focus is lost; this isn't lost
  assert.strictEqual(await page().evaluate(() => document.activeElement?.id), "outside-h1", "a heading outside the page keeps focus");
  await page().evaluate(() => { document.getElementById("outside-h1").remove(); go("home"); });
  assert.deepStrictEqual(app.errors, []);
});
