// Source control > Deploy (Preview, PB-041): what deploying a folder of this repository to a linked
// workspace would do, before anything moves. The engine (deploy_preview) reads the folder in Fabric Git's
// format (Name.ItemType folders, .platform files), applies parameter.yml for the environment, and reads the
// workspace's items and definitions from Fabric. It writes nothing: no Fabric write, no file. Deploy itself
// is a later step with its own confirm and typed name.
// Mockup: https://claude.ai/artifact/19YBkPm8FMfkdoNde3Rikn (Source control > Deploy, with UX's edits)

const deployPage = { root: "", links: null, linksError: null, env: "", folder: null, result: null, error: null,
  busy: false, at: null, showSame: false, showAllReplacements: false, open: new Set(), run: 0 };

const DEPLOY_STATES = {
  new: ["New", "pass"], changed: ["Changed", "info"], same: ["The same", "neu"],
  workspace_only: ["Only in the workspace", "wrn"], unsupported: ["Not supported", "neu"], not_compared: ["Not compared", "wrn"],
};
const DEPLOY_LEVELS = { error: ["Error", "fail"], warning: ["Warning", "wrn"], info: ["Info", "neu"] };

// "DataPipeline" -> "Data pipeline", "SemanticModel" -> "Semantic model"; acronyms (KQLDatabase) stay.
function deployTypeLabel(t) {
  const words = String(t || "").replace(/([a-z])([A-Z])/g, "$1 $2").split(" ");
  return words.map((w, i) => (i && /^[A-Z][a-z]/.test(w) ? w.toLowerCase() : w)).join(" ");
}

const deployPlural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function gitDeployTab(st) {
  const p = deployPage;
  if (p.root !== st.root) {
    p.run += 1;  // an answer still out for the last repository is dropped, and its busy state with it
    Object.assign(p, { root: st.root, links: null, linksError: null, env: "", folder: null, result: null, error: null,
      busy: false, at: null, showSame: false, showAllReplacements: false, open: new Set() });
    rpc("fabric_git_links", { repo: st.root })
      .then((l) => { if (p.root === st.root) p.links = l; })
      .catch((err) => { if (p.root === st.root) p.linksError = err; })
      .finally(() => { if (state.view === "source" && gitPage.tab === "deploy") render(); });
  }
  const how = howItWorks("source.deploy", {
    reads: "This repository's folder on this PC (Name.ItemType folders and their .platform files, as Fabric Git writes them), its parameter.yml, and from Fabric the linked workspace's items and their definitions.",
    changes: "Nothing. The preview writes nothing to Fabric and nothing to this PC, and runs nothing from the repository.",
    results: "On this tab: what each item would become, the checks, every parameter replacement and the order items would deploy in.",
    anchor: "deploy-preview" });
  const wrap = (...kids) => withHowItWorks(h("div", { class: "deploy-preview" }, ...kids), how);
  if (p.linksError) return wrap(errorPanel(p.linksError, { label: "Couldn't read this repository's workspace links", retry: () => { p.root = ""; render(); } }));
  if (!p.links) return wrap(loading("Reading this repository's workspace links…"));
  const envs = Object.keys(p.links.envs || {});
  if (!envs.length) {
    return wrap(p.links.problem ? h("div", { class: "callout git-warn small" }, icon("warning", 16), p.links.problem) : null,
      emptyState({ icon: "branch", title: "No workspace linked yet",
        text: "A deploy preview compares this repository with a workspace it's linked to. Link a Test or Prod workspace on the Fabric workspace tab first.",
        action: btn("Go to Fabric workspace", "databaseLink", () => { gitPage.tab = "fabric"; render(); }, "tool primary") }));
  }
  if (!envs.includes(p.env)) p.env = envs.includes("test") ? "test" : envs[0];
  if (p.folder === null) p.folder = p.links.envs[p.env]?.folder || "";
  return wrap(deployHead(st), deployForm(st, envs), p.error ? errorPanel(p.error, { label: "Couldn't preview the deploy", retry: () => deployRun(st) }) : null,
    p.result ? deployResult(p.result, st) : h("p", { class: "muted-text small" },
      p.busy ? "" : "Preview reads the folder and the workspace, then shows what each item would become. It can take a minute on a large workspace."),
    h("p", { class: "muted-text small deploy-later" },
      "Deploy comes later. It'll show this preview again, ask you to type the workspace's name and keep its history beside Promote's releases. Prod keeps its own approval rules."));
}

function deployHead(st) {
  const p = deployPage;
  return h("div", { class: "row wrap deploy-head" },
    h("p", { class: "grow muted-text" }, "See exactly what a workspace would gain, change or lose before anything moves. The preview reads the workspace and writes nothing."),
    btn(p.busy ? "Previewing…" : p.result ? "Preview again" : "Preview", "sync", () => deployRun(st), p.result ? "tool outline" : "tool primary",
      { disabled: p.busy || null, "data-fkey": "deploy-run" }));
}

function deployForm(st, envs) {
  const p = deployPage;
  const reset = () => Object.assign(p, { result: null, error: null, open: new Set(), showSame: false, showAllReplacements: false });
  const envLabel = (e) => `${e[0].toUpperCase()}${e.slice(1)} · ${p.links.envs[e].workspace_name || p.links.envs[e].workspace_id}`;
  const folder = h("input", { "aria-label": "Folder in the repository", value: p.folder, spellcheck: "false", placeholder: "The whole repository",
    onchange: (e) => { p.folder = e.target.value.trim(); reset(); render(); } });
  const r = p.result;
  return h("div", { class: "card pad deploy-form" },
    h("div", { class: "field" }, h("span", {}, "From (this PC)"),
      h("span", { class: "deploy-value" }, `${st.name || gitRepoName(st.root)} · ${st.branch || "detached"} · ${String(st.commit || "").slice(0, 7)}`)),
    h("label", { class: "field" }, "Folder in the repository", folder),
    h("label", { class: "field" }, "To environment", h("select", { "aria-label": "To environment",
      onchange: (e) => { p.env = e.target.value; p.folder = p.links.envs[p.env]?.folder || ""; reset(); render(); } },
      envs.map((e) => h("option", { value: e, selected: e === p.env || null }, envLabel(e))))),
    h("div", { class: "field" }, h("span", {}, "Parameters"),
      h("span", { class: "deploy-value" }, r ? (r.parameter_file ? [h("code", {}, r.parameter_file), ` · environment `, h("b", {}, r.environment)]
        : "No parameter.yml, so items deploy as they are") : `parameter.yml, if the folder has one · environment ${p.env.toUpperCase()}`)));
}

async function deployRun(st) {
  const p = deployPage;
  const mine = ++p.run;
  Object.assign(p, { busy: true, error: null });
  render();
  try {
    const out = await rpc("deploy_preview", { repo: st.root, env: p.env, folder: p.folder });
    if (mine !== p.run || p.root !== st.root) return;
    Object.assign(p, { result: out, at: new Date().toISOString(), open: new Set(), showSame: false, showAllReplacements: false });
  } catch (err) {
    if (mine === p.run) p.error = err;
  } finally {
    if (mine === p.run) p.busy = false;
    if (state.view === "source" && gitPage.tab === "deploy") render();
  }
}

function deployResult(r, st) {
  return h("div", { class: "deploy-result" }, deploySummary(r),
    h("div", { class: "deploy-cols" },
      deployItems(r),
      h("div", { class: "deploy-side" }, deployChecks(r), deployParameters(r), deployDepends(r))));
}

function deploySummary(r) {
  const c = r.counts;
  const chip = (n, text, tone) => (n ? h("span", { class: `pill-s ${tone} deploy-count` }, text) : null);
  const ws = r.workspace;
  return h("div", { class: "deploy-summary" },
    h("div", { class: "row wrap" },
      r.errors ? h("span", { class: "pill-s fail deploy-count" }, `${deployPlural(r.errors, "error")} · fix before deploy`) : null,
      chip(c.new, `${c.new} new`, "pass"), chip(c.changed, `${c.changed} changed`, "info"), chip(c.same, `${c.same} the same`, "neu"),
      chip(c.workspace_only, `${c.workspace_only} only in the workspace (kept)`, "wrn"),
      chip(c.unsupported, `${c.unsupported} not supported`, "neu"), chip(c.not_compared, `${c.not_compared} not compared`, "wrn"),
      h("span", { class: "muted-text small" }, `Read from Fabric ${relTime(deployPage.at)} · commit ${String(r.commit || "").slice(0, 7)}`)),
    h("p", { class: "muted-text small" }, `Workspace ${ws.name} (${ws.id})`),
    r.uncommitted ? h("div", { class: "callout git-warn small" }, icon("warning", 16),
      "This repository has uncommitted changes. The preview reads the files as they are on this PC, not the commit.") : null);
}

function deployItems(r) {
  const p = deployPage;
  const same = r.items.filter((i) => i.state === "same");
  const shown = r.items.filter((i) => i.state !== "same" || p.showSame);
  const detail = (i) => {
    const key = `${i.type}/${i.name}`;
    const files = Object.keys(i.diffs || {});
    const bits = [];
    if (i.state === "changed") bits.push(`${deployPlural(files.length, "file")} differ${files.length === 1 ? "s" : ""}`);
    if (i.state === "new") bits.push(`Created in ${r.workspace.name}`);
    if (i.reason) bits.push(i.reason);
    const swaps = r.replacements.filter((x) => x.item === `${i.name}.${i.type}`).length;
    if (swaps) bits.push(`${deployPlural(swaps, "value")} set by ${r.parameter_file}`);
    const open = p.open.has(key);
    return h("td", {}, bits.join(" · "),
      files.length ? [" · ", h("button", { class: "tool link small", "aria-expanded": String(open), "data-fkey": `deploy-diff-${key}`,
        onclick: () => { if (open) p.open.delete(key); else p.open.add(key); render(); } }, open ? "Hide changes" : "See changes")] : null,
      open ? files.map((f) => h("div", { class: "deploy-diff" }, h("div", { class: "small" }, h("code", {}, f)),
        h("pre", { class: "small" }, i.diffs[f].map((l) => h("span", { class: l.startsWith("+") && !l.startsWith("+++") ? "add"
          : l.startsWith("-") && !l.startsWith("---") ? "del" : null }, `${l}\n`))))) : null);
  };
  const rows = shown.map((i) => {
    const [label, tone] = DEPLOY_STATES[i.state] || [i.state, "neu"];
    return h("tr", {}, h("td", {}, h("b", {}, i.name)), h("td", {}, deployTypeLabel(i.type)),
      h("td", {}, h("span", { class: `pill-s ${tone}` }, label)), detail(i));
  });
  if (same.length) {
    rows.push(h("tr", {}, h("td", { colspan: "4" }, btn(p.showSame ? `Hide the ${deployPlural(same.length, "item")} that are the same`
      : `Show the ${deployPlural(same.length, "item")} that ${same.length === 1 ? "is" : "are"} the same`, null,
      () => { p.showSame = !p.showSame; render(); }, "tool link small", { "data-fkey": "deploy-same" }))));
  }
  return h("section", { class: "card pad deploy-items" }, h("h2", {}, "Items"),
    r.items.length ? h("div", { class: "table-scroll" }, h("table", { class: "list" },
      h("thead", {}, h("tr", {}, ["Item", "Type", "What happens", "Details"].map((t) => h("th", {}, t)))), h("tbody", {}, rows)))
      : h("p", { class: "muted-text small" }, "The folder has no items, and the workspace has none KratosForge knows."));
}

function deployChecks(r) {
  const list = r.findings.map((f) => {
    const [label, tone] = DEPLOY_LEVELS[f.level] || [f.level, "neu"];
    return h("li", { class: `deploy-finding ${tone}` }, h("b", {}, `${label} · ${f.text}`),
      f.where || f.fix ? h("span", { class: "small" }, [f.where, f.fix].filter(Boolean).join(" · ")) : null);
  });
  return h("section", { class: "card pad" }, h("h2", {}, "Checks"),
    list.length ? h("ul", { class: "plain deploy-findings" }, list) : h("p", { class: "muted-text small" }, "No problems found."));
}

function deployParameters(r) {
  const p = deployPage;
  if (!r.parameter_file) return null;
  const rules = new Map();
  for (const x of r.replacements) {
    const key = `${x.kind}\u0000${x.find}\u0000${x.replace}`;
    const g = rules.get(key) || { ...x, files: new Set() };
    g.files.add(`${x.item}/${x.file}`);
    rules.set(key, g);
  }
  return h("section", { class: "card pad" }, h("h2", {}, `Parameters for ${r.environment}`),
    h("p", { class: "muted-text small" }, h("span", {}, "From "), h("code", {}, r.parameter_file), ", the same file fabric-cicd uses."),
    rules.size ? h("ul", { class: "plain small deploy-rules" }, [...rules.values()].map((g) =>
      h("li", {}, h("b", {}, g.kind), " · ", h("code", {}, g.find), " → ", h("code", {}, g.replace), ` · ${deployPlural(g.files.size, "file")}`)))
      : h("p", { class: "muted-text small" }, "No rule changed anything for this environment."),
    r.replacements.length ? btn(p.showAllReplacements ? "Hide the replacements" : "Every replacement, file by file", null,
      () => { p.showAllReplacements = !p.showAllReplacements; render(); }, "tool link small", { "aria-expanded": String(p.showAllReplacements), "data-fkey": "deploy-all-swaps" }) : null,
    p.showAllReplacements ? h("ul", { class: "plain small deploy-swaps" }, r.replacements.map((x) =>
      h("li", {}, h("code", {}, `${x.item}/${x.file}`), ` · ${x.kind} · `, h("code", {}, x.find), " → ", h("code", {}, x.replace),
        ` · ${deployPlural(x.count, "time")}`))) : null);
}

function deployDepends(r) {
  if (!r.dependencies.length) return null;
  const name = (s) => s.slice(0, s.lastIndexOf(".")) || s;
  return h("section", { class: "card pad" }, h("h2", {}, "Depends on"),
    h("ul", { class: "plain small deploy-deps" }, r.dependencies.map((d) =>
      h("li", {}, `${name(d.item)} → ${d.kind} `, h("b", {}, name(d.needs)), ` · ${d.where}`))));
}
