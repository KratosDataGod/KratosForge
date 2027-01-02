// Where every page, command and preview flag is declared, so a new feature is added in one
// place and lands somewhere people already look. Rules (docs/ui-guidelines.md):
//   - The left rail holds at most RAIL_LIMIT pages. A new feature becomes a tab or group inside
//     an existing page; the rail grows only for a new kind of work.
//   - Every page and action registers commands, so the command bar (Ctrl+K) finds it.
//   - Nothing is in Preview (WR-1375, 2026-12-28): no feature carries a Preview tag, and only an
//     organization's policy (show_preview false) can still turn off the features listed below.
// Loaded before app.js; the functions here run only after every script has loaded.

const RAIL_LIMIT = 8;
const features = { list: [], views: {}, commands: [] };

// What a page keeps from Fabric belongs to the account that read it. A page registers how to drop it
// here, and app.js workspacesForAccount runs every one when the signed-in account changes (Sign out,
// someone else signing in, Switch organization), so nothing read for one account is shown to, or acted
// on by, the next. Here, not in app.js, because some pages load before it. A reset is passed the last
// account's key (app.js workspacesWho), which is "" the first time anyone signs in after the app starts.
const accountResets = [];
function onAccountChange(fn) { accountResets.push(fn); }

// A read still out when the account changes answers for the last account, after the resets above have
// run, so keeping that answer would bring the last account's data back. Call this before the await and
// keep the answer only while the check it returns says true. app.js workspacesWho names the account; it
// is read only when this runs, after every script has loaded.
function sameAccount() {
  const who = workspacesWho();
  return () => workspacesWho() === who;
}

// f: {id, rail?: {label, icon, order, bottom?, also?: [view ids that light this rail item]},
//     views?: {viewId: render function}, commands?: [{label, icon, keywords, run, preview}], preview?}
function registerFeature(f) {
  features.list.push(f);
  Object.assign(features.views, f.views || {});
  for (const c of f.commands || []) features.commands.push({ preview: f.preview, ...c, feature: f.id });
  const main = features.list.filter((x) => x.rail && !x.rail.bottom).length;
  if (main > RAIL_LIMIT) console.warn(`The left rail has ${main} pages; the limit is ${RAIL_LIMIT}. Put ${f.id} inside an existing page.`);
}

function railFeatures(bottom = false) {
  const list = features.list.filter((f) => f.rail && !!f.rail.bottom === bottom && (!f.preview || previewShown()))
    .sort((a, b) => a.rail.order - b.rail.order);
  return typeof skinRailSort === "function" ? skinRailSort(list) : list;  // skins.js: the skin's order, when it gives one
}

function railItem(f) {
  const view = Object.keys(f.views || {})[0];
  const lit = [view, ...(f.rail.also || [])].includes(state.view);
  const label = typeof skinRailLabel === "function" ? skinRailLabel(f) : f.rail.label;
  // The name stays the button's text, so it is the accessible name even when a short window shows icons only.
  return h("button", { class: `rail-item${lit ? " active" : ""}`, "aria-current": lit ? "page" : null, title: label, onclick: () => go(view) },
    icon(f.rail.icon, 22), h("span", { class: "rail-label" }, label));
}

// ---------- preview ----------

// The features that carried a Preview tag until every feature moved out of Preview on 2026-12-28
// (WR-1375). None shows a tag now. Pages still read this list, through previewShown(), to turn these
// off when an organization's policy sets show_preview to false; for everyone else they always show.
const PREVIEW_FEATURES = {
  skins: "Skins",
  nativeMenus: "Native menus for the platform skins",
  fabricRun: "Run in Fabric",
  schedules: "Schedules",
  sideBySide: "Side by side",
  placementAdvice: "Where-to-run advice",
  prove: "Prove this notebook",
  validate: "Validate notebook",
  notebookRuns: "Notebook runs",
  fabricEdit: "Edit Fabric notebooks on this PC",
  wizard: "New notebook wizard",
  deps: "Cell dependencies",
  practices: "Notebook best practices",
  forgeBlocks: "Forge Blocks and the Library",
  debug: "Breakpoints, variable history and watches",
  replay: "Failure replay bundles",
  inputs: "Parameters and widgets bar",
  cost: "Cost",
  capacity: "Capacity status",
  usage: "Measured usage import",
  shortcuts: "OneLake shortcuts",
  shortcutFixes: "Shortcut fixes",
  access: "OneLake access",
  history: "Table history and restore",
  health: "Table health",
  model: "Semantic model",
  ossie: "Semantic models and Apache Ossie",
  semanticView: "Semantic View files and publish steps",
  directLakeCheck: "Direct Lake fallback risk",
  modelBpa: "Semantic model best practices check",
  semanticShare: "Metrics across models",
  dataDictionary: "Data dictionary",
  tests: "Tests",
  xray: "Estate X-ray",
  optimize: "Optimize",
  itemPreview: "Item preview",
  resultViewer: "Result downloads",
  chartBuilder: "Chart builder",
  severalCharts: "Several charts per result",
  dataWrangler: "Data Wrangler",
  queryProfile: "Query profile",
  sharedSessions: "Shared notebook sessions",
  ipywidgets: "Notebook widgets",
  altair: "Altair charts in notebooks",
  mesh: "Data mesh",
  platform: "Platform",
  sourceControl: "Source control",
  workloads: "Workloads",
  incidents: "Incidents",
  incidentReports: "Incident SLA report",
  agents: "Agents",
  queue: "Queue",
  runAs: "Run as",
  dataHealth: "Data health",
  integrations: "External AI tools",
  releases: "Release records",
  lineage: "Column lineage",
  rollback: "Roll back a release",
  promote: "Promote",
  deltaPerTable: "Delta table features at publish",
  createWorkspace: "Create workspace",
  syncKeys: "Sync keys",
  varlib: "Variable library",
  quarantineReplay: "Quarantine replay",
  risk: "Risk check before a run",
  sessions: "Notebook sessions",
  environments: "Notebook environments",
  nbFormats: "Notebook import and export formats",
  profile: "Profile",
  notebookFolderPublish: "Publishing notebooks from folders",
  fabricStep: "Run the last cell on Fabric",
  popOut: "Pop-out windows",
  nbConsole: "Scratch console in notebooks",
  nbReport: "Notebook as a report",
  nbPresent: "Notebook Present mode",
  mdToolbar: "Markdown toolbar and preview",
  pipelines: "Pipelines",
  pipelineRuns: "Pipeline runs in Monitor",
  forgeActivity: "Forge Activity view in Monitor",
  cancelFabricRun: "Cancel a Fabric run",
  requestsCoreFour: "Workspace, domain and exception requests",
  trustBadges: "Endorsement",
  warehouse: "Warehouse queries",
  sqlResultViews: "Messages and Chart on the SQL page",
  sqlStatements: "Several SQL statements per run, a result for each",
  sqlParams: "Query parameters (:name and {{name}}) on the SQL page",
  sqlCompare: "Compare data",
  sqlFiles: "Open and save .sql files from the SQL page",
  sqlHistory: "Result history and pinned results on the SQL page",
  sqlGridEdit: "Edit rows in the SQL result grid, on a Fabric warehouse",
  sqlPractices: "SQL best practices",
  sqlDiagram: "Table diagram on the SQL page",
  sqlPlatforms: "The SQL page on Databricks and Snowflake warehouses",
  sqlLocal: "The SQL page on files on this PC, with no sign-in",
  bestPractices: "Best practices: checks and templates",
  updateBanner: "New build banner",
  engines: "Notebook engine picker",
  vscode: "VS Code pairing",
  syncChooser: "Merge a notebook changed in VS Code and here, cell by cell",
  runSeveral: "Run several notebooks from Home",
  itemPins: "Items pinned to Home",
  learn: "Learn",
  academy: "Academy",
  appStudio: "App Studio",
  embedStudio: "Embed Studio (Power BI)",
  kfEnvironment: "KratosForge Environment",
  platformParity: "Platform parity",
  editions: "Editions",
  ucVolumes: "Unity Catalog volumes on this PC",
  ucCatalog: "Unity Catalog in Workspaces",
  dbxCompute: "Databricks compute",
  dbxJobs: "Databricks jobs in Workspaces",
  sfMonitor: "Snowflake tasks, dynamic tables and loads",
  sfCompute: "Snowflake compute",
  findPlatforms: "Tables and items on every platform in Find (Ctrl+K)",
  deployPreview: "Deploy preview",
};

// False only when the organization's policy turns the listed features off: people can't hide them
// themselves any more (show_preview isn't a setting they can change, app_settings.USER_KEYS).
function previewShown() {
  return state.settings?.show_preview?.value !== false;
}

// No feature carries a Preview tag any more, so this is nothing; h() leaves a null child out.
function previewTag() {
  return null;
}

// The node, or null for a listed feature while the organization's policy turns those off.
function preview(id, node) {
  if (PREVIEW_FEATURES[id] && !previewShown()) return null;
  return node;
}

// Core steps that stay visible even when the organization's policy turns the listed features off:
// they use previewMarked, which never hides anything (Settings leaves them out of what policy turns off).
const PREVIEW_ALWAYS_SHOWN = ["promote", "syncKeys", "varlib", "quarantineReplay", "risk", "vscode", "createWorkspace"];

// The node as it is, whatever the policy says: no tag any more, and never hidden.
function previewMarked(id, node) {
  return node;
}

// A Fabric-run button, as it is: Run in Fabric no longer carries a tag either.
function fabricMarked(inFabric, node) {
  return node;
}

// A small "Learn more" link to a section of the user guide.
function learnMore(anchor, label = "Learn more") {
  return h("a", { href: "#", class: "learn-more", onclick: (e) => {
    e.preventDefault();
    attempt(() => invoke("open_doc", { page: `user-guide.md${anchor ? `#${anchor}` : ""}` }), "Could not open the guide");
  } }, label);
}

// A link to a docs page section the engine names, like a best-practice finding's url
// ("sql-best-practices.md#sq002"). open_doc refuses anything that isn't a docs page.
function docLink(page, label) {
  return h("a", { href: "#", class: "learn-more", onclick: (e) => {
    e.preventDefault();
    attempt(() => invoke("open_doc", { page }), "Could not open the guide");
  } }, label);
}

// "How this works": the panel beside a page or tab that says what it reads, what it changes and where
// its results go, then links to its section of the guide. It folds to its title, remembered on this
// PC. Every new page or tab gets one (docs/ui-guidelines.md); withHowItWorks puts it on the right,
// or under the content in a narrow window. With explanations on request, the page's own panel opens from
// the title bar's info button and any other starts folded to its title where it is.
function howItWorks(id, { reads, changes, results, more = [], anchor }) {
  const part = (title, text) => (text ? h("div", { class: "how-part" }, h("b", {}, title), h("p", {}, text)) : null);
  return foldable(`how.${id}`, h("h2", {}, "How this works"),
    h("div", { class: "how-body" }, part("What it reads", reads), part("What it changes", changes),
      part("Where results go", results), ...more.map(([title, text]) => part(title, text)), anchor ? learnMore(anchor) : null),
    { cls: "card pad how-it-works", start: layoutChoice("ui_explanations") === "on_request" });
}

function withHowItWorks(main, panel) {
  return h("div", { class: "with-how" }, h("div", { class: "with-how-main" }, main), panel);
}

// ---------- Settings > Appearance > Layout ----------

// Two choices (app_settings ui_explanations, ui_density) that change how every page shows the same
// things, as classes on <body>; styles.css does the rest. Nothing is hidden for good: with
// explanations "on request" (the default), a page's How this works panel and its one-line explanation
// (pageIntro) open as a drawer from the title bar's info button. (ui_preview_marks chose tags or dots
// for Preview features; with nothing in Preview it is no longer shown.)
const LAYOUT_CHOICES = {
  // Shown under Skin in Appearance (settings.js), not with the layout choices.
  ui_color_mode: ["Color mode", "Light or dark. Follow the skin uses the skin's own mode, which is light for KratosForge. Your organization can set it for everyone.",
    [["skin", "Follow the skin"], ["light", "Light"], ["dark", "Dark"]]],
  ui_explanations: ["Explanations", "Each page's one-line explanation and How this works panel: what it reads, what it changes and where results go.",
    [["beside", "Beside the page"], ["on_request", "On request"]]],
  ui_density: ["Density", "Spacing in tables, lists and toolbars.", [["comfortable", "Comfortable"], ["compact", "Compact"]]],
  learn_mode: ["Learning guidance", "Expert shows findings, their About link and Dismiss. Professional, the default, adds a line on why each finding matters, with Explain and Show example when you want them. Guided opens the explanation, adds the Learn lesson that covers each finding and suggests your next lesson on Learn. A preference only: checks and your organization's rules are the same at every level.",
    [["expert", "Expert"], ["professional", "Professional"], ["guided", "Guided"]]],
  // GD-08: a level for one subject, under Learning guidance. Same follows it.
  learn_mode_sql: ["SQL guidance", "Beside SQL best-practice findings, on the SQL and warehouse pages. Same follows Learning guidance.",
    [["same", "Same"], ["expert", "Expert"], ["professional", "Professional"], ["guided", "Guided"]]],
  learn_mode_notebooks: ["Notebook guidance", "Beside notebook best-practice findings. Same follows Learning guidance.",
    [["same", "Same"], ["expert", "Expert"], ["professional", "Professional"], ["guided", "Guided"]]],
};
const LAYOUT_DEFAULTS = { ui_explanations: "on_request", learn_mode: "professional", learn_mode_sql: "same", learn_mode_notebooks: "same" };  // as app_settings.DEFAULTS; others: the first choice
const layoutChoice = (key) => state.settings?.[key]?.value || LAYOUT_DEFAULTS[key] || LAYOUT_CHOICES[key][2][0][0];
const howView = { open: null };  // the view the drawer was opened on

function applyAppearance() {
  const body = document.body;
  body.classList.toggle("explain-on-request", layoutChoice("ui_explanations") === "on_request");
  body.classList.toggle("density-compact", layoutChoice("ui_density") === "compact");
  if (typeof applySkin === "function") applySkin();  // skins.js
  syncHowToggle();
}

// A page's one-line explanation under its title. With explanations on request it leaves the page and
// opens at the top of the info drawer. Facts about what's open (counts, owners, status) stay plain
// "sub" lines: only what explains the page goes here.
function pageIntro(...children) {
  return h("p", { class: "sub page-intro" }, ...children);
}

// The page's own panel. Home's cards, the notebook's side panes and query results keep theirs in place.
const HOW_IN_PLACE = ".ready, .xray, .explorer-content, .validate-how, .warehouse-how, .dialog";
function howPanel() {
  return [...document.querySelectorAll("#view .how-it-works")].find((p) => !p.closest(HOW_IN_PLACE));
}

// The drawer's copy of the page's explanation, first in the panel. A page with an explanation and no
// panel gets a panel of its own for it. Learn more stays on the panel's own link.
function howIntro() {
  const intro = document.querySelector("#view .page-intro");
  let panel = howPanel();
  if (!intro) {
    if (panel?.classList.contains("how-intro-only")) panel.remove();
    return howPanel();
  }
  // A tab that draws its own panel after the page's explanation got one of its own: that one goes.
  if (panel && !panel.classList.contains("how-intro-only")) document.querySelectorAll("#view .how-intro-only").forEach((p) => p.remove());
  if (!panel) {
    panel = h("section", { class: "card pad how-it-works how-intro-only" }, h("h2", {}, "About this page"));
    (intro.closest(".page") || document.getElementById("view")).append(panel);
  }
  const copy = intro.cloneNode(true);
  copy.querySelectorAll(".learn-more, .preview-tag").forEach((el) => el.remove());
  // A panel of its own takes the explanation's Learn more link (the page's own, so it still works).
  const link = panel?.classList.contains("how-intro-only") || !panel ? intro.querySelector(".learn-more") : null;
  const text = copy.textContent.trim();
  let about = panel.querySelector(":scope > .how-about");
  if (about?.textContent !== text) {
    about?.remove();
    about = h("p", { class: "how-about" }, text);
    if (panel.classList.contains("how-intro-only")) panel.querySelector(":scope > h2").after(about);
    else panel.prepend(about);
  }
  if (link) panel.append(link);
  return panel;
}

// Shows the info button while the page has a panel or an explanation to open, and keeps the drawer
// on the page it was opened on: a re-render puts it on the new copy of the panel, another page closes it.
function syncHowToggle() {
  const toggle = document.getElementById("how-toggle");
  if (!toggle) return;
  const panel = document.body.classList.contains("explain-on-request") ? howIntro() : null;
  if (!panel) document.querySelectorAll("#view .how-intro-only").forEach((p) => {
    // The page's own Learn more goes back under its title with the line it came from.
    const link = p.querySelector(":scope > .learn-more");
    if (link) document.querySelector("#view .page-intro")?.append(link);
    p.remove();
  });
  document.querySelectorAll("#view .how-page").forEach((p) => p !== panel && p.classList.remove("how-page"));
  panel?.classList.add("how-page");
  toggle.hidden = !panel;
  if (howView.open && (!panel || howView.open !== state.view)) setHowDrawer(false);
  else if (howView.open && !panel.classList.contains("how-shown")) panel.classList.add("how-shown");
}

function setHowDrawer(open) {
  document.querySelectorAll(".how-it-works.how-shown").forEach((p) => p.classList.remove("how-shown"));
  const panel = open ? howIntro() : null;
  panel?.classList.add("how-shown");
  howView.open = panel ? state.view : null;
  document.body.classList.toggle("how-open", !!panel);
  document.getElementById("how-toggle")?.setAttribute("aria-expanded", String(!!panel));
}

function initAppearance() {
  const toggle = document.getElementById("how-toggle");
  if (!toggle) return;
  toggle.addEventListener("click", () => setHowDrawer(!howView.open));
  // Escape closes the drawer, unless a dialog or menu is open: that Escape is theirs.
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && howView.open && !document.querySelector(".overlay, #menu")) setHowDrawer(false);
  });
  let queued = false;
  new MutationObserver((records) => {
    // A code editor's own changes (typing, a notebook cell's editor coming and going as it scrolls,
    // notebook.js) never add or remove a page's explanation: each sync searches the whole page, which in
    // a long notebook took ~10 ms a frame while scrolling (WR-134).
    if (queued || records.every((r) => r.target.closest?.(".cells .editor, .cm-editor"))) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; syncHowToggle(); });
  }).observe(document.getElementById("view"), { childList: true, subtree: true });
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initAppearance);
else initAppearance();

// ---------- keyboard shortcuts ----------

// One registry of keyboard shortcuts. The Keyboard shortcuts dialog ("?", the command bar, Settings >
// Help and about) lists whatever is registered, so a feature that adds keys adds them here once and
// they can't go missing from the list:
//
//   registerShortcuts("Notebook", [{ keys: ["Shift+Enter"], label: "Run the cell and select the next one",
//     when: () => state.view === "notebook" }]);
//
// keys: what to press, each a combination written with "+" ("Ctrl+K"); several mean "any of these".
// label: what it does. when (optional): list it only while this returns true.
// An entry with an id is also matched by isShortcut(e, id): match lists KeyboardEvent.key values and
// mod means Ctrl (or Cmd) is held, alt that Alt is. The app-wide handlers in app.js read their keys that way.
const shortcutRegistry = [];

function registerShortcuts(group, list) {
  // Copied with its getters, so keys people can change (a notebook's command mode, editorprefs.js) read as they are now.
  for (const s of list) shortcutRegistry.push(Object.defineProperties({ group }, Object.getOwnPropertyDescriptors(s)));
}

// The keys that work everywhere in the window (app.js handles each through isShortcut).
registerShortcuts("Anywhere", [
  { id: "palette", keys: ["Ctrl+K"], match: ["k"], mod: true,
    label: "Open the command bar: find a page, action, notebook, workspace or entity. While you edit a Markdown cell with its toolbar, Ctrl+K adds a link instead" },
  { id: "shortcuts", keys: ["?"], match: ["?"], label: "Show this list (when you aren't typing in a box)" },
  { id: "close", keys: ["Esc"], match: ["Escape"],
    label: "Close the command bar, a menu, a dialog or the activity tray, then go back to where you were" },
]);
registerShortcuts("Moving around", [
  { id: "focus", keys: ["Tab"], match: ["Tab"],
    label: "Move to the next control (Shift+Tab: the previous one). In a dialog, it stays inside the dialog" },
  { id: "open", keys: ["Enter", "Space"], match: ["Enter", " "],
    label: "Open the row or card that has focus, such as a notebook, run or workload" },
  // app.js navKey: not while typing in a box or with a dialog open.
  { id: "history", keys: ["Alt+Left", "Alt+Right"], match: ["ArrowLeft", "ArrowRight"], alt: true, label: "Go back or forward to the page you were on (not while typing in a box)" },
]);
registerShortcuts("Menus and tabs", [
  { id: "menu", keys: ["Up", "Down", "Home", "End"], match: ["ArrowDown", "ArrowUp", "Home", "End"],
    label: "Move through an open menu. Enter picks the item" },
  { id: "tabs", keys: ["Left", "Right", "Home", "End"], match: ["ArrowLeft", "ArrowRight", "Home", "End"],
    label: "On a tab: move to the previous, next, first or last tab" },
]);

// Whether a key press is the registered shortcut with this id. Without mod, held modifiers are left
// to the handler.
function isShortcut(e, id) {
  const s = shortcutRegistry.find((x) => x.id === id);
  if (!s?.match || (s.mod && !(e.ctrlKey || e.metaKey)) || (s.alt && !e.altKey)) return false;
  const key = String(e.key || "");
  return s.match.some((k) => (k.length === 1 ? key.toLowerCase() === k : key === k));
}

// The SQL a text box's Run should use, as in SSMS: the selected text when there is some, otherwise all of it.
function boxChosenText(box) {
  const { value, selectionStart: from, selectionEnd: to } = box;
  return to > from && value.slice(from, to).trim() ? value.slice(from, to) : value;
}

const RUN_BOX_TIP = { title: "Run the selected text, or all of it when nothing is selected (F5 or Ctrl+Enter)", "aria-keyshortcuts": "F5 Control+Enter" };

// Run keys for a SQL text box: F5 or Ctrl+Enter call run().
function isRunKey(e) {
  return (e.key === "F5" && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey)
    || (e.key === "Enter" && (e.ctrlKey || e.metaKey));
}

// Whether focus is in a box someone types in, where a plain "?" must stay a character.
function typingIn(el) {
  return !!el && (["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || !!el.isContentEditable
    || !!el.closest?.(".cm-editor"));
}

// The shortcuts to list now, by group, in the order they were registered.
function shortcutGroups() {
  const shown = shortcutRegistry.filter((s) => {
    try { return !s.when || s.when(); } catch { return false; }
  });
  return [...new Set(shown.map((s) => s.group))].map((group) => [group, shown.filter((s) => s.group === group)]);
}

function shortcutsDialog() {
  const keys = (s) => h("td", { class: "kbd-keys" }, ...s.keys.flatMap((combo, i) => [
    i ? h("span", { class: "muted-text" }, "/") : null,
    ...combo.split(/(?<=.)\+(?=.)/).flatMap((k, j) => [j ? h("span", { class: "muted-text" }, "+") : null, h("kbd", {}, k)])]));
  const groups = shortcutGroups();
  const body = h("div", { class: "scroll shortcuts-list" },
    ...groups.map(([group, list]) => h("section", {}, h("h3", {}, group),
      h("table", { class: "list" }, h("tbody", {},
        list.map((s) => h("tr", { "data-shortcut": s.id || null }, keys(s), h("td", {}, s.label))))))),
    h("p", { class: "text" }, "The notebook editor has more keys of its own, such as running a cell or adding one: ",
      h("a", { href: "#", class: "learn-more", onclick: (e) => {
        e.preventDefault();
        attempt(() => invoke("open_doc", { page: "notebooks.md#editing" }), "Could not open the guide");
      } }, "see the notebook guide"), "."),
    h("p", { class: "text" }, learnMore("keyboard-shortcuts", "Keyboard shortcuts in the user guide")));
  showDialog("Keyboard shortcuts", body, [btn("Close", null, closeDialog, "tool primary")]);
}

// Zoom is WebView2's own (tauri.conf.json zoomHotkeysEnabled), so these keys aren't in the app-wide table
// that app.js reads: listed here for people to find (PB-063).
registerShortcuts("Window", [
  { keys: ["Ctrl+=", "Ctrl+-", "Ctrl+0"], label: "Make everything bigger or smaller, or back to 100% (Ctrl+mouse wheel too). Every page still fits at 200%" },
]);

// ---------- command bar (Ctrl+K) ----------

const palette = { notebooks: null, selected: 0, opener: null, scope: "all" };

// Tables and items on every platform (Preview, find-lists.js), with Preview shown and find_platforms not off.
function findPlatformsOn() {
  return previewShown() && !!PREVIEW_FEATURES.findPlatforms && typeof findHits === "function"
    && state.settings?.find_platforms?.value !== false;  // Settings > Preview features, or IT's find_platforms
}

// Everything the bar can find for this text: commands, then notebooks, workspaces and entities, then (Preview,
// find-lists.js) tables and items in the lists this PC has read from Fabric, Databricks and Snowflake. Each row
// has a scope, one of the bar's chips (FIND_SCOPES): `scope` keeps only its rows.
function paletteItems(text, scope = palette.scope) {
  const platforms = findPlatformsOn();
  if (!platforms) scope = "all";
  const q = text.trim().toLowerCase();
  const hit = (...parts) => !q || parts.join(" ").toLowerCase().includes(q);
  const items = [];
  for (const f of railFeatures().concat(railFeatures(true))) {
    if (hit("go to", f.rail.label)) items.push({ group: "Pages", scope: "pages", label: f.rail.label, icon: f.rail.icon, run: () => go(Object.keys(f.views)[0]) });
  }
  // The skin's primary and bar commands for this page come first, under the skin's names (skins.js).
  const placed = typeof skinPlacedCommands === "function" ? skinPlacedCommands(state.view) : [];
  const rank = (c) => (placed.includes(c.action) ? placed.indexOf(c.action) : placed.length);
  const actions = [];
  for (const c of features.commands) {
    if (c.preview && !previewShown()) continue;
    if (c.when && !c.when()) continue;
    if (hit(c.label, c.keywords || "")) actions.push(c);
  }
  actions.sort((x, y) => rank(x) - rank(y));  // stable: definition order otherwise
  for (const c of actions) items.push({ group: "Actions", scope: "pages", label: c.label, icon: c.icon || "flash", run: c.run });
  if (q) {
    for (const n of (palette.notebooks || []).filter((n) => hit(n.name)).slice(0, 6)) {
      items.push({ group: "Notebooks", scope: "pc", label: n.name, icon: "notebook", run: () => openNotebook(n.name) });
    }
    for (const ws of (state.workspaces || []).filter((w) => hit(w.displayName)).slice(0, 6)) {
      items.push({ group: "Workspaces", scope: "fabric", label: ws.displayName, icon: "workspace", run: () => openWorkspace(ws) });
    }
    for (const e of (state.meta?.project?.entities || []).filter((e) => hit(e.name)).slice(0, 6)) {
      items.push({ group: "Entities", scope: "pc", label: e.name, icon: "table", run: () => openEntity(e.name) });
    }
    if (platforms) {
      for (const p of Object.keys(FIND_PLATFORMS)) items.push(...findHits(p, text, scope === p ? FIND_ONE_PLATFORM : FIND_PER_GROUP));
    }
    items.push({ group: "Filter", scope: "pages", label: `Show only items matching "${text.trim()}" on this page`, icon: "dataFunnel",
      run: () => { state.query = text.trim(); syncSearchBox(); render(); } });
  }
  return scope === "all" ? items : items.filter((it) => it.scope === scope);
}

// Below the list (Preview): what the bar searches, when each platform's lists were read, and Read lists again.
function paletteFoot(redraw) {
  const times = findReadTimes();
  const shown = Object.entries(times).map(([p, at]) => h("span", { class: "palette-read" }, `${FIND_PLATFORMS[p].place}: ${relTime(at)}`));
  const again = times.databricks || times.snowflake;
  return h("div", { class: "palette-foot" },
    h("span", { class: "grow" }, shown.length ? "Searches the lists this PC already read. Nothing is sent as you type."
      : "Tables show here once you've opened them in the OneLake catalog, Unity Catalog or Snowflake under Workspaces."),
    ...shown,
    again ? btn(findLists.reading ? "Reading…" : "Read lists again", null, () => findReadAgain(redraw), "tool outline small",
      { disabled: findLists.reading || null, title: "Reads the Unity Catalog and Snowflake lists again, as their pages do. No cluster or warehouse starts." }) : null);
}

// A modal dialog: focus moves in, Tab stays in, Escape closes it and focus goes back to where it was.
function openPalette(initial = "") {
  // Not over another dialog: Ctrl+K there would leave two modals, with focus trapped in the one behind.
  if (document.getElementById("dialog-root")?.childElementCount) return;
  const opener = document.getElementById("palette") ? palette.opener : document.activeElement;
  palette.opener = opener;
  closeMenu();
  const platforms = findPlatformsOn();
  if (!document.getElementById("palette")) palette.scope = "all";
  const input = h("input", { type: "text", value: initial,
    placeholder: platforms ? "Find a page, command, table or item" : "Search pages, actions, notebooks, workspaces and entities",
    "aria-label": "Command bar", role: "combobox", "aria-expanded": "true", "aria-autocomplete": "list",
    "aria-controls": "palette-list" });
  const list = h("div", { class: "palette-list", id: "palette-list", role: "listbox", "aria-label": "Results" });
  const scopes = platforms ? h("div", { class: "palette-scopes", role: "group", "aria-label": "Where to find" }) : null;
  const foot = platforms ? h("div", { class: "palette-foot-box" }) : null;
  const close = () => {
    const open = document.getElementById("palette");
    if (!open) return;
    open.remove();
    palette.opener = null;
    if (opener?.isConnected && typeof opener.focus === "function") opener.focus();
  };
  const draw = () => {
    const items = paletteItems(input.value);
    palette.selected = Math.min(palette.selected, Math.max(0, items.length - 1));
    let group = null;
    // Typed text always offers the page filter, so the list is never empty: say nothing matched when it is all there is.
    const platform = platforms ? FIND_PLATFORMS[palette.scope] : null;
    const empty = !items.every((it) => it.group === "Filter") ? []
      : [h("div", { class: "palette-empty" }, platform && !input.value.trim() ? `Type to find a table or item on ${platform.label}.` : "Nothing matches. Try fewer letters.")];
    list.replaceChildren(...empty, ...items.flatMap((it, i) => {
      const head = it.group !== group ? h("div", { class: "palette-group" }, (group = it.group)) : null;
      const row = h("button", { class: `palette-item${i === palette.selected ? " on" : ""}`, role: "option",
        id: `palette-item-${i}`, "aria-selected": String(i === palette.selected),
        title: it.alt ? `Enter: Open. Shift+Enter: ${it.alt.label}` : null,
        onmousemove: () => { if (palette.selected !== i) { palette.selected = i; draw(); } },
        onclick: () => { close(); it.run(); } }, icon(it.icon, 16), h("span", { class: "palette-label" }, it.label),
      it.detail ? h("span", { class: "palette-detail" }, it.detail) : null,
      it.platform ? h("span", { class: "pill-s neu palette-platform" }, FIND_PLATFORMS[it.platform].label) : null);
      // The second action is for the mouse; from the keyboard it's Shift+Enter, which the row's title says.
      const line = it.alt ? h("div", { class: "palette-row", role: "none" }, row,
        h("button", { class: "tool small link palette-alt", tabindex: "-1", "aria-hidden": "true",
          onclick: () => { close(); it.alt.run(); } }, it.alt.label)) : row;
      return head ? [head, line] : [line];  // replaceChildren would print a null as the text "null"
    }));
    scopes?.replaceChildren(...FIND_SCOPES.map(([id, label]) => h("button", { type: "button", class: `chip${palette.scope === id ? " on" : ""}`,
      "aria-pressed": String(palette.scope === id),
      onclick: () => { palette.scope = id; palette.selected = 0; draw(); input.focus(); } }, label)));
    foot?.replaceChildren(paletteFoot(() => { if (box.isConnected) draw(); }));
    list.querySelector(".on")?.scrollIntoView({ block: "nearest" });
    // Focus stays in the box; a screen reader follows the highlighted result through aria-activedescendant.
    if (items.length) input.setAttribute?.("aria-activedescendant", `palette-item-${palette.selected}`);
    else input.removeAttribute?.("aria-activedescendant");
    return items;
  };
  input.addEventListener("input", () => { palette.selected = 0; draw(); });
  input.addEventListener("keydown", (e) => {
    const items = paletteItems(input.value);
    if (e.key === "ArrowDown") { e.preventDefault(); palette.selected = Math.min(items.length - 1, palette.selected + 1); draw(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); palette.selected = Math.max(0, palette.selected - 1); draw(); }
    else if (e.key === "Enter" && e.shiftKey && items[palette.selected]?.alt) { e.preventDefault(); close(); items[palette.selected].alt.run(); }
    else if (e.key === "Enter" && items[palette.selected]) { e.preventDefault(); close(); items[palette.selected].run(); }
  });
  document.getElementById("palette")?.remove();  // reopening keeps the first opener
  const box = h("div", { id: "palette", class: "palette-overlay", onmousedown: (e) => { if (e.target === box) close(); },
    onkeydown: (e) => {
      if (e.key === "Tab") trapFocus(e, box);
      // One Escape closes one thing, not the activity tray behind it too.
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    } },
    h("div", { class: "palette", role: "dialog", "aria-modal": "true", "aria-label": "Command bar" },
      h("label", { class: "palette-input" }, icon("search", 18), input, h("kbd", {}, "Esc")), ...[scopes, list, foot].filter(Boolean)));
  document.body.append(box);
  palette.selected = 0;
  draw();
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
  // Notebook names come from the engine; the list redraws when they arrive.
  rpc("list_notebooks").then((n) => { palette.notebooks = n || []; if (box.isConnected) draw(); }).catch(() => {});
}

// The top bar's box shows the page filter, if any, and opens the command bar.
function syncSearchBox() {
  const box = document.getElementById("search");
  if (!box) return;
  box.value = state.query || "";
  document.querySelector(".search")?.classList.toggle("filtering", !!state.query);
}

// Back and Forward (UX-008; app.js keeps the history), also on Alt+Left and Alt+Right.
registerFeature({
  id: "navigation",
  commands: [
    { label: "Go back", icon: "history", keywords: "back previous page history alt+left", run: () => navBack(), when: () => navCan(-1) },
    { label: "Go forward", icon: "chevronRight", keywords: "forward next page history alt+right", run: () => navForward(), when: () => navCan(1) },
  ],
});
