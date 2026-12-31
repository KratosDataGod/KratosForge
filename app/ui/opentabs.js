// Open items as tabs (Preview openTabs, from approved mockup ux/platform-parity-next screens 5a to 5d): a
// strip under the top bar with Home and each item you open (a workspace, a lakehouse, a notebook, the SQL
// page on one target). Opening an item from anywhere opens its tab, or switches to it when it's open.
// Nothing is sent to a platform. With tabs on, the rail's open-item entries go away; turning tabs off in
// Settings brings them back. The list is kept on this PC and comes back on the next start, without
// opening or running anything until you pick a tab. KratosForge never closes a tab for you: at
// OPEN_TABS_MAX it says so and opens nothing.

const OPEN_TABS_KEY = "kf.tabs.open";      // [{ key, kind, label, data }] on this PC
const OPEN_TABS_OFF = "kf.tabs.off";       // "1" when Settings turned tabs off
const OPEN_TABS_MAX = 20;
const OPEN_TAB_ICON = { workspace: "workspace", lakehouse: "database", notebook: "notebook", query: "code" };

const openTabs = { list: null };

function openTabsSettingOn() {
  try { return localStorage.getItem(OPEN_TABS_OFF) !== "1"; } catch { return true; }
}
function openTabsOn() {
  return previewShown() && !!PREVIEW_FEATURES.openTabs && openTabsSettingOn();
}

// A kept tab is used only if it has the shape openTabHere gives: a damaged one is dropped, not opened.
function openTabKept(t) {
  if (!t || typeof t !== "object" || typeof t.key !== "string" || !OPEN_TAB_ICON[t.kind]) return false;
  if (!t.data || typeof t.data !== "object" || Array.isArray(t.data)) return false;
  return t.kind !== "notebook" || typeof t.data.name === "string";
}
// A tab that names the signed-in account's items: Fabric workspaces and lakehouses, and a SQL page on one of
// them or on a Databricks or Snowflake warehouse. Notebooks and SQL on files on this PC are this PC's.
const openTabAccounts = (t) => t.kind === "workspace" || t.kind === "lakehouse" || (t.kind === "query" && t.data?.kind !== "local");

// Settings > Appearance > Layout: on this PC only, so turning it off needs no engine call.
function openTabsSettingRow() {
  return settingRow("Open items as tabs",
    "A tab under the top bar for each workspace, lakehouse, notebook or SQL page you open, as in Fabric. When it's off, the rail lists open items instead.",
    h("label", { class: "switch" }, h("input", { type: "checkbox", checked: openTabsSettingOn() ? true : null, "aria-label": "Open items as tabs",
      onchange: (e) => {
        try { localStorage.setItem(OPEN_TABS_OFF, e.target.checked ? "0" : "1"); } catch { /* kept for this start */ }
        render();
      } }), h("span", {}, openTabsSettingOn() ? "On" : "Off")));
}

function openTabsList() {
  if (!openTabs.list) {
    let kept = [];
    try { kept = JSON.parse(localStorage.getItem(OPEN_TABS_KEY) || "[]"); } catch { /* none kept */ }
    openTabs.list = (Array.isArray(kept) ? kept : []).filter(openTabKept).slice(0, OPEN_TABS_MAX);
  }
  return openTabs.list;
}
function openTabsSave() {
  try { localStorage.setItem(OPEN_TABS_KEY, JSON.stringify(openTabsList())); } catch { /* kept for this start */ }
}

// The SQL page's label: what it runs on.
function openTabSqlLabel(ref) {
  return `SQL · ${ref?.warehouse || ref?.name || ref?.display_name || "query"}`;
}

// What the page on screen is, as a tab, or null for a page that isn't an item (Home, Monitor, Settings…).
function openTabHere() {
  if (state.view === "notebook" && state.notebook) {
    return { key: `nb:${state.notebook.name}`, kind: "notebook", label: state.notebook.name, data: { name: state.notebook.name } };
  }
  if (state.view === "workspace" && state.openWorkspace) {
    const ws = state.openWorkspace;
    return { key: `ws:${ws.id}`, kind: "workspace", label: ws.displayName, data: { id: ws.id, displayName: ws.displayName } };
  }
  if (state.view === "lakehouse" && state.lakehouseView) {
    const ref = state.lakehouseView;
    return { key: `lh:${ref.lakehouse_id}`, kind: "lakehouse", label: ref.name, data: ref };
  }
  if (state.view === "query" && sqlPage.ref) {
    return { key: `sql:${sqlRefKey(sqlPage.ref)}`, kind: "query", label: openTabSqlLabel(sqlPage.ref), data: sqlPage.ref };
  }
  return null;
}

// Called before an item opens: true when it may (its tab is open, there is room, or tabs are off).
// With every tab taken it says so and the item doesn't open.
function openTabsRoom(key, label) {
  if (!openTabsOn()) return true;
  const list = openTabsList();
  if (list.some((t) => t.key === key) || list.length < OPEN_TABS_MAX) return true;
  toast(`${OPEN_TABS_MAX} tabs are open. Close one to open ${label}.`, true);
  return false;
}

// renderChrome: the page on screen joins the tabs (last, or in place with its newest label), then the strip.
function openTabsNote() {
  const here = openTabsOn() ? openTabHere() : null;
  if (here) {
    const list = openTabsList();
    const at = list.findIndex((t) => t.key === here.key);
    if (at >= 0) list[at] = here; else if (list.length < OPEN_TABS_MAX) list.push(here);
    openTabsSave();
  }
  openTabsDraw();
}

function openTabDirty(t) {
  return t.kind === "notebook" && state.notebook?.name === t.data.name && !!state.notebook.dirty;
}

function openTabsDraw() {
  const strip = document.getElementById("open-tabs");
  if (!strip) return;
  if (!openTabsOn()) { strip.hidden = true; strip.replaceChildren(); return; }
  const here = openTabHere();
  const list = openTabsList();
  const tab = (t) => {
    const on = here?.key === t.key;
    const dirty = openTabDirty(t);
    return h("li", { class: `open-tab${on ? " on" : ""}` },
      h("button", { class: "open-tab-btn", "aria-current": on ? "page" : null, title: t.label, "data-tab": t.key,
        "aria-label": dirty ? `${t.label}, changes not saved` : t.label,
        onclick: () => openTabGo(t), onauxclick: (e) => { if (e.button === 1) { e.preventDefault(); openTabClose(t); } } },
      icon(OPEN_TAB_ICON[t.kind], 16), h("span", { class: "open-tab-label" }, t.label),
      dirty ? h("span", { class: "open-tab-dirty", "aria-hidden": "true" }) : null),
      h("button", { class: "open-tab-close", title: `Close ${t.label}`, "aria-label": `Close ${t.label}`, onclick: () => openTabClose(t) }, icon("dismiss", 12)));
  };
  const home = h("li", { class: `open-tab home${state.view === "home" ? " on" : ""}` },
    h("button", { class: "open-tab-btn", "aria-current": state.view === "home" ? "page" : null, "data-tab": "home", onclick: () => go("home") },
      icon("home", 16), h("span", { class: "open-tab-label" }, "Home")));
  const more = list.length ? h("button", { class: "tool open-tabs-more", "aria-haspopup": "menu", "aria-expanded": "false", "data-menu-key": "open-tabs-more",
    onclick: (e) => openTabsMenu(e.currentTarget) }, `${list.length} open`) : null;
  strip.hidden = false;
  keepFocus(strip, () => strip.replaceChildren(...[h("ul", { class: "open-tabs-list" }, home, list.map(tab)), more].filter(Boolean)));
}

function openTabsMenu(anchor) {
  const list = openTabsList();
  const clean = list.filter((t) => !openTabDirty(t));
  showMenu(anchor, [{ info: "Open items" },
    ...list.map((t) => ({ label: `${t.label}${openTabDirty(t) ? ", changes not saved" : ""}`, icon: OPEN_TAB_ICON[t.kind], action: () => openTabGo(t) })),
    ...(clean.length ? [{ label: "Close tabs with no changes", icon: "dismiss", action: () => openTabsCloseClean() }] : [])]);
}

// Opening a tab opens its item the way the rest of the app does.
async function openTabGo(t) {
  if (openTabHere()?.key === t.key) return;
  if (t.kind === "notebook") {
    if (state.notebook?.name === t.data.name) go("notebook"); else await openNotebook(t.data.name);
  } else if (t.kind === "workspace") openWorkspace(t.data);
  else if (t.kind === "lakehouse") openLakehouse(t.data);
  else if (t.kind === "query") openSqlQuery(t.data);
}

// Closing never loses edits without asking: a notebook with changes asks first (Save and close, Close
// without saving, Cancel). A notebook still running keeps running in its session.
async function openTabClose(t) {
  if (openTabDirty(t)) {
    const choice = await openTabAsk(t);
    if (choice === "cancel") return;
    if (choice === "save" && !(await saveNotebook())) return;  // a failed save keeps the tab and its edits
    if (choice === "discard" && state.notebook) state.notebook.dirty = false;
  }
  const list = openTabsList();
  const at = list.findIndex((x) => x.key === t.key);
  if (at < 0) return;
  const wasHere = openTabHere()?.key === t.key;
  list.splice(at, 1);
  openTabsSave();
  openTabForget(t);
  if (wasHere) {
    const next = list[Math.max(0, at - 1)];
    if (next) await openTabGo(next); else go("home");
  } else renderChrome();
  // Focus stays in the strip, once the next item is open: on its tab, or Home.
  const strip = document.getElementById("open-tabs");
  if (strip && !strip.contains(document.activeElement) && !document.getElementById("dialog-root")?.childElementCount) {
    (strip.querySelector('[aria-current="page"]') || strip.querySelector(".open-tab-btn"))?.focus();
  }
}

// What the app keeps for a closed tab's item goes too, as the rail's close does.
function openTabForget(t) {
  if (t.kind === "notebook") {
    if (state.notebook?.name === t.data.name) state.notebook = null;
    const kept = openNotebooks.get(t.data.name);
    if (kept && !nbRunning(kept)) openNotebooks.delete(t.data.name);
  } else if (t.kind === "workspace" && state.openWorkspace?.id === t.data.id) state.openWorkspace = null;
  else if (t.kind === "query" && sqlPage.ref && `sql:${sqlRefKey(sqlPage.ref)}` === t.key) sqlPage.ref = null;
}

function openTabsCloseClean() {
  const list = openTabsList();
  const gone = list.filter((t) => !openTabDirty(t));
  const wasHere = gone.some((t) => t.key === openTabHere()?.key);
  openTabs.list = list.filter((t) => openTabDirty(t));
  openTabsSave();
  gone.forEach(openTabForget);
  toast(`Closed ${gone.length} tab${gone.length === 1 ? "" : "s"} with no changes.`);
  if (wasHere) go("home"); else renderChrome();
}

// Resolves "save", "discard" or "cancel". Escape and a click outside are Cancel.
function openTabAsk(t) {
  return new Promise((resolve) => {
    let settled = false;
    const done = (choice) => { if (settled) return; settled = true; closeDialog(); resolve(choice); };
    showDialog(`Close ${t.label}?`, h("p", { class: "text" }, "It has changes that aren't saved."),
      [btn("Close without saving", null, () => done("discard"), "tool outline danger"),
        btn("Cancel", null, () => done("cancel"), "tool outline"),
        btn("Save and close", null, () => done("save"), "tool primary")],
      () => { if (!settled) { settled = true; resolve("cancel"); } });
  });
}

// Ctrl+Tab and Ctrl+Shift+Tab move between tabs (Home first); Ctrl+W closes the open item's tab.
document.addEventListener("keydown", (e) => {
  if (!e.ctrlKey || e.altKey || e.metaKey || !openTabsOn()) return;
  if (document.getElementById("dialog-root")?.childElementCount) return;
  if (e.key === "Tab") {
    e.preventDefault();
    const list = openTabsList();
    const order = [null, ...list];
    const here = openTabHere();
    const at = state.view === "home" ? 0 : Math.max(0, order.findIndex((t) => t && t.key === here?.key));
    const next = order[(at + (e.shiftKey ? -1 : 1) + order.length) % order.length];
    // Focus goes to the new current tab, so a screen reader says where you are.
    const focusTab = () => document.querySelector('#open-tabs [aria-current="page"]')?.focus();
    if (next) openTabGo(next).then(focusTab); else { go("home"); focusTab(); }
  } else if (e.key.toLowerCase() === "w" && !e.shiftKey) {
    const here = openTabHere();
    const t = here && openTabsList().find((x) => x.key === here.key);
    if (!t) return;
    e.preventDefault();
    openTabClose(t);
  }
});

// Sign out or a switch to another account: the last account's workspaces, lakehouses and warehouses leave the
// strip and this PC's kept list, so the next person doesn't see them. Starting the app signed in drops nothing.
onAccountChange((before) => {
  let had = false;
  try { had = !!(before && JSON.parse(before)[0]); } catch { /* no account before */ }
  if (!had) return;
  const list = openTabsList();
  if (!list.some(openTabAccounts)) return;
  list.filter(openTabAccounts).forEach(openTabForget);
  openTabs.list = list.filter((t) => !openTabAccounts(t));
  openTabsSave();
});
