// Settings > Connections (Preview): the connection profiles on this PC, and adding a Databricks CLI
// profile or a Snowflake CLI connection to one. The engine reads the host or account and the sign-in
// from the CLI's own file (engine_connection_save); this page only names which one, so it never
// handles a token. "Check workspace" is discovery: GET requests only, so no warehouse or cluster
// starts and nothing bills DBUs. Mockup: https://claude.ai/artifact/XgpknxChxChHfHTKHKHugD

const cx = { data: null, platform: "databricks", cli: "", found: null, checking: false, pick: { warehouse: "", cluster: "" },
  catalog: "", schema: "", target: "", newName: "", checks: {}, running: {}, shown: "" };

const CX_KIND = { local: "This PC only", fabric: "Fabric", databricks: "Databricks", snowflake: "Snowflake", hybrid: "Hybrid" };
const CX_PLATFORM = { fabric: "Fabric", databricks: "Databricks", snowflake: "Snowflake" };

async function renderConnectionsTab(el) {
  el.replaceChildren(h("p", { class: "muted-text small" }, "Reading connection profiles…"));
  const data = await attempt(() => rpc("engine_profiles"), "Couldn't read the connection profiles");
  if (!data) {
    el.replaceChildren(h("p", { class: "muted-text small" }, "The connection profiles couldn't be read."),
      btn("Try again", "sync", () => renderConnectionsTab(el), "tool outline"));
    return;
  }
  cx.data = data;
  if (!cx.target || (cx.target !== "new" && !data.profiles.some((p) => p.id === cx.target))) cx.target = data.active || "default";
  cxDraw(el);
}

function cxDraw(el) {
  keepFocus(el, () => el.replaceChildren(h("div", { class: "cx-page" }, cxCheckList(el), cxCheckResult(el),
    h("p", { class: "muted-text small" }, "A profile keeps references only: which CLI profile or connection signs in, and which compute and catalog to use. ",
      "Tokens stay with the Databricks and Snowflake CLIs."),
    h("div", { class: "cx-cols" }, cxProfiles(el), cxAdd(el)))));
}

function cxProfiles(el) {
  return h("section", { class: "card pad cx-profiles", "aria-label": "Profiles" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Profiles"),
      btn("Refresh", "sync", () => renderConnectionsTab(el), "tool outline small")),
    cx.data.profiles.map((p) => h("div", { class: `cx-profile${p.active ? " active" : ""}` },
      h("div", { class: "row" }, h("strong", { class: "grow" }, p.name),
        h("span", { class: "pill-s neu" }, CX_KIND[p.kind] || p.kind || "Can't be read"),
        p.active ? h("span", { class: "pill-s info" }, "In use") : null),
      p.problems.length ? h("ul", { class: "plain small cx-problems" }, p.problems.map((x) => h("li", {}, x))) : null,
      p.connections.length ? h("ul", { class: "plain cx-conns" }, p.connections.map((c) => h("li", { class: "row" },
        h("div", { class: "grow" },
          h("div", {}, `${CX_PLATFORM[c.platform] || c.platform}${c.label ? ` · ${c.label}` : ""}`),
          h("div", { class: "muted-text small mono" }, cxWhere(c))),
        c.platform === "fabric" ? null : btn("Remove", null, () => cxRemove(el, p, c), "tool outline small",
          { "aria-label": `Remove ${c.id} from ${p.name}` }))))
        : h("p", { class: "muted-text small" }, "No platform connections: runs stay on this PC."))));
}

function cxWhere(c) {
  if (c.platform === "fabric") return "The app's own sign-in";
  const at = c.platform === "databricks" ? (c.host || "").replace(/^https:\/\//, "") : c.account;
  const parts = [at, c.cli ? `CLI ${c.cli}` : c.method];
  if (c.warehouse_id) parts.push(`warehouse ${c.warehouse_id}`);
  if (c.cluster_id) parts.push(`cluster ${c.cluster_id}`);
  if (c.catalog) parts.push(c.schema ? `${c.catalog}.${c.schema}` : c.catalog);
  return parts.filter(Boolean).join(" · ");
}

async function cxRemove(el, p, c) {
  const ok = await confirmDialog(`Remove ${c.id} from ${p.name}?`,
    `Notebooks can't pick this connection until you add it again; a notebook already running on it keeps its session until you close it or switch engines. The ${CX_PLATFORM[c.platform]} CLI's own ${c.platform === "databricks" ? "profile" : "connection"} stays as it is.`,
    "Remove", { danger: true });
  if (!ok) return;
  if (await attempt(() => rpc("engine_connection_remove", { profile: p.id, connection: c.id }), "Couldn't remove the connection")) {
    toast(`Removed ${c.id} from ${p.name}.`);
    renderConnectionsTab(el);
  }
}

function cxAdd(el) {
  const switcher = h("div", { class: "seg", role: "group", "aria-label": "Platform" },
    ["databricks", "snowflake"].map((id) => h("button", { class: cx.platform === id ? "on" : "", "aria-pressed": String(cx.platform === id),
      onclick: () => { cx.platform = id; cx.cli = ""; cx.found = null; cxDraw(el); } }, CX_PLATFORM[id])));
  return h("section", { class: "card pad cx-add", "aria-label": "Add a connection", tabindex: "-1" },
    h("h2", {}, "Add a connection"), switcher,
    cx.platform === "databricks" ? cxDatabricks(el) : cxSnowflake(el));
}

function cxCliSelect(el, entries, nameOf, label) {
  return h("label", { class: "field" }, label,
    h("select", { "aria-label": label, onchange: (e) => { cx.cli = e.target.value; cx.found = null; cx.pick = { warehouse: "", cluster: "" }; cxDraw(el); } },
      h("option", { value: "", selected: !cx.cli }, "Pick one…"),
      entries.map((e) => h("option", { value: nameOf(e), selected: cx.cli === nameOf(e) }, nameOf(e)))));
}

function cxDatabricks(el) {
  const cli = cx.data.databricks_cli || {};
  const usable = (cli.profiles || []).filter((p) => p.host);
  if (!usable.length) {
    return h("div", { class: "cx-empty" },
      h("p", {}, cli.error || (cli.found ? "The Databricks CLI's file has no profile with a workspace." : "There's no Databricks CLI profile on this PC yet.")),
      h("p", { class: "muted-text small" }, "Sign in once in a terminal, then Refresh:"),
      h("pre", { class: "mono small" }, "databricks auth login --host https://adb-<id>.azuredatabricks.net --profile dev"));
  }
  const entry = usable.find((p) => p.name === cx.cli);
  return h("div", { class: "cx-form" },
    cxCliSelect(el, usable, (p) => p.name, "Databricks CLI profile"),
    entry ? h("p", { class: "muted-text small mono" }, entry.host) : null,
    entry?.warning ? h("div", { class: "callout git-warn small", role: "note" }, entry.warning) : null,
    entry ? h("div", { class: "row" }, btn(cx.checking ? "Checking…" : "Check workspace", "search", () => cxCheck(el), "tool outline", { disabled: cx.checking || null }),
      h("span", { class: "muted-text small" }, "Reads only: nothing starts and nothing bills DBUs.")) : null,
    cx.found ? cxFound(el) : null,
    entry ? cxSaveRow(el) : null);
}

async function cxCheck(el) {
  cx.checking = true;
  cxDraw(el);
  const found = await attempt(() => rpc("engine_discover", { connection: `cli:${cx.cli}` }), "Couldn't check the workspace");
  cx.checking = false;
  if (found) {
    cx.found = found;
    cx.pick = { warehouse: found.suggested?.warehouse_id || "", cluster: found.suggested?.cluster_id || "" };
    cx.catalog = found.parts?.metastore?.value?.default_catalog || cx.catalog;
  }
  cxDraw(el);
}

function cxPart(name) {
  const part = cx.found.parts?.[name];
  return part?.ok ? part.value : null;
}

function cxPartError(name) {
  const part = cx.found.parts?.[name];
  return part && !part.ok && !part.skipped ? h("p", { class: "muted-text small cx-part-error" }, part.error) : null;
}

function cxFound(el) {
  const f = cx.found;
  if (!f.signed_in) {
    return h("div", { class: "callout git-warn small", role: "alert" },
      f.error || f.parts?.identity?.error || "You aren't signed in to this workspace.",
      h("div", { class: "mono" }, `databricks auth login --profile ${cx.cli}`));
  }
  const who = cxPart("identity");
  const warehouses = cxPart("warehouses") || [];
  const clusters = cxPart("clusters") || [];
  const catalogs = cxPart("catalogs") || [];
  const radio = (kind, id, label) => h("input", { type: "radio", name: `cx-${kind}`, value: id, checked: cx.pick[kind] === id || null,
    "aria-label": label, onchange: () => { cx.pick[kind] = id; } });
  return h("div", { class: "cx-found" },
    who ? h("p", { class: "small" }, `Signed in as ${who.user}.`) : null,
    h("h3", {}, "SQL warehouse"), cxPartError("warehouses"),
    warehouses.length ? h("div", { class: "table-wrap" }, h("table", { class: "list cx-warehouses" },
      h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "Warehouse"), h("th", {}, "State"), h("th", {}, "Size"), h("th", {}, "Auto-stop"))),
      h("tbody", {}, h("tr", {}, h("td", {}, radio("warehouse", "", "No warehouse")), h("td", { colspan: 4 }, "None")),
        warehouses.map((w) => h("tr", {}, h("td", {}, radio("warehouse", w.id, w.name)), h("td", {}, w.name),
          h("td", {}, w.state), h("td", {}, w.serverless ? `${w.size} · serverless` : w.size),
          h("td", { class: w.auto_stop_mins ? "" : "cx-warn" }, w.auto_stop_mins ? `${w.auto_stop_mins} min` : w.notes[0] || "None"))))))
      : cxPartError("warehouses") ? null : h("p", { class: "muted-text small" }, "No warehouses you can see."),
    h("h3", {}, "Cluster for Databricks Connect"), cxPartError("clusters"),
    clusters.length ? h("div", { class: "table-wrap" }, h("table", { class: "list cx-clusters" },
      h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "Cluster"), h("th", {}, "State"), h("th", {}, "Runtime"), h("th", {}, "Databricks Connect"))),
      h("tbody", {}, h("tr", {}, h("td", {}, radio("cluster", "", "No cluster")), h("td", { colspan: 4 }, "None")),
        clusters.map((c) => h("tr", {}, h("td", {}, c.connect.usable ? radio("cluster", c.id, c.name) : null), h("td", {}, c.name),
          h("td", {}, c.state), h("td", {}, c.spark_version),
          h("td", { class: c.connect.usable ? "" : "cx-warn" }, c.connect.usable ? (c.auto_stop_mins ? `Works · ${c.access_mode}` : c.notes[0]) : c.connect.problems.join(" ")))))))
      : cxPartError("clusters") ? null : h("p", { class: "muted-text small" }, "No all-purpose clusters you can see."),
    h("h3", {}, "Catalog and schema"), cxPartError("catalogs"),
    h("div", { class: "row" },
      catalogs.length ? h("label", { class: "field" }, "Catalog", h("select", { "aria-label": "Catalog", onchange: (e) => { cx.catalog = e.target.value; } },
        h("option", { value: "", selected: !cx.catalog }, "None"),
        catalogs.map((c) => h("option", { value: c.name, selected: cx.catalog === c.name }, c.name))))
        : h("label", { class: "field" }, "Catalog", h("input", { "aria-label": "Catalog", value: cx.catalog, oninput: (e) => { cx.catalog = e.target.value.trim(); } })),
      h("label", { class: "field" }, "Schema", h("input", { "aria-label": "Schema", value: cx.schema, placeholder: "default", oninput: (e) => { cx.schema = e.target.value.trim(); } }))));
}

function cxSnowflake(el) {
  const sf = cx.data.snowflake_cli || {};
  const conns = sf.connections || [];
  if (!conns.length) {
    return h("div", { class: "cx-empty" },
      h("p", {}, sf.error || "There's no Snowflake CLI connection on this PC yet."),
      h("p", { class: "muted-text small" }, "Add one with the Snowflake CLI, then Refresh:"),
      h("pre", { class: "mono small" }, "snow connection add"));
  }
  const entry = conns.find((c) => c.name === cx.cli);
  return h("div", { class: "cx-form" },
    cxCliSelect(el, conns, (c) => c.name, "Snowflake CLI connection"),
    entry ? h("p", { class: "muted-text small mono" }, [entry.account, entry.user, entry.warehouse, entry.database && `${entry.database}${entry.schema ? `.${entry.schema}` : ""}`].filter(Boolean).join(" · ")) : null,
    (entry?.warnings || []).map((w) => h("div", { class: "callout git-warn small", role: "note" }, w)),
    (sf.notes || []).map((n) => h("p", { class: "muted-text small" }, n)),
    entry ? h("p", { class: "muted-text small" }, "Checking a Snowflake account from here comes later; the connection is saved by name.") : null,
    entry ? cxSaveRow(el) : null);
}

function cxSaveRow(el) {
  const profiles = cx.data.profiles.filter((p) => !p.problems.length);
  return h("div", { class: "cx-save" },
    h("div", { class: "row" },
      h("label", { class: "field" }, "Save to", h("select", { "aria-label": "Save to profile", onchange: (e) => { cx.target = e.target.value; cxDraw(el); } },
        profiles.map((p) => h("option", { value: p.id, selected: cx.target === p.id }, p.name)),
        h("option", { value: "new", selected: cx.target === "new" }, "New profile…"))),
      cx.target === "new" ? h("label", { class: "field" }, "Profile name",
        h("input", { "aria-label": "New profile name", maxlength: 80, value: cx.newName, oninput: (e) => { cx.newName = e.target.value; } })) : null),
    btn("Save connection", null, () => cxSave(el), "tool primary"));
}

async function cxSave(el) {
  const params = cx.platform === "databricks"
    ? { databricks_cli: cx.cli, warehouse_id: cx.pick.warehouse, cluster_id: cx.pick.cluster, catalog: cx.catalog, schema: cx.schema }
    : { snowflake_cli: cx.cli };
  if (cx.target === "new") params.profile_name = cx.newName.trim();
  else params.profile = cx.target;
  const saved = await attempt(() => rpc("engine_connection_save", params), "Couldn't save the connection");
  if (!saved) return;
  toast(`Saved ${saved.connection}.`);
  Object.assign(cx, { cli: "", found: null, pick: { warehouse: "", cluster: "" }, catalog: "", schema: "", newName: "", target: saved.profile });
  renderConnectionsTab(el);
}

// ---------- Check (PAR-003, Preview) ----------
// One Check per connection, this PC's Fabric sign-in included, and one result shape on every platform
// (connection_check): Signed in as, Scope, You may, then each problem with its fix in the platform's own
// words. A check reads only: it starts no job, resumes no warehouse and uses no compute. Results stay
// for this session. Approved mockup: ux/platform-parity/mockup.html, screens 2a to 2d.

const CX_PLATFORM_LONG = { fabric: "Microsoft Fabric", databricks: "Azure Databricks", snowflake: "Snowflake" };
const CX_METHOD = { keypair: "key pair", pat: "programmatic access token", "oauth-local": "browser sign-in", "oauth-u2m": "browser sign-in",
  "oauth-m2m": "service principal", "cli-profile": "Databricks CLI", "cli-connection": "Snowflake CLI" };
const CX_COUNT = ["no things", "one thing", "two things", "three things", "four things", "five things"];

// Every connection a Check can run on: the Fabric sign-in first, then each Databricks and Snowflake
// connection of each profile.
function cxCheckRows() {
  const rows = [{ key: "fabric", name: "Your sign-in", sub: state.user || "Not signed in", platform: "fabric", mono: false }];
  for (const p of cx.data?.profiles || []) {
    for (const c of p.connections || []) {
      if (c.platform !== "databricks" && c.platform !== "snowflake") continue;
      rows.push({ key: `profile:${p.id}:${c.id}`, name: c.label || c.id, platform: c.platform, conn: c, mono: true,
        sub: c.platform === "databricks" ? (c.host || "").replace(/^https:\/\//, "") : c.account });
    }
  }
  return rows;
}

function cxWhen(at) {
  const d = new Date(at);
  if (Date.now() - at < 45000) return "just now";
  return d.toDateString() === new Date().toDateString() ? `Today ${timeText(d)}` : dateTimeText(d);
}

// The result's one word: Ready, Ready with problems, or Couldn't check (not signed in).
function cxTone(r) {
  if (!r.signed_in) return "bad";
  return r.problems.length ? "warn" : "ok";
}

function cxCheckPill(r) {
  const tone = cxTone(r);
  if (tone === "ok") return h("span", { class: "pill-s pass" }, "Ready");
  if (tone === "warn") return h("span", { class: "pill-s wrn" }, `${r.problems.length} problem${r.problems.length === 1 ? "" : "s"}`);
  return h("span", { class: "pill-s fail" }, "Couldn't check");
}

function cxCheckList(el) {
  const rows = cxCheckRows();
  return h("section", { class: "card pad cx-checks", "aria-label": "Connections" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Connections"), previewTag(),
      btn("Add connection...", null, () => { const add = el.querySelector(".cx-add"); add?.scrollIntoView({ block: "start" }); add?.focus(); }, "tool outline")),
    h("p", { class: "muted-text small cx-checks-note" }, "Each check reads who you are and what you may do. It starts no job, resumes no warehouse and uses no compute."),
    h("div", { class: "table-wrap" }, h("table", { class: "list cx-check-list" },
      h("thead", {}, h("tr", {}, h("th", {}, "Connection"), h("th", {}, "Platform"), h("th", {}, "Last check"), h("th", {}, h("span", { class: "sr-only" }, "Check")))),
      h("tbody", {}, rows.map((r) => {
        const last = cx.checks[r.key];
        return h("tr", { "data-key": r.key },
          h("td", {}, h("b", {}, r.name), r.sub ? h("div", { class: `small muted-text${r.mono ? " mono" : ""}` }, r.sub) : null),
          h("td", {}, CX_PLATFORM_LONG[r.platform]),
          h("td", {}, last ? [cxCheckPill(last.result), " ", h("span", { class: "small muted-text" }, cxWhen(last.at))] : h("span", { class: "pill-s neu" }, "Not checked")),
          h("td", { class: "cx-check-btn" }, btn(cx.running[r.key] ? "Checking…" : "Check", null, () => cxRunCheck(el, r), "tool outline small",
            { "aria-disabled": cx.running[r.key] ? "true" : null, "aria-label": `Check ${r.name}`, "data-fkey": `check:${r.key}` })));
      })))));
}

async function cxRunCheck(el, row) {
  // aria-disabled, not disabled, while a check runs, so a keyboard press keeps the focus on its button.
  if (cx.running[row.key]) return;
  cx.running[row.key] = true;
  cxDraw(el);
  const result = await attempt(() => rpc("connection_check", { connection: row.key }), `Couldn't check ${row.name}`);
  delete cx.running[row.key];
  if (result) {
    cx.checks[row.key] = { result, at: Date.now(), row };
    cx.shown = row.key;
  }
  if (el.isConnected) cxDraw(el);
  // The result is drawn afresh with the page, so a status role on it isn't read; the window's polite region says it,
  // once, while focus stays on the Check that was pressed (EA-030, Narrator checklist 2.11.4).
  if (result && el.isConnected) announce(`${CX_WORD[cxTone(result)][1]}. ${cxHeadline(result)}`);
}

// What the check ran as, from the shared result and the platform's own fields.
function cxScope(r) {
  const n = r.native || {};
  const cap = (t) => (t ? t[0].toUpperCase() + t.slice(1) : t);
  if (r.platform === "snowflake") {
    return [n.account && `Account ${n.account}`, r.scope, n.database && `database ${n.database}`,
      n.warehouse && `warehouse ${n.warehouse} (not resumed)`].filter(Boolean).join(" · ");
  }
  if (r.platform === "databricks") {
    const ws = r.scope ? cap(r.scope.replace(/\.azuredatabricks\.net$/, "")) : "";
    return [ws, n.metastore && `metastore ${n.metastore}`].filter(Boolean).join(" · ");
  }
  return [cap(r.scope), n.tenant && `tenant ${n.tenant}`].filter(Boolean).join(" · ");
}

function cxSignedInAs(r, row) {
  if (!r.identity) return "";
  const c = row.conn;
  const how = c ? (CX_METHOD[c.method] ? `${CX_METHOD[c.method]}${c.cli && c.method.startsWith("cli") ? ` ${c.cli}` : ""}` : c.method) : "";
  return how ? `${r.identity} (${how})` : r.identity;
}

function cxHeadline(r) {
  const tone = cxTone(r);
  if (tone === "ok") {
    return r.platform === "snowflake" ? "Signed in, and the role can use the warehouse and database this connection names."
      : "Signed in, and everything this connection names can be used.";
  }
  if (tone === "warn") return `Signed in, but ${CX_COUNT[r.problems.length] || `${r.problems.length} things`} this connection names can't be used.`;
  return `${CX_PLATFORM_LONG[r.platform]} didn't accept the sign-in, so nothing else was checked.`;
}

const CX_WORD = { ok: ["pass", "Ready"], warn: ["wrn", "Ready, with problems"], bad: ["fail", "Couldn't check"] };

function cxCheckResult(el) {
  const shown = cx.checks[cx.shown];
  if (!shown) return null;
  const { result: r, row, at } = shown;
  const tone = cxTone(r);
  const word = CX_WORD[tone];
  const may = (r.can || []).map((x) => x.replace(/\.$/, "")).join(" · ");
  return h("section", { class: "card pad cx-result", "aria-label": `Check: ${row.name}` },
    h("div", { class: "row" }, h("h2", { class: "grow" }, `Check: ${row.name}`),
      h("span", { class: "muted-text small" }, `${CX_PLATFORM_LONG[r.platform]} · ${cxWhen(at)}`),
      btn(cx.running[row.key] ? "Checking…" : "Check again", null, () => cxRunCheck(el, row), "tool outline small",
        { "aria-disabled": cx.running[row.key] ? "true" : null, "data-fkey": `again:${row.key}` })),
    h("div", { class: `cx-status ${word[0]}` }, h("span", { class: `pill-s ${word[0]}` }, word[1]), h("span", {}, cxHeadline(r))),
    r.signed_in ? h("dl", { class: "cx-check-kv" },
      h("dt", {}, "Signed in as"), h("dd", {}, cxSignedInAs(r, row) || "·"),
      h("dt", {}, "Scope"), h("dd", {}, cxScope(r) || "·"),
      h("dt", {}, "You may"), h("dd", {}, may || "·")) : null,
    r.problems.length ? [h("h3", {}, "Problems"), r.problems.map((p) => h("div", { class: "cx-prob" },
      h("b", {}, p.reason), h("span", { class: "small" }, p.fix)))] : null);
}
