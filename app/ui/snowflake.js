// Snowflake in the app (Preview), from approved mockup ux/platform-parity/mockup.html, screens 3a to 5c:
//   Workspaces > Snowflake (SF-004): a connection's databases, schemas, tables and views, and a table's or
//     view's columns, read with SHOW as the connection's role (snowflake_objects, snowflake_object). SHOW
//     needs no warehouse, so nothing resumes, no credits are used and nothing asks first.
//   Monitor > Snowflake (SF-005): your own recent queries (snowflake_history). Reading runs one query on the
//     connection's warehouse, which resumes and uses credits, so it waits for a confirm that names the
//     warehouse, the account and its auto-suspend; the engine runs it only under a RemoteAuthorization.
//   Optimize > Cost and savings > Snowflake credits (SF-006): credits each warehouse used per day
//     (snowflake_credits), after the same kind of confirm. Credits stay credits: no price is applied.
// Connections come from Settings > Connections (engine_profiles). Results stay for this session.

const sfState = {
  conns: null, connection: "", who: "", filter: "", filterTyped: null,
  // Workspaces > Snowflake: the tree, keyed by "db" and "db/schema", and the object on the right.
  open: {}, lists: {}, pick: null, detail: null, notice: null, reveal: null,
  history: { hours: 24, read: null, error: "", reading: false, query: null },
  credits: { read: null, error: "", reading: false },
  // Monitor > Snowflake's views beside Queries (Preview sfMonitor): each list from SHOW, each history read
  // only on a click, after the same confirm as query history.
  // reveal: a task Find (Ctrl+K) opened ("db.schema.name"), shown and focused once its list is drawn.
  monitor: { view: "queries", hours: 24, table: "", lists: {}, runs: {}, errors: {}, reading: "", run: null, reveal: null },
  // Workspaces > Snowflake > Compute: the warehouses SHOW WAREHOUSES listed, and the one opened.
  compute: { read: null, loading: false, pick: "", seq: 0 },
};
const SF_NO_ASK = "kf.snowflake.history.noask";   // per account and warehouse, on this PC (the confirm's checkbox)

async function sfConnections(force = false) {
  if (sfState.conns && !force) return sfState.conns;
  const data = await rpc("engine_profiles").catch(() => ({ profiles: [] }));
  const conns = [];
  for (const p of data.profiles || []) {
    for (const c of p.connections || []) {
      if (c.platform !== "snowflake") continue;
      conns.push({ key: `profile:${p.id}:${c.id}`, name: c.label || c.id, account: c.account || "", user: c.user || "", role: c.role || "",
        method: c.method || "", cli: c.cli || "", warehouse: c.warehouse_id || "", database: c.catalog || "" });
    }
  }
  sfState.conns = conns;
  sfUse(conns.some((c) => c.key === sfState.connection) ? sfState.connection : conns[0]?.key || "");
  return conns;
}

// Every list and read on these screens belongs to the connection it came from, and to who that connection
// signs in as. Workspaces, Monitor and Cost each have a picker for the one shared connection, and Settings
// can point a connection at another account, user or role under the same key, so either change drops
// what was read: the tree, the open item, the history and the credits. Otherwise the tree drew one
// account's databases under another, and expanding one sent its names in a query on the new connection.
// The connections are read again on each visit, so an edit in Settings is seen. (A Snowflake CLI
// connection changed outside the app keeps its name here, so that change isn't seen.)
const sfWho = (key) => {
  const c = (sfState.conns || []).find((x) => x.key === key);
  return JSON.stringify([key, c?.account || "", c?.user || "", c?.role || "", c?.method || "", c?.cli || ""]);
};
function sfUse(key) {
  const who = sfWho(key);
  if (who === sfState.who) return;
  Object.assign(sfState, { connection: key, who });
  Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null, notice: null });
  Object.assign(sfState.history, { read: null, error: "", query: null });
  Object.assign(sfState.credits, { read: null, error: "" });
  Object.assign(sfState.compute, { read: null, loading: false, pick: "" });
}
const sfConn = () => (sfState.conns || []).find((c) => c.key === sfState.connection);

function sfStatus(tone, pill, text) {
  return h("div", { class: `sf-status ${tone}`, role: "status" }, h("span", { class: `pill-s ${tone}` }, pill), h("span", {}, text));
}

function sfNoConnection() {
  return h("section", { class: "card pad sf-none" },
    sfStatus("neu", "Not set up", "There's no Snowflake connection on this PC yet. Add one in Settings > Connections."),
    h("div", { class: "sf-btns" }, btn("Open Connections", null, () => { state.settingsTab = "connections"; go("settings"); }, "tool primary")));
}

function sfWhen(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toDateString() === new Date().toDateString() ? `Today ${timeText(d)}` : dateTimeText(d);
}

// Mid-sentence: "today at 7:33 PM", or "on" a date and time.
function sfReadAt(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toDateString() === new Date().toDateString() ? `today at ${timeText(d)}` : `on ${dateTimeText(d)}`;
}

// ---------- Workspaces > Snowflake (SF-004) ----------

// The Snowflake tab of Workspaces opens the view it was last on: Objects, or Compute (Preview).
let sfLastView = "snowflake_objects";
function sfViews(active) {
  sfLastView = active;
  const views = [["snowflake_objects", "Objects"], ["snowflake_compute", "Compute"]];
  return h("div", { class: "row dbx-views" },
    h("div", { class: "seg", role: "tablist", "aria-label": "Snowflake views" }, views.map(([view, label]) => {
      const b = h("button", { class: active === view ? "on" : null, role: "tab", "aria-selected": String(active === view),
        onclick: () => go(view) }, label);
      return view === "snowflake_compute" ? preview("sfCompute", b) : b;
    })));
}

async function renderSnowflakeObjects() {
  const body = h("div", { class: "sf-objects" }, loading("Reading Snowflake connections…"));
  setView(h("div", { class: "page" }, h("h1", {}, "Workspaces"), workspacesTabs("snowflake_objects"),
    pageIntro("Databases, schemas, tables and views in a Snowflake account, as your connection's role sees them. ", learnMore("workspaces")),
    previewShown() && PREVIEW_FEATURES.sfCompute ? sfViews("snowflake_objects") : null, body));
  const conns = await sfConnections(true);
  if (state.view !== "snowflake_objects") return;
  if (!conns.length) { body.replaceChildren(sfNoConnection()); return; }
  sfObjectsDraw(body);
  if (!sfState.lists[""]) sfLoad(body, "", { kind: "databases" });
  sfRevealPick(body);
}

// A table or view Find (Ctrl+K) opened (find-lists.js): its database and schema are open, their lists are read
// if they aren't yet, and it's picked, as a click on it in the tree would.
function sfRevealPick(body) {
  const r = sfState.reveal;
  sfState.reveal = null;
  if (!r || !sfState.connection) return;
  const key = `${r.database}/${r.schema}`;
  Object.assign(sfState.open, { [r.database]: true, [key]: true });
  if (!sfState.lists[r.database]) sfLoad(body, r.database, { kind: "schemas", database: r.database });
  if (!sfState.lists[`${key}/tables`]) {
    sfLoad(body, `${key}/tables`, { kind: "tables", database: r.database, schema: r.schema });
    sfLoad(body, `${key}/views`, { kind: "views", database: r.database, schema: r.schema });
  }
  sfOpenObject(body, { database: r.database, schema: r.schema, name: r.name, view: !!r.view });
}

function sfRole() {
  const role = sfConn()?.role;
  return role ? `role ${role}` : "your default role";
}

function sfObjectsDraw(body) {
  // The app can redraw the page while a list is being read (the page is drawn again into a new body): the
  // answer then goes to the page on screen now, not the one it was asked from, or it would never show.
  if (!body.isConnected) body = state.view === "snowflake_objects" ? document.querySelector("#view .sf-objects") : null;
  if (!body || !sfState.conns) return;
  const conn = sfConn();
  // What's typed in the filter but not applied yet survives a redraw too.
  const filter = h("input", { "aria-label": "Filter", placeholder: "Starts with (case sensitive)", value: sfState.filterTyped ?? sfState.filter, spellcheck: "false",
    oninput: (e) => { sfState.filterTyped = e.target.value; },
    onkeydown: (e) => { if (e.key === "Enter") { sfState.filter = e.target.value; sfReload(body); } } });
  const head = h("div", { class: "row wrap sf-head" },
    h("label", { class: "sf-inline" }, h("b", {}, "Connection"), h("select", { "aria-label": "Connection", onchange: (e) => { sfUse(e.target.value); sfReload(body); } },
      sfState.conns.map((c) => h("option", { value: c.key, selected: c.key === sfState.connection }, `${c.name}${c.account ? ` (${c.account})` : ""}`)))),
    conn.role ? h("span", { class: "muted-text small" }, `Role ${conn.role}`) : null,
    h("span", { class: "grow" }),
    h("label", { class: "sf-inline" }, h("b", {}, "Filter"), filter),
    btn("Refresh", null, () => { sfState.filter = filter.value; sfReload(body); }, "tool outline small"));
  // A node opened by keyboard keeps the focus through the redraw, as in the Databricks catalog (EA-030, Narrator checklist 2.3.5).
  keepFocus(body, () => body.replaceChildren(head,
    h("p", { class: "muted-text small sf-note" }, `Read with SHOW as ${sfRole()}. No warehouse is used, so nothing resumes and no credits are used.`),
    h("div", { class: "sf-split" }, h("section", { class: "card pad sf-tree-card", "aria-label": "Snowflake objects" }, sfTree(body)), sfDetail(body))));
}

function sfReload(body) {
  Object.assign(sfState, { open: {}, lists: {}, pick: null, detail: null, notice: null, filterTyped: null });
  sfObjectsDraw(body);
  sfLoad(body, "", { kind: "databases" });
}

// One list of the tree (databases, a database's schemas, or a schema's tables or views), page by page.
async function sfLoad(body, key, params, more = false) {
  const was = sfState.lists[key];
  sfState.lists[key] = { ...(was || { items: [] }), loading: true };
  sfObjectsDraw(body);
  const conn = sfState.connection, who = sfState.who;
  const prefix = params.kind === "tables" || params.kind === "views" ? sfState.filter : "";
  const out = await rpc("snowflake_objects", { connection: conn, ...params, prefix, after: more ? was?.next || "" : "" })
    .catch((err) => ({ ok: false, error: friendlyError(err).text, items: [] }));
  if (who !== sfState.who) return;
  sfState.lists[key] = out.ok ? { items: [...(more ? was?.items || [] : []), ...out.items], next: out.next } : { items: [], error: out.error };
  // Find (Ctrl+K) finds the tables and views read here, every page of them (find-lists.js, PB-149).
  if (out.ok && (params.kind === "tables" || params.kind === "views")) {
    const c = (sfState.conns || []).find((x) => x.key === conn);
    findRecord("snowflake", { key: conn, name: c?.name || conn, role: c?.role || "" }, who,
      { kind: params.kind, database: params.database, schema: params.schema, prefix }, sfState.lists[key].items);
  }
  if (!out.ok && params.kind === "schemas") sfState.notice = { key, text: out.error };
  sfObjectsDraw(body);
}

function sfTree(body) {
  const dbs = sfState.lists[""];
  if (!dbs || (dbs.loading && !dbs.items.length)) return loading("Reading databases…");
  if (dbs.error) return h("p", { class: "small sf-error" }, dbs.error);
  if (!dbs.items.length) return h("p", { class: "muted-text small" }, `${sfRole()[0].toUpperCase()}${sfRole().slice(1)} sees no database.`);
  const row = (depth, label, attrs = {}, count = null) => h("li", { class: `sf-node i${depth}${attrs.on ? " on" : ""}${attrs.muted ? " muted" : ""}` },
    attrs.onclick ? h("button", { type: "button", class: "sf-node-btn", onclick: attrs.onclick, "aria-expanded": attrs.expanded ?? null, "data-fkey": attrs.fkey ?? null,
      "aria-current": attrs.on ? "true" : null }, label) : h("span", {}, label),
    count !== null ? h("span", { class: "sf-count" }, count) : null);
  const more = (depth, key, params) => {
    const list = sfState.lists[key];
    if (!list?.next) return null;
    return row(depth, list.loading ? "Reading…" : "More…", { muted: true, onclick: () => sfLoad(body, key, params, true) });
  };
  const items = [];
  for (const db of dbs.items) {
    const open = !!sfState.open[db.name];
    items.push(row(0, [ucArrow(open), db.name], { expanded: String(open), fkey: `d:${db.name}`, on: sfState.notice?.key === db.name,
      onclick: () => {
        sfState.open[db.name] = !open;
        sfState.notice = null;
        if (!open && !sfState.lists[db.name]) sfLoad(body, db.name, { kind: "schemas", database: db.name });
        else sfObjectsDraw(body);
      } }));
    if (!open) continue;
    const schemas = sfState.lists[db.name];
    if (!schemas || schemas.loading && !schemas.items.length) { items.push(row(1, "Reading…", { muted: true })); continue; }
    if (schemas.error) continue;
    for (const sc of schemas.items) {
      const key = `${db.name}/${sc.name}`;
      const scOpen = !!sfState.open[key];
      items.push(row(1, [ucArrow(scOpen), sc.name], { expanded: String(scOpen), fkey: `s:${key}`, onclick: () => {
        sfState.open[key] = !scOpen;
        if (!scOpen && !sfState.lists[`${key}/tables`]) {
          sfLoad(body, `${key}/tables`, { kind: "tables", database: db.name, schema: sc.name });
          sfLoad(body, `${key}/views`, { kind: "views", database: db.name, schema: sc.name });
        } else sfObjectsDraw(body);
      } }));
      if (!scOpen) continue;
      for (const [kind, label, isView] of [["tables", "Tables", false], ["views", "Views", true]]) {
        const list = sfState.lists[`${key}/${kind}`];
        const groupKey = `${key}/${kind}`;
        const shut = sfState.open[groupKey] === false;
        const count = list && !list.loading && !list.error ? (list.next ? `${list.items.length}+` : String(list.items.length)) : null;
        items.push(row(2, [ucArrow(!shut), label], { expanded: String(!shut), fkey: `g:${groupKey}`, onclick: () => { sfState.open[groupKey] = shut; sfObjectsDraw(body); } }, count));
        if (shut) continue;
        if (!list || list.loading && !list.items.length) { items.push(row(3, "Reading…", { muted: true })); continue; }
        if (list.error) { items.push(h("li", { class: "sf-node i3 small sf-error" }, list.error)); continue; }
        for (const t of list.items) {
          const on = sfState.pick?.database === db.name && sfState.pick?.schema === sc.name && sfState.pick?.name === t.name && sfState.pick?.view === isView;
          items.push(row(3, t.name, { on, onclick: () => sfOpenObject(body, { database: db.name, schema: sc.name, name: t.name, view: isView }) }));
        }
        items.push(more(3, groupKey, { kind, database: db.name, schema: sc.name }));
      }
    }
    items.push(more(1, db.name, { kind: "schemas", database: db.name }));
  }
  items.push(more(0, "", { kind: "databases" }));
  return h("ul", { class: "sf-tree", "aria-label": "Snowflake objects" }, items.filter(Boolean));
}

async function sfOpenObject(body, pick) {
  Object.assign(sfState, { pick, detail: null, notice: null });
  sfObjectsDraw(body);
  const conn = sfState.connection, who = sfState.who;
  const out = await rpc("snowflake_object", { connection: conn, ...pick })
    .catch((err) => ({ ok: false, error: friendlyError(err).text }));
  if (who !== sfState.who || sfState.pick !== pick) return;
  sfState.detail = out;
  sfObjectsDraw(body);
}

const SF_KIND = { TABLE: "Table", TRANSIENT: "Transient table", TEMPORARY: "Temporary table", EXTERNAL: "External table", DYNAMIC: "Dynamic table" };

// A column's type the way Snowflake writes it: FIXED is NUMBER(p,s), TEXT is VARCHAR(n), REAL is FLOAT.
function sfType(c) {
  if (c.type === "FIXED") return `NUMBER(${c.precision ?? 38},${c.scale ?? 0})`;
  if (c.type === "TEXT") return c.length ? `VARCHAR(${c.length})` : "VARCHAR";
  if (c.type === "REAL") return "FLOAT";
  if (c.type === "BINARY" && c.length) return `BINARY(${c.length})`;
  return c.type;
}

function sfQuoted(name) {
  return /^[A-Z_][A-Z0-9_$]*$/.test(name) ? name : `"${name.replace(/"/g, '""')}"`;
}

// The SQL page's ref for the connection on screen (sqlplatform.js, WR-1091): its warehouse, if it names one.
function sfSqlRef() {
  const c = (sfState.conns || []).find((x) => x.key === sfState.connection);
  if (!c?.warehouse) return null;
  return { kind: "snowflake", connection: c.key, name: c.warehouse, conn_name: c.name, where: c.account, role: c.role, warehouse: c.warehouse };
}

function sfDetail(body) {
  const notice = sfState.notice;
  if (notice) return h("section", { class: "card pad sf-detail" }, sfStatus("wrn", "Not visible", notice.text));
  const pick = sfState.pick;
  if (!pick) return null;
  const d = sfState.detail;
  const full = `${pick.database}.${pick.schema}.${pick.name}`;
  if (!d) return h("section", { class: "card pad sf-detail" }, h("h2", { class: "mono" }, full), loading("Reading columns…"));
  if (!d.ok) return h("section", { class: "card pad sf-detail" }, sfStatus("wrn", "Not visible", d.error));
  const o = d.object || {};
  const cols = d.columns || { items: [], total: 0 };
  const kv = (pairs) => h("dl", { class: "sf-kv" }, pairs.filter(([, v]) => v !== "" && v !== null && v !== undefined)
    .map(([k, v, cls]) => [h("dt", {}, k), h("dd", { class: cls || null }, v)]));
  const left = cols.total - cols.items.length;
  const moreRow = (span) => left > 0 ? h("tr", {}, h("td", { colspan: span, class: "muted-text small" }, `… ${left.toLocaleString()} more`,
    " ", btn("Show more", null, async () => {
      const next = await attempt(() => rpc("snowflake_object", { connection: sfState.connection, ...pick, offset: cols.next }), "Couldn't read more columns");
      if (next?.ok && sfState.pick === pick) { d.columns = { ...next.columns, items: [...cols.items, ...next.columns.items] }; sfObjectsDraw(body); }
    }, "tool link small"))) : null;
  const copy = btn("Copy name", null, () => copyText(`${sfQuoted(pick.database)}.${sfQuoted(pick.schema)}.${sfQuoted(pick.name)}`, "Name"), "tool outline");
  if (d.kind === "view") {
    const pill = o.materialized ? "Materialized view" : o.secure ? "Secure view" : "View";
    return h("section", { class: "card pad sf-detail" },
      h("div", { class: "row" }, h("h2", { class: "grow mono" }, full), h("span", { class: "pill-s neu" }, pill)),
      kv([["Owner", o.owner], ["Secure", o.secure ? "Yes" : "No"]]),
      h("h3", {}, "Definition"),
      h("div", { class: "sf-ev" }, h("pre", {}, o.text || (o.secure ? "Hidden: only the view's owner can see a secure view's definition." : "Snowflake gave no definition."))),
      h("h3", {}, `Columns (${cols.total.toLocaleString()})`),
      h("div", { class: "table-wrap" }, h("table", { class: "list sf-cols" },
        h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Type"))),
        h("tbody", {}, cols.items.map((c) => h("tr", {}, h("td", { class: "mono" }, c.name), h("td", { class: "mono" }, sfType(c)))), moreRow(2)))),
      sqlPlatformTablePreview(sfState, sfSqlRef(), [pick.database, pick.schema, pick.name]),
      h("div", { class: "sf-btns" }, sqlPlatformOpenButton(sfSqlRef(), [pick.database, pick.schema, pick.name]), copy));
  }
  return h("section", { class: "card pad sf-detail" },
    h("div", { class: "row" }, h("h2", { class: "grow mono" }, full), h("span", { class: "pill-s neu" }, SF_KIND[o.kind] || "Table")),
    kv([["Rows", o.rows === null || o.rows === undefined ? "" : o.rows.toLocaleString()], ["Size", sizeText(o.bytes)], ["Owner", o.owner],
      ["Created", (o.created_on || "").slice(0, 10)], ["Clustered by", o.cluster_by, "mono"]]),
    h("h3", {}, `Columns (${cols.total.toLocaleString()})`),
    h("div", { class: "table-wrap" }, h("table", { class: "list sf-cols" },
      h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Type"), h("th", {}, "Null"), h("th", {}, "Comment"))),
      h("tbody", {}, cols.items.map((c) => h("tr", {}, h("td", { class: "mono" }, c.name), h("td", { class: "mono" }, sfType(c)),
        h("td", {}, c.nullable ? "Yes" : "No"), h("td", {}, c.comment))), moreRow(4)))),
    sqlPlatformTablePreview(sfState, sfSqlRef(), [pick.database, pick.schema, pick.name]),
    h("div", { class: "sf-btns" }, sqlPlatformOpenButton(sfSqlRef(), [pick.database, pick.schema, pick.name]), copy,
      btn("Copy a SELECT", null, () => copySelect(`SELECT * FROM ${sfQuoted(pick.database)}.${sfQuoted(pick.schema)}.${sfQuoted(pick.name)} LIMIT 100;`,
        "a Snowflake worksheet"), "tool outline")));
}

// ---------- Workspaces > Snowflake > Compute (Preview), from mockup ux/platform-parity-next screen 1 ----------
// The warehouses the connection's role sees, read with SHOW WAREHOUSES (snowflake_warehouses): no warehouse
// is used, so nothing resumes and no warehouse credits are used. Nothing here starts, stops or resizes one.

async function renderSnowflakeCompute() {
  if (!previewShown() || !PREVIEW_FEATURES.sfCompute) return go("snowflake_objects");
  const body = h("div", { class: "sf-objects sf-compute" }, loading("Reading Snowflake connections…"));
  setView(h("div", { class: "page" }, h("h1", {}, "Workspaces"), workspacesTabs("snowflake_objects"), sfViews("snowflake_compute"), body));
  const conns = await sfConnections(true);
  if (state.view !== "snowflake_compute") return;
  if (!conns.length) { body.replaceChildren(sfNoConnection()); return; }
  sfComputeDraw(body);
  if (!sfState.compute.read && !sfState.compute.loading) sfComputeLoad(body);
}

async function sfComputeLoad(body) {
  const c = sfState.compute;
  const seq = ++c.seq;
  Object.assign(c, { read: null, loading: true });
  sfComputeDraw(body);
  const who = sfState.who;
  const out = await rpc("snowflake_warehouses", { connection: sfState.connection })
    .catch((err) => ({ ok: false, error: friendlyError(err).text, items: [] }));
  if (seq !== c.seq || who !== sfState.who) return;
  Object.assign(c, { read: { ...out, at: Date.now() }, loading: false });
  if (c.pick && !(out.items || []).some((w) => w.name === c.pick)) c.pick = "";
  sfComputeDraw(body);
  announce(out.ok ? `${out.items.length} warehouse${out.items.length === 1 ? "" : "s"} read` : "The warehouses couldn't be read");
}

const SF_WH_STATE = { started: ["pass", "Started"], suspended: ["neu", "Suspended"], resuming: ["info", "Resuming"],
  suspending: ["info", "Suspending"], resizing: ["info", "Resizing"] };
function sfWhState(w) {
  const [tone, label] = SF_WH_STATE[w.state] || ["neu", w.state ? w.state[0].toUpperCase() + w.state.slice(1) : "Unknown"];
  return h("span", { class: `pill-s ${tone}` }, label);
}
const sfMinutes = (secs) => (secs ? `After ${secs < 60 ? `${secs} s` : `${Math.round(secs / 60)} min`}` : "Never");
const sfQueries = (w) => (w.running || w.queued ? `${w.running ?? 0} running · ${w.queued ?? 0} queued` : "—");

// Open in SQL editor runs on the connection's own warehouse, so only that warehouse has it; the others say how.
function sfWhOpen(w, primary = false) {
  const ref = sfSqlRef();
  if (!ref || !sqlPlatformsOn()) return null;
  if (String(ref.warehouse).toUpperCase() !== w.name.toUpperCase()) return null;
  return btn("Open in SQL editor", null, () => openSqlQuery(ref), primary ? "tool primary" : "tool outline small",
    { title: `The SQL page on ${w.name}, as ${sfRole()}` });
}

function sfComputeDraw(body) {
  if (!body.isConnected) body = state.view === "snowflake_compute" ? document.querySelector("#view .sf-compute") : null;
  if (!body || !sfState.conns) return;
  const c = sfState.compute;
  const head = h("div", { class: "row wrap sf-head" },
    h("label", { class: "sf-inline" }, h("b", {}, "Connection"), h("select", { "aria-label": "Connection", onchange: (e) => { sfUse(e.target.value); sfComputeLoad(body); } },
      sfState.conns.map((x) => h("option", { value: x.key, selected: x.key === sfState.connection }, `${x.name}${x.account ? ` (${x.account})` : ""}${x.role ? ` · role ${x.role}` : ""}`)))),
    h("span", { class: "grow" }),
    // While a read is out, Refresh says so and does nothing, rather than sending a second read.
    btn("Refresh", null, () => { if (!c.loading) sfComputeLoad(body); }, "tool outline small", { "aria-disabled": c.loading ? "true" : null }));
  const note = h("p", { class: "muted-text small sf-note" }, "Read with SHOW WAREHOUSES, which needs no running warehouse and uses no warehouse credits. ",
    "Nothing on this page starts, stops or resizes a warehouse. Your role sees only the warehouses it has a privilege on.");
  const out = c.read;
  let main;
  if (!out) main = loading("Reading warehouses…");
  else if (!out.ok) main = h("section", { class: "card pad sf-detail" }, sfStatus("wrn", "Not read", out.error || "Snowflake didn't list the warehouses. Check the connection in Settings > Connections, then Refresh."));
  else if (c.pick) main = sfWhDetail(body, out.items.find((w) => w.name === c.pick));
  else if (!out.items.length) {
    main = h("section", { class: "card pad sf-detail" }, sfStatus("neu", "None visible",
      `${sfRole()[0].toUpperCase()}${sfRole().slice(1)} can't see any warehouse. Ask your Snowflake admin for USAGE or MONITOR on the warehouses you need.`));
  } else {
    const rows = out.items.map((w) => h("tr", {},
      h("td", {}, btn(w.name, null, () => { c.pick = w.name; c.focus = "detail"; sfComputeDraw(body); }, "tool link mono sf-wh-name", { title: `Details of ${w.name}`, "data-wh": w.name })),
      h("td", {}, sfWhState(w)), h("td", {}, w.size), h("td", {}, w.type), h("td", {}, sfMinutes(w.auto_suspend)),
      h("td", {}, w.auto_resume === null ? "" : w.auto_resume ? "On" : "Off"), h("td", {}, sfQueries(w)), h("td", { class: "mono" }, w.owner),
      h("td", {}, sfWhOpen(w))));
    main = h("section", { class: "card pad sf-detail" },
      h("div", { class: "table-wrap" }, h("table", { class: "list sf-warehouses" },
        h("thead", {}, h("tr", {}, ["Warehouse", "State", "Size", "Type", "Auto-suspend", "Auto-resume", "Queries now", "Owner"].map((t) => h("th", { scope: "col" }, t)),
          h("th", { scope: "col" }, h("span", { class: "sr-only" }, "Actions")))),
        h("tbody", {}, rows))),
      h("p", { class: "muted-text small" }, `${out.items.length.toLocaleString()} warehouse${out.items.length === 1 ? "" : "s"} · read ${timeText(new Date(out.at))}`,
        out.more ? " · only the first 500 are listed" : ""));
  }
  keepFocus(body, () => body.replaceChildren(head, note, main));
  // Opening a warehouse moves focus to its heading; Back returns it to that warehouse's name in the list.
  const to = c.focus; c.focus = "";
  if (to === "detail") body.querySelector(".sf-detail h2")?.focus();
  else if (to) [...body.querySelectorAll(".sf-wh-name")].find((b) => b.dataset.wh === to)?.focus();
}

function sfWhDetail(body, w) {
  const c = sfState.compute;
  const back = btn("Back to the list", null, () => { c.focus = c.pick; c.pick = ""; sfComputeDraw(body); }, "tool outline");
  if (!w) return h("section", { class: "card pad sf-detail" }, sfStatus("neu", "Not listed", "That warehouse isn't listed any more."), h("div", { class: "sf-btns" }, back));
  const kv = (pairs) => h("dl", { class: "sf-kv" }, pairs.filter(([, v]) => v !== "" && v !== null && v !== undefined)
    .map(([k, v, cls]) => [h("dt", {}, k), h("dd", { class: cls || null }, v)]));
  const clusters = w.min_clusters && w.max_clusters
    ? `${w.min_clusters === w.max_clusters ? w.min_clusters : `${w.min_clusters} to ${w.max_clusters}`}${w.max_clusters > 1 && w.scaling_policy ? `, scaling policy ${w.scaling_policy}` : ""}` : "";
  const ref = sfSqlRef();
  const other = ref && sqlPlatformsOn() && String(ref.warehouse).toUpperCase() !== w.name.toUpperCase();
  return h("section", { class: "card pad sf-detail" },
    h("div", { class: "row" }, h("h2", { class: "grow mono", tabindex: "-1" }, w.name), sfWhState(w)),
    kv([["Size", w.credits_per_hour ? `${w.size} (${w.credits_per_hour} credit${w.credits_per_hour === 1 ? "" : "s"} an hour${w.max_clusters > 1 ? " per cluster" : ""} while running, Snowflake's published rate)` : w.size],
      ["Type", w.type], ["Clusters", clusters], ["Auto-suspend", w.auto_suspend ? `${sfMinutes(w.auto_suspend)} idle` : "Never"],
      ["Auto-resume", w.auto_resume === null ? "" : w.auto_resume ? "On. A query sent to it starts it." : "Off. It runs only after someone resumes it."],
      ["Queries now", sfQueries(w)], ["Resource monitor", w.resource_monitor, "mono"], ["Owner", w.owner, "mono"], ["Comment", w.comment]]),
    h("div", { class: "callout sf-wh-note", role: "note" }, "Credits this warehouse used are on Optimize > Cost and savings > Snowflake credits. To change its size or schedule, use Snowflake.",
      other ? ` The SQL page runs on the connection's warehouse, ${ref.warehouse}. To run on this one, pick it for the connection in Settings > Connections.` : ""),
    h("div", { class: "sf-btns" }, back, sfWhOpen(w, true)));
}

// ---------- the confirm before a read that runs on a warehouse ----------

// What a read runs on, in the confirm's words: the warehouse, the account, the role and its auto-suspend.
function sfRunsOn(ask) {
  const w = ask.warehouse || {};
  const mins = w.auto_suspend ? Math.round(w.auto_suspend / 60) : 0;
  const until = w.auto_suspend ? `until its own auto-suspend (${mins} minute${mins === 1 ? "" : "s"})`
    : w.auto_suspend === 0 ? "until someone suspends it, because it has no auto-suspend" : "until its own auto-suspend";
  return h("p", { class: "text" }, "This runs one query on warehouse ", h("b", {}, w.name || ask.warehouse_name || ""), " in ", h("b", {}, ask.account),
    ask.role ? `, as role ${ask.role}` : ", as your default role",
    `. If the warehouse is suspended, it resumes, and it uses credits ${until}.`,
    w.error ? ` Its state couldn't be read: ${w.error}` : "");
}

// Resolves { ok, remember }. Cancel, Escape and a click outside are Cancel. Reading changes nothing, so the
// read is the primary button (UX-018 keeps the red one for deleting or overwriting).
function sfConfirm(title, lead, items, okLabel, remember = false) {
  return new Promise((resolve) => {
    let settled = false;
    const box = remember ? h("input", { type: "checkbox" }) : null;
    const done = (ok) => { if (settled) return; settled = true; const r = { ok, remember: !!box?.checked }; closeDialog(); resolve(r); };
    showDialog(title, h("div", { class: "sf-confirm" }, lead, h("ul", { class: "gate-list" }, items.map((t) => h("li", {}, t))),
      box ? h("label", { class: "check" }, box, "Don't ask again for this warehouse on this PC") : null),
    [btn("Cancel", null, () => done(false), "tool outline"), btn(okLabel, null, () => done(true), "tool primary")],
    () => { if (!settled) { settled = true; resolve({ ok: false, remember: false }); } });
  });
}

function sfNoAsk() {
  try { return JSON.parse(localStorage.getItem(SF_NO_ASK) || "[]"); } catch { return []; }
}
// Whether "Don't ask again" was ticked for this account and warehouse. Snowflake's unquoted names ignore case.
const sfSameWh = (a, b) => String(a).toUpperCase() === String(b).toUpperCase();
const sfNoAskHas = (id) => sfNoAsk().some((x) => sfSameWh(x, id));
function sfNoAskClear(id) {
  try { localStorage.setItem(SF_NO_ASK, JSON.stringify(sfNoAsk().filter((x) => !sfSameWh(x, id)))); } catch { /* nothing kept to clear */ }
}
// A read can skip the confirm only on a warehouse SHOW WAREHOUSES says is running: one that is suspended
// (or suspending, or whose state couldn't be read) would resume, so it always asks.
const SF_RUNNING = ["started", "resizing"];

// ---------- Monitor > Snowflake (SF-005) ----------

function snowflakeHistoryPanel() {
  const box = h("div", { class: "sf-history" }, loading("Reading Snowflake connections…"));
  sfHistoryLoad(box);
  if (!sfMonitorOn()) return box;
  const wrap = h("div", { class: "sf-monitor" }, sfMonitorTabs(), sfState.monitor.view === "queries" ? box : h("div", { class: "sf-mon" }));
  if (sfState.monitor.view !== "queries") sfConnections(true).then((conns) => { if (conns.length) sfMonDraw(); });
  return wrap;
}

async function sfHistoryLoad(box) {
  const conns = await sfConnections(true);
  if (state.view !== "monitor" || monitorPage.panel !== "snowflake") return;
  // With no connection, each Snowflake view says so under the same tabs, so the tabs don't come and go.
  if (!conns.length) { (box.isConnected ? box : sfMonBox() || box).replaceChildren(sfNoConnection()); return; }
  if (conns.length > 1) {
    monitorSlots.views?.replaceChildren(h("select", { class: "group-select", "aria-label": "Snowflake connection",
      onchange: (e) => { sfUse(e.target.value); sfMonForget(); render(); } },
    conns.map((c) => h("option", { value: c.key, selected: c.key === sfState.connection }, c.name))));
  }
  sfHistoryDraw(box);
}

function sfHistoryDraw(box) {
  const live = box.isConnected ? box : document.querySelector(".sf-history");
  if (!live) return;
  const hs = sfState.history;
  const conn = sfConn();
  if (hs.query) { live.replaceChildren(sfQueryDetail(live, hs.query)); return; }
  const read = hs.read;
  const head = h("div", { class: "row wrap" }, h("h2", { class: "grow" }, "Your queries"),
    h("label", { class: "sf-inline" }, h("b", {}, "Last"), h("select", { "aria-label": "Last", onchange: (e) => { hs.hours = Number(e.target.value); } },
      [[24, "24 hours", null], [167, "7 days", "Snowflake keeps 7 days, less one hour, of your query history"]].map(([v, t, tip]) =>
        h("option", { value: v, selected: v === hs.hours, title: tip }, t)))),
    btn(hs.reading ? "Reading…" : read ? "Read again..." : "Read history...", null, () => sfHistoryRead(live), read ? "tool outline" : "tool primary",
      { disabled: hs.reading || null }),
    conn.warehouse && sfNoAskHas(`${conn.account}/${conn.warehouse}`) ? btn("Ask again before reading", null, () => {
      sfNoAskClear(`${conn.account}/${conn.warehouse}`);
      toast("KratosForge will ask before reading this warehouse's history again.");
      sfHistoryDraw(live);
    }, "tool link small") : null);
  const wh = conn.warehouse || "the connection's warehouse";
  live.replaceChildren(h("section", { class: "card pad sf-history-card", "aria-label": "Your queries" }, head,
    hs.error ? sfStatus("wrn", "Not read", hs.error)
      : !read ? sfStatus("neu", "Not read", `Reading your history runs one query on ${wh}, which uses credits. Choose Read history to see your queries.`)
        : [h("p", { class: "muted-text small sf-read-note" }, `Read ${sfWhen(read.read_at)} on ${read.warehouse}, which uses Snowflake credits while it runs.`),
          sfHistoryTable(live, read)]));
}

const SF_STATUS = { success: ["pass", "Succeeded"], failed_with_error: ["fail", "Failed"], failed_with_incident: ["fail", "Failed"],
  running: ["info", "Running"], queued: ["neu", "Queued"], resuming_warehouse: ["info", "Resuming warehouse"], blocked: ["wrn", "Blocked"] };
const sfStatusPill = (s) => { const [tone, text] = SF_STATUS[s] || ["neu", s || "Unknown"]; return h("span", { class: `pill-s ${tone}` }, text); };

function sfDuration(q) {
  const ms = q.duration_ms;
  if (q.status === "running" && q.started) {
    const mins = Math.max(0, Math.round((Date.now() - new Date(q.started).getTime()) / 60000));
    return `${mins} min so far`;
  }
  if (ms === null || ms === undefined) return "·";
  return ms < 60000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 60000)} min`;
}

function sfHistoryTable(box, read) {
  const qs = read.queries || [];
  if (!qs.length) return h("p", { class: "muted-text small" }, "You ran no queries in that time.");
  return h("div", { class: "table-wrap" }, h("table", { class: "list sf-queries" },
    h("thead", {}, h("tr", {}, ["Started", "Status", "Query", "Duration", "Warehouse", "Rows"].map((t) => h("th", {}, t)))),
    h("tbody", {}, qs.map((q) => h("tr", { class: `click${q.status.startsWith("failed") ? " flag" : ""}`, "aria-label": `Query ${q.query_id}`, tabindex: "0",
      onclick: () => { sfState.history.query = q; sfHistoryDraw(box); },
      onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); sfState.history.query = q; sfHistoryDraw(box); } } },
    h("td", {}, q.started ? timeText(new Date(q.started)) : "·"), h("td", {}, sfStatusPill(q.status)),
    h("td", { class: "mono sf-qtext" }, (q.text || "").replace(/\s+/g, " ")), h("td", {}, sfDuration(q)),
    h("td", {}, q.warehouse ? `${q.warehouse}${q.warehouse_size ? ` (${q.warehouse_size})` : ""}` : "·"),
    h("td", {}, q.rows === null || q.rows === undefined || q.status !== "success" ? "·" : q.rows.toLocaleString()))),
    h("tr", {}, h("td", { colspan: 6, class: "muted-text small" },
      `Query text is cut at ${read.text_chars || 500} characters, after anything that looks like a password or token is removed.`)))));
}

function sfQueryDetail(box, q) {
  const failed = q.status.startsWith("failed");
  const back = btn("Back to your queries", null, () => { sfState.history.query = null; sfHistoryDraw(box); }, "tool link small");
  return h("section", { class: "card pad sf-query", "aria-label": `Query ${q.query_id}` }, back,
    h("div", { class: "row" }, h("h2", { class: "grow" }, `Query ${q.query_id.slice(0, 14)}…`), sfStatusPill(q.status),
      btn("Copy query id", null, () => copyText(q.query_id, "Query id"), "tool outline small")),
    h("dl", { class: "sf-kv" },
      h("dt", {}, "Started"), h("dd", {}, `${sfWhen(q.started)}, ${sfDuration(q)}`),
      h("dt", {}, "Warehouse"), h("dd", {}, q.warehouse ? `${q.warehouse}${q.warehouse_size ? ` (${q.warehouse_size})` : ""}` : "·"),
      h("dt", {}, "Role"), h("dd", {}, q.role || "·"),
      h("dt", {}, "Database"), h("dd", {}, [q.database, q.schema].filter(Boolean).join(".") || "·")),
    failed ? [h("h3", {}, "Snowflake's error"), h("div", { class: "sf-ev" }, h("pre", {}, [q.error_code, q.error].filter(Boolean).join(": ")))] : null,
    h("h3", {}, "Query"), h("div", { class: "sf-ev" }, h("pre", {}, q.text)));
}

async function sfHistoryRead(box) {
  const hs = sfState.history;
  const conn = sfConn();
  const params = { connection: conn.key, hours: hs.hours };
  const who = sfState.who;  // a read that ends after the connection changed isn't kept
  const ask = await attempt(() => rpc("snowflake_history", params), "Couldn't read your query history");
  if (!ask) return;
  if (ask.needs_confirm) {
    const id = `${ask.account}/${ask.warehouse?.name}`;
    // A remembered choice skips the confirm only while the warehouse runs; a suspended one still asks.
    const remembered = sfNoAskHas(id) && SF_RUNNING.includes(ask.warehouse?.state);
    if (!remembered) {
      // Why it asks despite "Don't ask again": only when the box was ticked and the warehouse is suspended.
      const why = sfNoAskHas(id) && ask.warehouse?.state === "suspended"
        ? h("p", { class: "sf-why" }, `${ask.warehouse.name} is suspended, so reading resumes it and uses credits. That's why you're asked even though you ticked Don't ask again.`)
        : null;
      const answer = await sfConfirm("Read your query history from Snowflake?", [why, sfRunsOn(ask)],
        [`Reads INFORMATION_SCHEMA.QUERY_HISTORY_BY_USER in ${ask.database || "the connection's database"}: your own queries only.`, "Changes nothing in Snowflake."],
        "Read history", true);
      if (!answer.ok) return;
      if (answer.remember && !sfNoAskHas(id)) { try { localStorage.setItem(SF_NO_ASK, JSON.stringify([...sfNoAsk(), id])); } catch { /* asks again next time */ } }
    }
    hs.reading = true;
    sfHistoryDraw(box);
    const out = await attempt(() => rpc("snowflake_history", { ...params, confirmed: true, remembered }), "Couldn't read your query history");
    hs.reading = false;
    if (out && who === sfState.who) sfHistoryDone(out);
  } else if (who === sfState.who) sfHistoryDone(ask);
  sfHistoryDraw(box);
}

function sfHistoryDone(out) {
  const hs = sfState.history;
  if (out.ok) Object.assign(hs, { read: out, error: "" });
  else hs.error = out.error || "Your query history wasn't read.";
}

// ---------- Monitor > Snowflake > Tasks, Dynamic tables and Loads (Preview sfMonitor) ----------
// From approved mockup ux/platform-parity-next screen 2. Read only: nothing here runs, resumes, suspends or
// refreshes a task or a dynamic table, and no task's or table's SQL is read.

const sfMonitorOn = () => previewShown() && !!PREVIEW_FEATURES.sfMonitor;
const SF_MON_VIEWS = [["queries", "Queries"], ["tasks", "Tasks"], ["dynamic", "Dynamic tables"], ["loads", "Loads"]];
// What each history read is: its RPC, the table function it reads, and its confirm's words.
const SF_MON_READ = {
  tasks: { rpc: "snowflake_task_runs", fn: "TASK_HISTORY", what: "task run history", button: "Read run history…" },
  dynamic: { rpc: "snowflake_refreshes", fn: "DYNAMIC_TABLE_REFRESH_HISTORY", what: "refresh history", button: "Read refresh history…" },
  loads: { rpc: "snowflake_loads", fn: "COPY_HISTORY", what: "load history", button: "Read loads…" },
};

// A new connection forgets what the old one read.
function sfMonForget() { Object.assign(sfState.monitor, { lists: {}, runs: {}, errors: {}, run: null }); }

// Queries, Tasks, Dynamic tables, Loads: one tablist, only the selected tab in the Tab order.
function sfMonitorTabs() {
  const m = sfState.monitor;
  const pick = (view) => { m.view = view; m.run = null; render(); };
  const tabs = SF_MON_VIEWS.map(([view, label]) => h("button", { class: m.view === view ? "on" : null, role: "tab", id: `sf-mon-${view}`,
    "aria-selected": String(m.view === view), tabindex: m.view === view ? "0" : "-1", onclick: () => pick(view) }, label));
  // The app's own tab keys (app.js) move along the tabs with the arrows, Home and End, and select as they go.
  const list = h("div", { class: "seg sf-mon-tabs", role: "tablist", "aria-label": "Snowflake views" }, tabs);
  return h("div", { class: "row dbx-views" }, preview("sfMonitor", list));
}

const sfMonBox = () => document.querySelector(".sf-monitor .sf-mon");
const sfFull = (x) => [x.database, x.schema, x.name].filter(Boolean).join(".");
const SF_RUN_STATE = { succeeded: ["pass", "Succeeded"], failed: ["fail", "Failed"], skipped: ["neu", "Skipped"], cancelled: ["neu", "Cancelled"],
  executing: ["info", "Running"], scheduled: ["neu", "Scheduled"], failed_and_auto_suspended: ["fail", "Failed, suspended"],
  upstream_failed: ["fail", "Upstream failed"], upstream_canceled: ["neu", "Upstream cancelled"],
  loaded: ["pass", "Loaded"], "partially loaded": ["wrn", "Partly loaded"], "load failed": ["fail", "Load failed"], "load in progress": ["info", "Loading"] };
const sfRunPill = (state) => { const [tone, text] = SF_RUN_STATE[String(state).toLowerCase()] || ["neu", state || "Unknown"]; return h("span", { class: `pill-s ${tone}` }, text); };
const SF_SCHED = { started: ["pass", "Started"], running: ["pass", "Running"], suspended: ["neu", "Suspended"] };
const sfSchedPill = (state) => { const [tone, text] = SF_SCHED[state] || ["neu", state || "Unknown"]; return h("span", { class: `pill-s ${tone}` }, text); };
const sfAt = (iso) => (iso ? timeText(new Date(iso)) : "—");

// "USING CRON 0 2 * * * America/Chicago" -> "CRON 0 2 * * * America/Chicago"; "60 MINUTE" -> "Every 60 min".
function sfSchedule(t) {
  if (!t.schedule) return t.after.length ? `After ${t.after.map((a) => a.split(".").pop()).join(", ")}` : "Run by hand";
  const every = /^(\d+)\s*MINUTES?$/i.exec(t.schedule);
  return every ? `Every ${every[1]} min` : t.schedule.replace(/^USING\s+/i, "");
}

async function sfMonList(view, force = false) {
  const m = sfState.monitor;
  if (view === "loads" || (m.lists[view] && !force)) return;
  const who = sfState.who;
  m.lists[view] = null;
  const out = await attempt(() => rpc(view === "tasks" ? "snowflake_tasks" : "snowflake_dynamic_tables", { connection: sfState.connection }),
    view === "tasks" ? "Couldn't read the tasks" : "Couldn't read the dynamic tables");
  if (who !== sfState.who) return;
  m.lists[view] = out || { ok: false, items: [], error: "Snowflake didn't answer. Try Refresh." };
  // Find (Ctrl+K) finds the tasks listed here by name (find-lists.js, PB-149).
  if (out?.ok && view === "tasks") {
    const c = sfConn();
    findRecord("snowflake", { key: sfState.connection, name: c?.name || sfState.connection, role: c?.role || "" }, who,
      { kind: "tasks" }, out.items);
  }
  sfMonDraw();
}

function sfMonDraw() {
  const box = sfMonBox();
  if (!box || !sfState.conns) return;
  const m = sfState.monitor;
  const view = m.view;
  const read = SF_MON_READ[view];
  if (view !== "loads" && m.lists[view] === undefined) { sfMonList(view); }
  const list = m.lists[view];
  const runs = m.runs[view];
  const conn = sfConn() || {};
  const wh = conn.warehouse || "the connection's warehouse";
  const refresh = view === "loads" ? null
    : btn("Refresh", null, () => { if (list !== null) sfMonList(view, true); }, "tool outline small", { "aria-disabled": list === null ? "true" : null });
  // While a read is out the button says so and ignores presses; it stays focusable, so focus stays on it.
  const readBtn = btn(m.reading === view ? "Reading…" : read.button, null, () => sfMonRead(view), "tool primary",
    { "aria-disabled": m.reading === view ? "true" : null, "data-fkey": `sf-read-${view}` });
  const notes = {
    tasks: `Tasks come from SHOW TASKS, which needs no running warehouse. Their runs come from TASK_HISTORY, one SELECT on ${wh}, sent only when you ask.`,
    dynamic: `Read with SHOW DYNAMIC TABLES, which needs no running warehouse. Refresh history reads DYNAMIC_TABLE_REFRESH_HISTORY on ${wh}, sent only when you ask.`,
    loads: `COPY INTO and Snowpipe loads into one table, from COPY_HISTORY. It's one SELECT on ${wh}, sent only when you ask.`,
  };
  const head = h("div", { class: "row wrap sf-head" }, h("h2", { class: "grow" }, SF_MON_VIEWS.find(([v]) => v === view)[1]), refresh);
  let main;
  if (view === "loads") main = sfLoadsBody(runs);
  else if (list === null || list === undefined) main = loading(view === "tasks" ? "Reading tasks…" : "Reading dynamic tables…");
  else if (!list.ok) main = sfStatus("wrn", "Not read", list.error || "Snowflake didn't list them. Check the connection in Settings > Connections, then Refresh.");
  else main = view === "tasks" ? sfTasksBody(list, runs) : sfDynamicBody(list, runs);
  const error = m.errors[view] ? h("div", { id: `sf-${view}-error` }, sfStatus("wrn", "Not read", m.errors[view])) : null;
  const foot = runs && view !== "loads"
    ? h("p", { class: "muted-text small sf-read-note" }, `${view === "tasks" ? "Runs" : "Refreshes"} of the last ${runs.hours === 24 ? "24 hours" : `${runs.hours} hours`} · read on ${runs.warehouse} ${sfReadAt(runs.read_at)}`) : null;
  keepFocus(box, () => box.replaceChildren(h("section", { class: "card pad sf-mon-card", "aria-labelledby": `sf-mon-${view}` }, head,
    h("p", { class: "muted-text small sf-note" }, notes[view]),
    view === "loads" ? sfLoadsPick(readBtn) : null, error, main, foot,
    view === "loads" ? null : h("div", { class: "sf-btns" }, readBtn))));
  sfMonReveal(box);
}

// A task Find (Ctrl+K) opened: once the list is drawn, its row is marked, scrolled to and focused. A task the
// list no longer has is said so.
function sfMonReveal(box) {
  const m = sfState.monitor, full = m.reveal, list = m.lists.tasks;
  if (!full || m.view !== "tasks" || !list) return;
  m.reveal = null;
  const row = list.ok ? [...box.querySelectorAll("tr[data-task]")].find((tr) => tr.dataset.task === full) : null;
  if (!row) { if (list.ok) announce(`${full} isn't in the tasks list any more. This is the current list.`); return; }
  row.classList.add("picked");
  row.setAttribute("tabindex", "-1");
  row.scrollIntoView({ block: "nearest" });
  row.focus();
}

// The latest finished run per task (or refresh per table), and the next scheduled one.
function sfLatest(runs) {
  const last = {}, next = {};
  for (const r of runs?.runs || []) {
    const key = sfFull(r);
    if (r.state === "scheduled") { if (!next[key] || r.scheduled < next[key].scheduled) next[key] = r; } else if (!last[key]) last[key] = r;
  }
  return { last, next };
}

function sfTasksBody(list, runs) {
  const m = sfState.monitor;
  if (!list.items.length) return sfStatus("neu", "None visible", `${sfRole()[0].toUpperCase()}${sfRole().slice(1)} can't see any task.`);
  const { last, next } = sfLatest(runs);
  const rows = list.items.map((t) => {
    const key = sfFull(t), run = last[key], nx = next[key];
    const lastCell = !runs ? h("span", { class: "muted-text" }, "Not read")
      : !run ? h("span", { class: "muted-text" }, "No run in that time")
        : h("button", { class: "tool link sf-run", "aria-label": `${t.name}: ${SF_RUN_STATE[run.state]?.[1] || run.state} ${sfAt(run.scheduled)}, details`,
          onclick: () => { m.run = { task: t, run }; sfMonDraw(); sfMonBox()?.querySelector(".sf-run-detail h3")?.focus(); } },
        sfRunPill(run.state), " ", sfAt(run.completed || run.scheduled));
    const nextCell = t.state === "suspended" ? "—" : nx ? sfAt(nx.scheduled) : !t.schedule && t.after.length ? sfSchedule(t) : runs ? "—" : h("span", { class: "muted-text" }, "Not read");
    return h("tr", { class: run && run.state.startsWith("failed") ? "flag" : null, "data-task": key },
      h("td", { class: "mono" }, key), h("td", {}, sfSchedule(t)), h("td", {}, sfSchedPill(t.state)),
      h("td", { class: t.warehouse ? "mono" : null }, t.warehouse || "Serverless"), h("td", {}, lastCell), h("td", {}, nextCell));
  });
  return [h("div", { class: "table-wrap" }, h("table", { class: "list sf-tasks" },
    h("thead", {}, h("tr", {}, ["Task", "Schedule", "State", "Runs on", "Last run", "Next run"].map((c) => h("th", { scope: "col" }, c)))),
    h("tbody", {}, rows))),
  list.more ? h("p", { class: "muted-text small" }, "Only the first 1,000 tasks are listed.") : null,
  m.run ? sfRunDetail(m.run) : null];
}

function sfRunDetail({ task, run }) {
  const secs = run.started && run.completed ? Math.round((new Date(run.completed) - new Date(run.started)) / 1000) : null;
  const how = `${SF_RUN_STATE[run.state]?.[1] || run.state}${secs !== null ? ` after ${secs < 60 ? `${secs} s` : `${Math.round(secs / 60)} min`}` : ""}${run.error_code ? ` · error ${run.error_code}` : ""}`;
  return h("section", { class: "sf-run-detail", "aria-label": `${task.name}, run at ${sfAt(run.scheduled)}` },
    h("h3", { tabindex: "-1" }, `${task.name} · run at ${sfAt(run.scheduled)}`),
    h("div", { class: "sf-ev" }, h("p", {}, h("b", {}, how)), run.error ? h("pre", {}, run.error) : null));
}

// How far behind a dynamic table is: now less its data timestamp.
function sfBehind(t) {
  if (!t.data_timestamp || t.scheduling_state === "suspended") return "—";
  const mins = Math.max(0, Math.round((Date.now() - new Date(t.data_timestamp).getTime()) / 60000));
  return mins < 60 ? `${mins} min` : `${Math.floor(mins / 60)} h ${mins % 60} min`;
}

function sfDynamicBody(list, runs) {
  if (!list.items.length) return sfStatus("neu", "None visible", `${sfRole()[0].toUpperCase()}${sfRole().slice(1)} can't see any dynamic table.`);
  const { last } = sfLatest(runs);
  const rows = list.items.map((t) => {
    const run = last[sfFull(t)];
    return h("tr", { class: run && run.state.includes("failed") ? "flag" : null },
      h("td", { class: "mono" }, sfFull(t)), h("td", {}, t.target_lag || "—"), h("td", {}, sfBehind(t)), h("td", {}, t.refresh_mode || "—"),
      h("td", {}, sfSchedPill(t.scheduling_state)),
      h("td", {}, run ? [sfRunPill(run.state), " ", sfAt(run.completed || run.data_timestamp)] : t.data_timestamp ? sfAt(t.data_timestamp) : "—"));
  });
  // A table whose latest refresh failed says so, with Snowflake's own words.
  const failed = list.items.map((t) => [t, last[sfFull(t)]]).filter(([, r]) => r && r.state.includes("failed"));
  return [h("div", { class: "table-wrap" }, h("table", { class: "list sf-dynamic" },
    h("thead", {}, h("tr", {}, ["Dynamic table", "Target lag", "Behind now", "Refresh mode", "Scheduling", "Last refresh"].map((c) => h("th", { scope: "col" }, c)))),
    h("tbody", {}, rows))),
  list.more ? h("p", { class: "muted-text small" }, "Only the first 1,000 dynamic tables are listed.") : null,
  failed.map(([t, r]) => h("div", { class: "callout warn sf-dt-warn", role: "note" },
    h("b", {}, `${t.name} is ${sfBehind(t)} behind.`), " Its last refresh failed",
    r.error ? [": ", h("span", { class: "mono" }, r.error)] : "."))];
}

function sfLoadsPick(readBtn) {
  const m = sfState.monitor;
  return h("div", { class: "row wrap sf-loads-pick" },
    h("label", { class: "sf-inline" }, h("b", {}, "Table"), h("input", { type: "text", class: "mono", value: m.table, placeholder: "DATABASE.SCHEMA.TABLE",
      "aria-describedby": m.errors.loads ? "sf-loads-error sf-loads-hint" : "sf-loads-hint", "aria-invalid": m.errors.loads ? "true" : null,
      spellcheck: "false", oninput: (e) => { m.table = e.target.value; },
      onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); sfMonRead("loads"); } } })),
    h("label", { class: "sf-inline" }, h("b", {}, "Since"), h("select", { "aria-label": "Since", onchange: (e) => { m.hours = Number(e.target.value); } },
      [[24, "Last 24 hours"], [167, "Last 7 days"]].map(([v, t]) => h("option", { value: v, selected: v === m.hours }, t)))),
    h("span", { class: "grow" }), readBtn,
    h("p", { class: "muted-text small", id: "sf-loads-hint" }, "Name the table as DATABASE.SCHEMA.TABLE, as you would in Snowflake."));
}

function sfLoadsBody(runs) {
  if (!runs) return null;
  const files = runs.files || [];
  if (!files.length) return h("p", { class: "muted-text small" }, `No loads into ${runs.table} in that time.`);
  return [h("div", { class: "table-wrap" }, h("table", { class: "list sf-loads" },
    h("thead", {}, h("tr", {}, ["File", "Loaded", "Rows", "Errors", "Status", "First error"].map((c) => h("th", { scope: "col" }, c)))),
    h("tbody", {}, files.map((f) => h("tr", { class: f.errors ? "flag" : null },
      h("td", { class: "mono" }, f.file.split("/").pop() || f.file), h("td", {}, sfAt(f.loaded)),
      h("td", {}, f.rows === null ? "—" : f.parsed !== null && f.parsed !== f.rows ? `${f.rows.toLocaleString()} of ${f.parsed.toLocaleString()}` : f.rows.toLocaleString()),
      h("td", {}, f.errors === null ? "—" : f.errors.toLocaleString()), h("td", {}, sfRunPill(f.status)),
      h("td", {}, f.error ? `${f.error}${f.error_line ? ` (line ${f.error_line})` : ""}` : "")))))),
  h("p", { class: "muted-text small sf-read-note" }, `${files.length.toLocaleString()} file${files.length === 1 ? "" : "s"} · read on ${runs.warehouse} ${sfReadAt(runs.read_at)}`)];
}

// One history read: asks first (as query history does) unless the profile's policy allows it or "Don't
// ask again" was ticked for a running warehouse.
async function sfMonRead(view) {
  const m = sfState.monitor;
  const read = SF_MON_READ[view];
  if (m.reading) return;
  const params = { connection: sfState.connection, hours: m.hours };
  if (view === "loads") {
    params.table = m.table.trim();
    if (!params.table) {
      m.errors.loads = "Name the table to read its loads, as DATABASE.SCHEMA.TABLE.";
      sfMonDraw();
      sfMonBox()?.querySelector(".sf-loads-pick input")?.focus();
      return;
    }
  }
  const who = sfState.who;
  const done = (out) => {
    if (who !== sfState.who || !out) return;
    if (out.ok) { m.runs[view] = out; m.errors[view] = ""; m.run = null; announce(`${read.what[0].toUpperCase()}${read.what.slice(1)} read.`); }
    else m.errors[view] = out.error || `The ${read.what} wasn't read.`;
  };
  const ask = await attempt(() => rpc(read.rpc, params), `Couldn't read the ${read.what}`);
  if (!ask) return;
  if (!ask.needs_confirm) { done(ask); sfMonDraw(); return; }
  const id = `${ask.account}/${ask.warehouse?.name}`;
  const remembered = sfNoAskHas(id) && SF_RUNNING.includes(ask.warehouse?.state);
  if (!remembered) {
    const answer = await sfConfirm(`Read ${read.what} on ${ask.warehouse?.name || "the warehouse"}?`, sfRunsOn(ask),
      [`Sends one SELECT on ${read.fn} in ${ask.database || "the connection's database"}${view === "loads" ? ` for ${params.table}` : ""}, for the last ${m.hours === 24 ? "24 hours" : "7 days"}.`,
        "KratosForge sends only queries that read."], "Read history", true);
    if (!answer.ok) return;
    if (answer.remember && !sfNoAskHas(id)) { try { localStorage.setItem(SF_NO_ASK, JSON.stringify([...sfNoAsk(), id])); } catch { /* asks again next time */ } }
  }
  m.reading = view;
  sfMonDraw();
  const out = await attempt(() => rpc(read.rpc, { ...params, confirmed: true, remembered }), `Couldn't read the ${read.what}`);
  m.reading = "";
  done(out);
  sfMonDraw();
}

// ---------- Optimize > Cost and savings > Snowflake credits (SF-006) ----------

function snowflakeCreditsSection() {
  const box = h("section", { class: "card pad sf-credits", "aria-label": "Snowflake credits" },
    h("h2", {}, "Snowflake credits ", previewTag()), loading("Reading Snowflake connections…"));
  sfCreditsLoad(box);
  return box;
}

async function sfCreditsLoad(box) {
  const conns = await sfConnections(true);
  if (!box.isConnected) return;
  sfCreditsDraw(box, conns);
}

function sfCreditsDraw(box, conns = sfState.conns || []) {
  const live = box.isConnected ? box : document.querySelector(".sf-credits");
  if (!live) return;
  const cs = sfState.credits;
  if (!conns.length) {
    live.replaceChildren(h("h2", {}, "Snowflake credits ", previewTag()),
      h("p", { class: "muted-text small" }, "There's no Snowflake connection on this PC yet. Add one in Settings > Connections."));
    return;
  }
  const read = cs.read;
  live.replaceChildren(
    h("div", { class: "row wrap" }, h("h2", { class: "grow" }, "Snowflake credits"), previewTag(),
      h("label", { class: "sf-inline" }, h("b", {}, "Connection"), h("select", { "aria-label": "Connection",
        onchange: (e) => { sfUse(e.target.value); sfCreditsDraw(live); } },
      conns.map((c) => h("option", { value: c.key, selected: c.key === sfState.connection }, c.name)))),
      btn(cs.reading ? "Reading…" : read ? "Read again..." : "Read credits...", null, () => sfCreditsRead(live), read ? "tool outline" : "tool primary",
        { disabled: cs.reading || null })),
    h("p", { class: "muted-text small sf-read-note" }, "Credits each warehouse used per day, from Snowflake's own metering. Reading them is a query, so it runs on a warehouse and uses credits itself."),
    cs.error ? sfStatus("wrn", "Not read", cs.error)
      : !read ? sfStatus("neu", "Not read", "Read the last 30 days to see credits per warehouse per day. This needs a role that can read SNOWFLAKE.ACCOUNT_USAGE.")
        : h("div", { class: "sf-credit-read" }, sfCreditsTable(read)));
}

const sfCredit = (n) => Number(n || 0).toFixed(2);
function sfCreditsTable(read) {
  const extra = [read.more ? `Only the newest ${read.rows.length.toLocaleString()} rows are shown.` : "",
    read.dropped ? `${read.dropped.toLocaleString()} rows had a figure that isn't a credit amount and were left out.` : ""].filter(Boolean).join(" ");
  return [read.rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "list sf-credit-rows" },
    h("thead", {}, h("tr", {}, ["Day", "Warehouse", "Compute", "Cloud services", "Credits used"].map((t) => h("th", {}, t)))),
    h("tbody", {}, read.rows.map((r) => h("tr", {}, h("td", {}, dateText(`${r.date}T00:00:00Z`, { utc: true, empty: r.date })), h("td", {}, r.warehouse),
      h("td", {}, sfCredit(r.credits_compute)), h("td", {}, sfCredit(r.credits_cloud_services)), h("td", {}, h("b", {}, sfCredit(r.credits))))))))
    : h("p", { class: "muted-text small" }, "No warehouse used credits in that time."),
  h("div", { class: "row small sf-measured" }, h("span", { class: "pill-s pass" }, "Measured"),
    h("span", { class: "muted-text" }, `From ${read.source}, read ${sfWhen(read.read_at)} on ${read.warehouse}. Days are UTC. `
      + `Snowflake's figures can lag by up to ${read.latency_hours} hours, or ${read.cloud_services_latency_hours} for cloud services. `
      + "Credits used are before Snowflake's daily cloud services adjustment, so they can be more than the credits billed. "
      + `No price is applied, so credits stay credits.${extra ? ` ${extra}` : ""}`))];
}

async function sfCreditsRead(box) {
  const cs = sfState.credits;
  const params = { connection: sfState.connection, days: 30 };
  const who = sfState.who;
  const ask = await attempt(() => rpc("snowflake_credits", params), "Couldn't read Snowflake credits");
  if (!ask) return;
  if (ask.needs_confirm) {
    const answer = await sfConfirm("Read 30 days of credits from Snowflake?", sfRunsOn(ask),
      ["Reads SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY.", "Changes nothing in Snowflake."], "Read credits");
    if (!answer.ok) return;
    cs.reading = true;
    sfCreditsDraw(box);
    const out = await attempt(() => rpc("snowflake_credits", { ...params, confirmed: true }), "Couldn't read Snowflake credits");
    cs.reading = false;
    if (out && who === sfState.who) Object.assign(cs, out.ok ? { read: out, error: "" } : { error: out.error || "Credits weren't read." });
  } else if (who === sfState.who) Object.assign(cs, ask.ok ? { read: ask, error: "" } : { error: ask.error || "Credits weren't read." });
  sfCreditsDraw(box);
}
