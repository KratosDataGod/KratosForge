// App Studio > Fabric App (Preview, WR-775): the view from the approved mockup (Chris's card tap 2026-12-04).
// Pick a Microsoft Fabric App project (a Rayfin project) on this PC: its settings, preflight for where it
// deploys, the tools on this PC, and a deploy dry run. Opening a folder and the checks run nothing. The
// project's own Rayfin CLI (tools, install, sign-in, dry run) runs only after the person trusts the folder,
// and only from a click here (fabricapps_service.py). Nothing here deploys.

const asFab = { focus: "", folder: "", got: null, appTools: null, apps: null, template: "todoapp", name: "", kind: "unknown", tools: null, workspaces: null, workspace: "", plan: null, deployed: null, deployTo: [], busy: "", log: "" };
const AS_FAB_KINDS = [["unknown", "Not chosen"], ["capacity", "Fabric capacity or trial"], ["pro", "Power BI Pro"]];
const AS_FAB_LEVEL = { error: "Error", warning: "Warning", info: "Info" };
// Keyboard focus survives a re-render: the control with the same data-fab-focus key gets it back, or, when
// that control is gone (the trust banner after trusting), the next place to work.
const AS_FAB_FOCUS_NEXT = { trust: "tools", open: "setup", another: "folder" };

function appStudioFabricOpen() {
  appStudio.fabric = true;
  render();
}

function appStudioFabricLeave() {
  appStudio.fabric = false;
  render();
}

async function appStudioFabricLoad(folder, kind = asFab.kind) {
  const got = await attempt(() => rpc("fabricapps_open", { folder, workspace_kind: kind }), "Couldn't open the app");
  if (!got) return false;
  Object.assign(asFab, { folder: got.folder, got, kind, plan: kind === asFab.kind ? asFab.plan : null });
  return true;
}

async function renderAppStudioFabric() {
  const key = asFab.focus || document.activeElement?.getAttribute?.("data-fab-focus") || "";
  asFab.focus = "";
  const back = h("a", { href: "#", class: "small", onclick: (e) => { e.preventDefault(); appStudioFabricLeave(); } }, "App Studio");
  const body = h("div", { class: "as-body" });
  const page = h("div", { class: "page appstudio as-fabric" },
    h("div", { class: "page-head" }, h("div", {}, back,
      h("h1", {}, asFab.got ? `${asFab.got.manifest.identity.name} ` : "Fabric App ", previewTag()),
      pageIntro(asFab.got ? `${asFab.got.folder} · Rayfin project${asFab.got.manifest.template.name ? ` · template ${asFab.got.manifest.template.name}` : ""}`
        : "Open a Microsoft Fabric App project on this PC: its settings, the checks Fabric would fail at deploy, the tools here and a deploy dry run.")),
    asFab.got ? h("div", { class: "head-actions" },
      btn("Open another folder", "folderOpen", () => { Object.assign(asFab, { got: null, tools: null, plan: null, log: "" }); render(); }, "tool outline", { "data-fab-focus": "another" }),
      btn("Check again", "sync", async () => { if (await appStudioFabricLoad(asFab.folder)) render(); }, "tool outline", { "data-fab-focus": "check" })) : null),
    withHowItWorks(body, howItWorks("appStudioFabric", {
      reads: "The app's rayfin folder, package.json files and TypeScript sources on this PC; with a trusted project, its Rayfin CLI's sign-in and a dry run that reads the chosen workspace from Fabric.",
      changes: "Nothing until you trust the project. Install packages adds its node_modules folder; Sign in keeps Rayfin's own sign-in. Nothing here deploys.",
      results: "This page.",
    })));
  setView(page);
  if (!asFab.got) fill(body, appStudioFabricNew(), appStudioFabricPicker());
  else {
    fill(body, appStudioFabricTrustBanner(), h("div", { class: "as-fab-row" }, appStudioFabricSetup(), appStudioFabricPreflight()),
      h("div", { class: "as-fab-row" }, appStudioFabricTools(), appStudioFabricDryRun()));
  }
  const find = (k) => (k ? page.querySelector(`[data-fab-focus="${k}"]`) : null);
  const target = find(key) || find(AS_FAB_FOCUS_NEXT[key]);
  if (target && !target.disabled) target.focus();
}

// New Fabric App (WR-777): a starting point and a name; KratosForge makes the app in its own folder with its own
// Rayfin CLI, installs exactly the pinned packages and opens it. No folder to pick, no terminal.
async function appStudioFabricLoadApps() {
  asFab.apps = await rpc("fabricapps_apps").catch(() => ({ templates: [], apps: [], tools: { ready: false }, failed: true }));
  if (state.view === "appStudio" && appStudio.fabric && !asFab.got) render();
}

async function appStudioFabricMake() {
  const name = asFab.name.trim();
  if (asFab.busy || !name) return;
  asFab.busy = "make";
  asFab.focus = "make";
  asFab.log = `Making ${name} and installing its packages (scripts off)…`;
  render();
  const got = await attempt(() => rpc("fabricapps_create_app", { name, template: asFab.template }), "Couldn't make the app");
  asFab.busy = "";
  asFab.log = got ? (got.installed ? `${got.name} is ready.` : `${got.name} was made, but its packages didn't install. ${got.problem}`) : "";
  asFab.apps = null;
  if (got) {
    asFab.name = "";
    if (await appStudioFabricLoad(got.folder)) { render(); return appStudioFabricLoadTools(); }
  }
  render();
}

function appStudioFabricNew() {
  const a = asFab.apps;
  if (!a) { appStudioFabricLoadApps(); return h("section", { class: "card pad" }, h("p", { class: "muted-text" }, "Reading your Fabric Apps…")); }
  const ready = !!asFab.appTools?.ready || !!a.tools?.ready;
  const pick = (id) => { asFab.template = id; asFab.focus = `tpl-${id}`; render(); };
  const tiles = h("div", { class: "as-fab-templates", role: "radiogroup", "aria-label": "Starting point" }, a.templates.map((t) =>
    h("button", { type: "button", role: "radio", "aria-checked": String(asFab.template === t.id), tabindex: asFab.template === t.id ? "0" : "-1",
      class: `as-fab-template${asFab.template === t.id ? " selected" : ""}`, "data-fab-focus": `tpl-${t.id}`, onclick: () => pick(t.id),
      onkeydown: (e) => {
        const ids = a.templates.map((x) => x.id);
        const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (step) { e.preventDefault(); pick(ids[(ids.indexOf(asFab.template) + step + ids.length) % ids.length]); }
      } },
    h("b", {}, t.label), h("span", { class: "muted-text small" }, t.text))));
  const name = h("input", { "aria-label": "App name", "data-fab-focus": "appname", value: asFab.name, maxlength: "60", placeholder: "Santa Tracker",
    oninput: (e) => { asFab.name = e.target.value; make.disabled = !ready || !!asFab.busy || !asFab.name.trim(); } });
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); appStudioFabricMake(); } });
  const make = btn("Make the app", "add", appStudioFabricMake, "tool primary", { disabled: !ready || !!asFab.busy || !asFab.name.trim(), "data-fab-focus": "make" });
  const yours = a.apps.length ? h("section", { class: "as-fab-yours", "aria-label": "Your Fabric Apps" }, h("h3", {}, "Your Fabric Apps"),
    h("ul", { class: "as-fab-app-list" }, a.apps.map((app) => h("li", {}, h("b", {}, app.name),
      h("span", { class: "muted-text small" }, (a.templates.find((t) => t.id === app.template)?.label || app.template) + (app.installed ? "" : " · packages not installed")),
      btn("Open", "folderOpen", async () => { if (await appStudioFabricLoad(app.folder)) { render(); appStudioFabricLoadTools(); } }, "tool small outline", { "aria-label": `Open ${app.name}` }))))) : null;
  return h("section", { class: "card pad as-fab-new" }, h("h2", {}, "Start a new Fabric App"),
    ready ? null : appStudioFabricAppTools(),
    tiles,
    h("label", { class: "field grow" }, "App name", name),
    h("div", { class: "row" }, make),
    h("p", { class: "muted-text small" }, "KratosForge keeps the app's files itself and installs exactly the packages pinned for that starting point, with package scripts off. Nothing changes in Fabric."),
    asFab.log && !asFab.got ? h("pre", { class: "as-fab-log", "aria-live": "polite" }, asFab.log) : null,
    yours);
}

function appStudioFabricPicker() {
  const input = h("input", { "aria-label": "App folder", "data-fab-focus": "folder", value: asFab.folder, spellcheck: "false", placeholder: "C:\\Users\\you\\source\\my-app" });
  const open = async () => { if (input.value.trim() && await appStudioFabricLoad(input.value.trim())) render(); };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); open(); } });
  return h("section", { class: "card pad" }, h("h2", {}, "Open a Fabric App made elsewhere"),
    h("p", { class: "muted-text" }, "Pick the folder that holds the app (the one with a rayfin folder in it). Opening it reads its settings and runs nothing."),
    h("label", { class: "field grow" }, "App folder", folderField(input, "the app folder")),
    h("div", { class: "row" }, btn("Open", "folderOpen", open, "tool primary", { "data-fab-focus": "open" })));
}

function appStudioFabricTrustBanner() {
  if (asFab.got.trusted) return null;
  return h("div", { class: "callout warn as-fab-trust" }, icon("warning", 20),
    h("span", {}, "This project's Rayfin CLI comes with the project, so KratosForge runs it only after you trust this folder. Reading its settings and the checks below run nothing."),
    btn("Trust this project…", null, appStudioFabricTrust, "tool outline", { "data-fab-focus": "trust" }));
}

async function appStudioFabricTrust() {
  const ok = await confirmDialog("Trust this project?",
    "KratosForge will run tools from this project's own node_modules folder (its Rayfin CLI), which came from the npm registry when the project was installed. Trust only a project you or your team made.",
    "Trust this project", { items: [asFab.got.folder] });
  if (!ok) return;
  const got = await attempt(() => rpc("fabricapps_trust", { folder: asFab.folder }), "Couldn't trust the project");
  if (got && await appStudioFabricLoad(asFab.folder)) { render(); appStudioFabricLoadTools(); }
}

function appStudioFabricSetup() {
  const m = asFab.got.manifest;
  const a = m.auth;
  const sources = m.sources.length ? m.sources.map((s) => `${s.name} (${s.type.replace("fabric-", "")}, ${s.identity === "delegated" ? "each person" : "app identity"})`).join(", ") : "None";
  const tile = (label, value, note) => h("div", { class: "as-fab-tile" }, h("div", { class: "muted-text small" }, label), h("b", {}, value),
    note ? h("div", { class: "muted-text small" }, note) : null);
  // A radio group: one tab stop, the arrow keys move the choice (and run the checks again).
  const choose = async (id) => { asFab.focus = `kind-${id}`; if (await appStudioFabricLoad(asFab.folder, id)) render(); };
  const kinds = h("div", { class: "seg", role: "radiogroup", "aria-label": "Where it deploys",
    onkeydown: (e) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      const at = AS_FAB_KINDS.findIndex(([id]) => id === asFab.kind);
      choose(AS_FAB_KINDS[(at + step + AS_FAB_KINDS.length) % AS_FAB_KINDS.length][0]);
    } }, AS_FAB_KINDS.map(([id, label]) =>
    h("button", { class: asFab.kind === id ? "on" : "", role: "radio", "aria-checked": asFab.kind === id ? "true" : "false",
      tabindex: asFab.kind === id ? "0" : "-1", "data-fab-focus": `kind-${id}`, onclick: () => choose(id) }, label)));
  return h("section", { class: "card pad as-fab-card" }, h("h2", { tabindex: "-1", "data-fab-focus": "setup" }, "App setup ", h("span", { class: "muted-text small" }, "read from rayfin/rayfin.yml")),
    h("div", { class: "as-fab-tiles" },
      tile("Audience", AS_FAB_AUDIENCE[m.audience] || m.audience, m.audience === "public" ? "From the public site setting" : null),
      tile("Sign-in", a.enabled ? (a.fabric_sso ? `Fabric${a.external_entra_exchange ? ", with Entra exchange" : ""}` : "Email (this PC only)") : "Off",
        `${a.email_sign_in_local ? "Email sign-in on this PC" : "Email sign-in off"}${a.redirect_uris.length ? ` · ${a.redirect_uris.join(", ")}` : ""}`),
      tile("Database", m.database.kind === "app-database" ? `App database (${m.database.dialect === "postgresql" ? "PostgreSQL" : m.database.dialect === "mssql" ? "SQL" : "no dialect"})` : "None"),
      tile("Functions", m.functions.enabled ? "On" : "Off", m.functions.enabled ? (m.functions.identity === "application" ? "Run as the app's identity" : "Identity not set") : null),
      tile("Site", m.hosting.enabled ? (m.hosting.access === "public" ? "Public" : "Signed-in people") : "Off",
        m.hosting.enabled && m.hosting.access === "public" ? "Anyone with the address can open it" : null),
      tile("Storage · Data sources", `${m.storage.enabled ? "On" : "Off"} · ${m.sources.length || "None"}`, m.sources.length ? sources : null)),
    asFab.got.import_findings.filter((f) => f.level !== "info").map((f) => h("p", { class: "muted-text small" }, icon("warning", 14), " ", f.text)),
    h("div", { class: "field" }, h("span", {}, "Where it deploys"), kinds,
      h("span", { class: "muted-text small" }, "Picking a workspace for the dry run sets this from its capacity. Changing it runs the checks again.")));
}

const AS_FAB_AUDIENCE = { internal: "People in your organization", external: "External", public: "Public", customer: "Customers", partner: "Partners" };

function appStudioFabricPreflight() {
  const p = asFab.got.preflight;
  const errors = p.findings.filter((f) => f.level === "error").length;
  return h("section", { class: "card pad as-fab-card" },
    h("div", { class: "row spread" }, h("h2", {}, "Preflight"),
      h("span", { class: `as-chip ${p.ready ? "ok" : "warn"}` }, icon(p.ready ? "ok" : "warning", 14),
        p.ready ? "Ready to deploy · 0 errors" : `${errors} error${errors === 1 ? "" : "s"} · fix before deploy`)),
    h("p", { class: "muted-text small" }, "Problems Fabric reports only at deploy time, found now. Errors block deploy."),
    p.findings.length ? h("ul", { class: "as-fab-findings" }, appStudioFabricGroup(p.findings).map((f) =>
      h("li", { class: `as-fab-finding ${f.level}` },
        h("b", {}, `${AS_FAB_LEVEL[f.level]} · ${f.text}`),
        h("div", { class: "small" }, [f.where, f.fix].filter(Boolean).join(" · ")))))
      : h("p", {}, "Nothing to fix."));
}

// The same finding in several files shows once: "a.ts and 5 more".
function appStudioFabricGroup(findings) {
  const out = [];
  const seen = new Map();
  for (const f of findings) {
    const key = `${f.id}|${f.text}`;
    if (seen.has(key)) { seen.get(key).count += 1; continue; }
    const row = { ...f, count: 1 };
    seen.set(key, row);
    out.push(row);
  }
  return out.map((f) => (f.count > 1 ? { ...f, where: `${f.where} and ${f.count - 1} more` } : f));
}

async function appStudioFabricLoadTools() {
  if (!asFab.got?.trusted || asFab.busy) return;
  asFab.busy = "tools";
  render();
  asFab.tools = await attempt(() => rpc("fabricapps_tools", { folder: asFab.folder }), "Couldn't check the tools") || null;
  asFab.busy = "";
  if (state.view === "appStudio" && appStudio.fabric) render();
}

async function appStudioFabricRun(what) {
  if (asFab.busy) return;
  asFab.busy = what;
  asFab.focus = what;
  asFab.log = what === "install" ? "Installing packages (scripts off)…" : "Waiting for Microsoft's sign-in window…";
  render();
  const got = await attempt(() => rpc(what === "install" ? "fabricapps_install" : "fabricapps_login", { folder: asFab.folder }),
    what === "install" ? "Couldn't install packages" : "Rayfin sign-in didn't finish");
  asFab.busy = "";
  asFab.focus = what;
  asFab.log = got ? (what === "install" ? `Packages installed.${got.output ? `\n${got.output}` : ""}` : "Signed in to Rayfin.") : "";
  if (got && what === "install") await appStudioFabricLoad(asFab.folder);
  render();
  if (got) appStudioFabricLoadTools();
}

// KratosForge's own Node.js and Rayfin CLI (WR-777): one click gets them, pinned and checked, so nobody installs
// Node.js or opens a terminal. Nothing updates them later.
async function appStudioFabricLoadAppTools() {
  asFab.appTools = await rpc("fabricapps_app_tools").catch(() => ({ ready: false, failed: true }));
  if (state.view === "appStudio" && appStudio.fabric) render();
}

async function appStudioFabricGetAppTools() {
  const t = asFab.appTools || {};
  if (asFab.busy || !(await confirmDialog("Get the app tools?",
    `KratosForge downloads Node.js${t.node_version ? " " + t.node_version : ""} from nodejs.org (about 35 MB) and the Rayfin CLI${t.cli_version ? " " + t.cli_version : ""} from npm (about 40 MB), `
    + "checks each against the versions pinned in this build, and keeps them for this Windows user. Package scripts don't run. Nothing changes in Fabric.", "Get the app tools"))) return;
  asFab.busy = "apptools";
  asFab.focus = "apptools";
  asFab.log = "Getting Node.js and the Rayfin CLI…";
  render();
  const got = await attempt(() => rpc("fabricapps_get_app_tools"), "Couldn't get the app tools");
  asFab.busy = "";
  asFab.log = got ? `App tools ready: Node.js ${got.node_version} and Rayfin CLI ${got.cli_version}.` : "";
  if (got) asFab.appTools = got;
  render();
  if (got) appStudioFabricLoadTools();
}

function appStudioFabricAppTools() {
  const t = asFab.appTools;
  if (!t) { appStudioFabricLoadAppTools(); return h("p", { class: "muted-text small" }, "Checking the app tools…"); }
  if (t.ready) return h("p", { class: "small as-fab-apptools" }, `App tools: Node.js ${t.node_version} and Rayfin CLI ${t.cli_version}, kept by KratosForge.`);
  return h("div", { class: "as-fab-apptools" },
    h("p", { class: "small" }, "KratosForge can keep its own Node.js and Rayfin CLI, so you don't install anything yourself."),
    btn("Get the app tools…", "arrowDownload", appStudioFabricGetAppTools, "tool primary", { disabled: !!asFab.busy, "data-fab-focus": "apptools" }));
}

function appStudioFabricTools() {
  const t = asFab.tools;
  const row = (label, value) => h("tr", {}, h("td", { class: "muted-text" }, label), h("td", {}, h("b", {}, value || "Not found")));
  const trusted = asFab.got.trusted;
  return h("section", { class: "card pad as-fab-card" }, h("h2", { tabindex: "-1", "data-fab-focus": "tools" }, "Tools on this PC"),
    appStudioFabricAppTools(),
    !trusted ? h("p", { class: "muted-text small" }, "Trust this project to check Node.js, Git and its Rayfin CLI.")
      : !t ? h("p", { class: "muted-text small" }, asFab.busy === "tools" ? "Checking…" : btn("Check tools", "sync", appStudioFabricLoadTools, "tool outline"))
        : h("table", { class: "list compact" }, h("tbody", {},
          row("Node.js", t.versions.node), row("Git", t.versions.git),
          row("Rayfin CLI (this project)", t.versions.rayfin || (asFab.got.cli_installed ? null : "Not installed. Install packages.")),
          row("Rayfin sign-in", t.signed_in === true ? "Signed in" : t.signed_in === false ? "Not signed in" : t.problem ? "Couldn't check" : "—"))),
    t?.problem ? h("p", { class: "muted-text small" }, t.problem) : null,
    trusted ? h("div", { class: "row wrap" },
      btn("Install packages", "arrowDownload", () => appStudioFabricRun("install"), "tool outline", { disabled: !!asFab.busy, "data-fab-focus": "install" }),
      btn("Sign in to Rayfin…", "person", () => appStudioFabricRun("login"), "tool outline", { disabled: !!asFab.busy || !asFab.got.cli_installed, "data-fab-focus": "login" })) : null,
    trusted ? h("p", { class: "muted-text small" }, "Both run here, in this project only. Install skips package scripts. Sign in uses Rayfin's own tool from this project and opens Microsoft's sign-in window.") : null,
    asFab.log ? h("pre", { class: "as-fab-log", "aria-live": "polite" }, asFab.log) : null);
}

async function appStudioFabricWorkspaces() {
  if (asFab.workspaces) return;
  const got = await attempt(() => rpc("fabricapps_workspaces"), "Couldn't list workspaces");
  asFab.workspaces = got?.workspaces || [];
  asFab.deployTo = got?.deploy_workspaces || [];
  const test = asFab.workspaces.find((w) => w.name === "kf_tenant_test");
  if (!asFab.workspace && test) asFab.workspace = test.id;
  if (state.view === "appStudio" && appStudio.fabric) render();
}

function appStudioFabricDryRun() {
  const trusted = asFab.got.trusted;
  const ws = asFab.workspaces;
  if (trusted && !ws) appStudioFabricWorkspaces();
  const select = h("select", { "aria-label": "Workspace", "data-fab-focus": "ws", disabled: !ws || !ws.length,
    onchange: async (e) => {
      asFab.workspace = e.target.value;
      asFab.plan = null;
      const kind = ws.find((w) => w.id === asFab.workspace)?.kind || "unknown";
      if (await appStudioFabricLoad(asFab.folder, kind)) render();
    } },
  h("option", { value: "" }, ws ? (ws.length ? "Choose a workspace" : "No workspaces") : "Loading workspaces…"),
  (ws || []).map((w) => h("option", { value: w.id, selected: w.id === asFab.workspace }, `${w.name} (${w.kind === "pro" ? "Power BI Pro" : "Fabric capacity"})`)));
  const run = async () => {
    if (!asFab.workspace || asFab.busy) return;
    const kind = ws.find((w) => w.id === asFab.workspace)?.kind || "unknown";
    if (kind !== asFab.kind) await appStudioFabricLoad(asFab.folder, kind);
    asFab.busy = "dry";
    asFab.plan = null;
    asFab.focus = "dry";
    render();
    asFab.plan = await attempt(() => rpc("fabricapps_dry_run", { folder: asFab.folder, workspace_id: asFab.workspace }), "The dry run didn't finish") || null;
    asFab.busy = "";
    asFab.focus = "dry";
    render();
  };
  const wsName = ws?.find((w) => w.id === asFab.workspace)?.name || "";
  return h("section", { class: "card pad as-fab-card wide" }, h("h2", {}, "Deploy"),
    h("p", { class: "muted-text small" }, "Asks the Rayfin CLI what a deploy would do. It reads the workspace from Fabric and deploys nothing."),
    !trusted ? h("p", { class: "muted-text small" }, "Trust this project first. The dry run uses its own Rayfin CLI.")
      : h("div", { class: "row wrap" }, h("label", { class: "field" }, "Workspace", select),
        btn(asFab.busy === "dry" ? "Running…" : "Run dry run", "play", run, "tool primary", { disabled: !asFab.workspace || !!asFab.busy, "data-fab-focus": "dry" })),
    asFab.plan ? appStudioFabricPlan(asFab.plan.plan, wsName) : null,
    asFab.plan && trusted && !asFab.deployTo.includes(wsName) ? h("p", { class: "small", role: "status" },
      `In this Preview, App Studio deploys only to ${asFab.deployTo.join(" or ") || "the test workspace"}.`) : null,
    asFab.plan && trusted && asFab.deployTo.includes(wsName) ? h("div", { class: "row wrap" },
      btn(asFab.busy === "deploy" ? "Deploying…" : `Deploy to ${wsName}…`, "rocket", () => appStudioFabricDeploy(wsName), "tool primary",
        { disabled: !!asFab.busy, "data-fab-focus": "deploy" })) : null,
    asFab.deployed ? appStudioFabricDeployed(asFab.deployed) : null,
    h("p", { class: "muted-text small" }, "Deploy runs the dry run's plan for real, after you type the workspace's name. In this Preview it deploys only to the test workspace, never to Prod."));
}

// The typed name is the approval: the engine checks it again and runs nothing without it (fabricapps_deploy).
async function appStudioFabricDeploy(wsName) {
  if (asFab.busy || !asFab.workspace || !wsName) return;
  const ok = await confirmDialog(`Deploy to ${wsName}?`,
    `The Rayfin CLI builds this app and deploys it to ${wsName}, with its pages, data tables and sign-in. People with access to the workspace can open it. A change that would lose data stops instead of running.`,
    `Deploy to ${wsName}`, { danger: true, typeToConfirm: wsName });
  if (!ok) return;
  asFab.busy = "deploy";
  asFab.deployed = null;
  asFab.focus = "deploy";
  render();
  asFab.deployed = await attempt(() => rpc("fabricapps_deploy", { folder: asFab.folder, workspace_id: asFab.workspace, confirm_name: wsName }), "The deploy didn't finish") || null;
  asFab.busy = "";
  asFab.focus = "deploy";
  render();
}

function appStudioFabricDeployed(got) {
  if (!got.done) return h("p", { class: "small", role: "status" }, `Nothing was deployed. Type ${got.confirm_text} exactly to deploy.`);
  // The CLI's reply names the app's Fabric page; which key holds it isn't documented, so take the first Fabric address.
  const url = Object.values(got.result || {}).find((v) => typeof v === "string" && /^https:\/\/app\.fabric\.microsoft\.com\//.test(v)) || "";
  return h("div", { class: "as-fab-plan", role: "status" },
    h("b", {}, `Deployed to ${got.workspace}.`),
    url ? h("div", {}, btn("Open it in Fabric", "open", () => openInFabric(url), "tool")) : null,
    h("details", {}, h("summary", {}, "Everything the CLI said"), h("pre", { class: "as-fab-log" }, JSON.stringify(got.result, null, 2))));
}

function appStudioFabricPlan(plan, wsName) {
  const lines = [];
  const warnings = Array.isArray(plan.warnings) ? plan.warnings : [];
  for (const [k, v] of Object.entries(plan)) {
    if (k === "warnings" || v === null || typeof v === "object") continue;
    lines.push(h("div", {}, h("span", { class: "muted-text" }, `${k}: `), String(v)));
  }
  return h("div", { class: "as-fab-plan", "aria-live": "polite" },
    h("b", {}, `Dry run for ${wsName || "the workspace"}. Nothing was deployed.`),
    lines, warnings.map((w) => h("div", { class: "small" }, icon("warning", 14), " ", String(w))),
    h("details", {}, h("summary", {}, "Everything the CLI said"), h("pre", { class: "as-fab-log" }, JSON.stringify(plan, null, 2))));
}
