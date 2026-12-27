// Native menus (Preview, nativeMenus): under a platform skin, the Create page also shows that platform's own
// New menu, in its words and order, from the engine's inventory of each platform's commands
// (fabric_desktop/native_commands.py, native_commands_list). Every command keeps its state from there:
// - built (supported, partly, built but not yet checked, needs a connection): a button that runs it, with a
//   mark that says how far it goes;
// - not yet in KratosForge: greyed out but focusable; activating it opens a note that says so and links to
//   the platform's own page about it;
// - KratosForge exclusive: the wolf-and-forge mark.
// All text from the inventory goes in as text (h() sets textContent), never as markup. No dates, no internal
// ids and no priorities are shown: only what the command is and where it stands.
const nativeState = { data: null, loading: null, open: null };
const NATIVE_PLATFORMS = { fabric: "Microsoft Fabric", databricks: "Databricks", snowflake: "Snowflake" };
const NATIVE_SHORT = { fabric: "Fabric", databricks: "Databricks", snowflake: "Snowflake" };

// What each platform calls its New menu on the Create page.
const NATIVE_NEW_MENU = { fabric: "New item", databricks: "+ New", snowflake: "Add New" };

// The inventory's command id -> what it does here. Only commands KratosForge has are here; a command with no
// handler is drawn greyed out whatever its state says, so a missing handler never gives a dead button.
const NATIVE_HANDLERS = {
  "fabric.new_item.notebook": () => newNotebook(),
  "fabric.new_item.notebook_from_template": () => openWizard(),
  "fabric.new_item.lakehouse": () => newLakehouse(),
  "fabric.new_item.pipeline": () => pipelineOpenDialog(),
  "fabric.new_item.copy_job": () => { plPage.area = "copyjobs"; go("pipelines"); },
  "fabric.new_item.dataflow_gen2": () => { plPage.area = "dataflows"; go("pipelines"); },
  "databricks.new_item.notebook": () => newNotebook(),
  "databricks.new_item.notebook_from_template": () => openWizard(),
  "databricks.new_item.query": () => { sqlPage.ref = null; go("query"); },
  "snowflake.new_item.sql_file": () => { sqlPage.ref = null; go("query"); },
};

const nativeMenusOn = () => previewShown() && !!PREVIEW_FEATURES.nativeMenus && !!nativePlatform();

// The platform the skin in force stands for, or null for the KratosForge skin.
function nativePlatform() {
  const id = typeof currentSkin === "function" ? currentSkin()?.id : null;
  return Object.hasOwn(NATIVE_PLATFORMS, id || "") ? id : null;
}

// Loads the inventory once; a render that finds it missing asks for it and draws again when it comes.
function nativeLoad() {
  if (nativeState.data || nativeState.loading) return nativeState.loading;
  nativeState.loading = rpc("native_commands_list")
    .then((r) => { nativeState.data = Array.isArray(r?.commands) ? r : { commands: [] }; })
    .catch(() => { nativeState.data = { commands: [] }; })
    .finally(() => { nativeState.loading = null; if (typeof render === "function") render(); });
  return nativeState.loading;
}

// One platform surface's commands, in the platform's own order: by top menu as first listed, then order.
function nativeMenu(platform, surface) {
  const rows = (nativeState.data?.commands || []).filter((c) => c.platform === platform && c.surface === surface);
  const groups = [];
  for (const c of rows) {
    const g = c.menu.length > 1 ? c.menu[0] : "";
    if (!groups.includes(g)) groups.push(g);
  }
  return groups.map((g) => ({ group: g, items: rows.filter((c) => (c.menu.length > 1 ? c.menu[0] : "") === g)
    .sort((a, b) => a.order - b.order || nativeName(a).localeCompare(nativeName(b))) }));
}

// The name KratosForge shows: the platform's own, from the menu path.
const nativeName = (c) => c.menu[c.menu.length - 1];

// The state a command is drawn in: its stored state, or "native_missing" when nothing here runs it.
function nativeShownState(c) {
  const s = c.kf?.state;
  if (s === "native_missing" || !NATIVE_HANDLERS[c.id]) return "native_missing";
  return s;
}

// The words beside a built command, and in its note, by state. Wording from UX (12-27).
function nativeNote(c, state) {
  const where = NATIVE_PLATFORMS[c.platform];
  const name = nativeName(c);
  if (state === "native_missing") return `Not yet in KratosForge. ${name} is in ${where}, and KratosForge doesn't have it yet.`;
  if (state === "native_partial") return c.kf.limits || "";
  if (state === "unverified") return `Not yet checked against ${where}, so it may work differently there.`;
  if (state === "cloud") return `Needs a connection to ${where}.`;
  if (state === "exclusive") return `KratosForge exclusive. ${c.kf.value || ""}`.trim();
  return "";
}

const NATIVE_MARK_TEXT = { native_partial: "Partly supported", unverified: "Not yet verified", cloud: "Needs a connection" };

// The wolf-and-forge mark (docs/brand, approved): KratosForge's own commands, beside the platform's.
function nativeExclusiveMark() {
  return h("img", { class: "native-wolf", src: "wolf-forge-emblem-32.png", width: 15, height: 15, alt: "", "aria-hidden": "true" });
}

// One menu item. The note opens under it on Enter, Space or a tap and closes on Esc or a second press; the
// item says whether it is open (aria-expanded) and which note it opens (aria-controls).
function nativeMenuItem(c) {
  const state = nativeShownState(c);
  const name = nativeName(c);
  const noteId = `native-note-${c.id.replace(/[^a-z0-9_]/g, "-")}`;
  const text = nativeNote(c, state);
  const open = nativeState.open === c.id;
  const missing = state === "native_missing";
  const toggle = () => { nativeState.open = open ? null : c.id; render(); focusNative(c.id); };
  const label = h("span", { class: "native-label" }, name);
  const item = h("button", {
    class: `native-item native-${state}`, type: "button", "data-native": c.id,
    "aria-disabled": missing ? "true" : null, "aria-expanded": text ? String(open) : null,
    "aria-controls": text ? noteId : null,
    onclick: () => (missing ? toggle() : NATIVE_HANDLERS[c.id]()),
    onkeydown: (e) => { if (e.key === "Escape" && open) { e.stopPropagation(); toggle(); } },
  }, state === "exclusive" ? nativeExclusiveMark() : null, label,
  state === "exclusive" ? h("span", { class: "sr-only" }, " (KratosForge exclusive)") : null,
  missing ? h("span", { class: "sr-only" }, " (not yet in KratosForge)") : null);
  // A built command opens its note from the mark beside it, so the button itself still runs the command.
  const mark = !missing && text ? h("button", {
    class: "native-mark", type: "button", "aria-expanded": String(open), "aria-controls": noteId,
    "aria-label": `${NATIVE_MARK_TEXT[state] || "KratosForge"}: ${name}`, "data-native-mark": c.id,
    onclick: toggle, onkeydown: (e) => { if (e.key === "Escape" && open) { e.stopPropagation(); toggle(); } },
  }, NATIVE_MARK_TEXT[state] || "KratosForge") : null;
  const doc = c.native?.doc;
  const note = open && text ? h("div", { class: "native-note", id: noteId, role: "note" },
    h("p", {}, text),
    doc && /^https:\/\//.test(doc) ? btn(`About ${name} in ${NATIVE_PLATFORMS[c.platform]}`, null, () => openLink(doc), "tool small link") : null) : null;
  return h("li", { class: "native-row" }, h("div", { class: "native-line" }, item, mark), note);
}

// Keeps focus on the item whose note opened or closed (render() redraws the page).
function focusNative(id) {
  const el = document.querySelector(`[data-native-mark="${CSS.escape(id)}"]`) || document.querySelector(`[data-native="${CSS.escape(id)}"]`);
  el?.focus();
}

// The platform's New menu for the Create page, or null when it doesn't apply.
function nativeNewMenu() {
  if (!nativeMenusOn()) return null;
  if (!nativeState.data) { nativeLoad(); return null; }
  const platform = nativePlatform();
  const groups = nativeMenu(platform, "new_item");
  if (!groups.length) return null;
  const title = NATIVE_NEW_MENU[platform];
  return h("section", { class: "native-menu", "aria-labelledby": "native-new-title" },
    h("h2", { id: "native-new-title" }, title, " ", previewTag()),
    h("p", { class: "muted" }, `${NATIVE_PLATFORMS[platform]}'s ${title} menu, in its own words and order. Greyed-out items aren't in KratosForge yet.`),
    h("div", { class: "native-groups" }, ...groups.map((g) => h("div", { class: "native-group" },
      g.group ? h("h3", {}, g.group) : null,
      h("ul", { class: "native-list", "aria-label": g.group || title }, ...g.items.map(nativeMenuItem))))));
}

// ---------- the notebook's Run menu (PR 3) ----------
// Under a platform skin, the notebook's Run tab starts with that platform's notebook commands as one menu,
// in its words and order: its own commands by top menu (a command under another, like Run cells above
// under Run all, sits indented below it), then KratosForge's own, then the ones that need a connection. A command with an
// action (actions.js) runs through runAction, so it keeps that action's checks; the rest run here.
const NATIVE_NB_HANDLERS = {
  "fabric.notebook.run_cells_above": () => runAbove(),
  "fabric.notebook.run_cells_below": () => runBelow(),
  "fabric.notebook.cancel_all": () => cancelRun(),
  "fabric.notebook.stop_session": () => restartKernel(),
  "fabric.notebook.run_selected_code": () => runSelectionText(selectedCell()) || toast("Put the cursor in a code cell to run the selected code."),
  "fabric.notebook.variables": () => toggleVariables(),
  "fabric.notebook.key_bindings": () => shortcutsDialog(),
  "fabric.notebook.version_history": () => nbVersions(),
  "fabric.notebook.prove": () => openProve(state.notebook),
  "databricks.notebook.run_all_above": () => runAbove(),
  "databricks.notebook.run_all_below": () => runBelow(),
  "databricks.notebook.interrupt": () => cancelRun(),
};

// What runs a notebook command: its action, else a handler here, else nothing (drawn greyed out).
function nativeNbRun(c) {
  if (c.kf?.action && typeof runAction === "function") return () => runAction(c.kf.action);
  return NATIVE_NB_HANDLERS[c.id] || null;
}

// The Run tab's buttons under the platform's names, where its command does what the button does
// (mockup's rename table). A button takes the platform's name only once the command is supported or
// partly supported: a name we haven't checked would claim it works the same. Anything else keeps its own.
const NATIVE_NB_RENAMES = {
  fabric: { "Run all above": "fabric.notebook.run_cells_above", "Run cell and below": "fabric.notebook.run_cells_below",
    Cancel: "fabric.notebook.cancel_all" },
  databricks: { Cancel: "databricks.notebook.interrupt", "Run cell and below": "databricks.notebook.run_all_below" },
};

function nativeLabel(label) {
  if (!nativeMenusOn()) return label;
  if (!nativeState.data) { nativeLoad(); return label; }
  const id = NATIVE_NB_RENAMES[nativePlatform()]?.[label];
  const c = id && (nativeState.data.commands || []).find((x) => x.id === id);
  return c && ["native_full", "native_partial"].includes(c.kf?.state) ? nativeName(c) : label;
}

// The menu's items, in order: [{ group }, ...commands]; a nested command has depth 1.
function nativeNbItems(platform) {
  const rows = (nativeState.data?.commands || []).filter((c) => c.platform === platform && c.surface === "notebook");
  const own = rows.filter((c) => c.kf.state !== "exclusive" && c.kf.state !== "cloud");
  const extra = rows.filter((c) => c.kf.state === "exclusive" || c.kf.state === "cloud")
    .sort((a, b) => (a.kf.state === "cloud") - (b.kf.state === "cloud") || a.order - b.order || nativeName(a).localeCompare(nativeName(b)));
  const parentOrder = (c) => {
    if (c.menu.length < 3) return [c.order, -1];
    const p = rows.find((x) => x.menu.length === 2 && x.menu[0] === c.menu[0] && x.menu[1] === c.menu[1]);
    return [p ? p.order : c.order, c.order];
  };
  const byPlace = (a, b) => { const [pa, sa] = parentOrder(a), [pb, sb] = parentOrder(b); return pa - pb || sa - sb || nativeName(a).localeCompare(nativeName(b)); };
  const groups = [];
  for (const c of own) { const g = c.menu.length > 1 ? c.menu[0] : ""; if (!groups.includes(g)) groups.push(g); }
  // Commands with no top menu (a toolbar button of their own, like Version history) come first, so none
  // reads as part of the group above it.
  groups.sort((a, b) => (a !== "") - (b !== ""));
  const out = [];
  for (const g of groups) {
    if (g) out.push({ group: g });
    out.push(...own.filter((c) => (c.menu.length > 1 ? c.menu[0] : "") === g).sort(byPlace).map((c) => ({ c, depth: c.menu.length > 2 ? 1 : 0 })));
  }
  if (extra.length) out.push({ group: "KratosForge" }, ...extra.map((c) => ({ c, depth: 0 })));
  return out;
}

// One menu item. A greyed-out one stays in the menu, reachable; choosing it says why in a toast that
// stays until closed (it has a button) and links to the platform's page.
function nativeNbMenuItem({ c, depth }) {
  const run = nativeNbRun(c);
  const state = !run || c.kf.state === "native_missing" ? "native_missing" : c.kf.state;
  const name = nativeName(c);
  const markText = state === "exclusive" ? "" : NATIVE_MARK_TEXT[state] || "";
  const doc = c.native?.doc;
  const explain = () => toast(nativeNote(c, state), false,
    doc && /^https:\/\//.test(doc) ? { action: { label: `About ${name} in ${NATIVE_PLATFORMS[c.platform]}`, run: () => openLink(doc) } } : {});
  return h("button", { class: `tool native-mi native-${state}${depth ? " native-sub" : ""}`, type: "button", "data-native": c.id,
    "aria-disabled": state === "native_missing" ? "true" : null,
    title: state === "native_missing" || state === "native_partial" || state === "unverified" ? nativeNote(c, state) : (c.kf.value || null),
    onclick: () => (state === "native_missing" ? explain() : run()) },
  state === "exclusive" ? nativeExclusiveMark() : null, h("span", { class: "native-label" }, name),
  state === "exclusive" ? h("span", { class: "sr-only" }, " (KratosForge exclusive)") : null,
  state === "native_missing" ? h("span", { class: "sr-only" }, " (not yet in KratosForge)") : null,
  markText ? h("span", { class: "native-mi-mark" }, markText) : null);
}

// The Run tab's first button under a platform skin: opens the platform's notebook commands.
function nativeRunMenuButton() {
  if (!nativeMenusOn()) return null;
  if (!nativeState.data) { nativeLoad(); return null; }
  const platform = nativePlatform();
  const items = nativeNbItems(platform);
  if (!items.length) return null;
  return h("button", { class: "tool", "aria-haspopup": "menu", "aria-expanded": "false", "data-menu-key": "native-run-menu",
    title: `${NATIVE_PLATFORMS[platform]}'s notebook commands, in its own words and order (Preview)`,
    onclick: (e) => showMenu(e.currentTarget, items.map((it) => (it.group ? { info: it.group } : nativeNbMenuItem(it)))) },
  icon("apps", 16), `${NATIVE_SHORT[platform]} commands`, icon("chevronDown", 14));
}
