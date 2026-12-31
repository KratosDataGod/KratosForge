// Workspaces > Databricks > Catalog (Preview, DBX-002), from approved mockup ux/platform-parity/mockup.html,
// screens 6a to 6c: the Unity Catalog of a Databricks workspace (catalogs, schemas, tables, views and
// volumes, a table's columns, a volume's top-level files), read with your sign-in through
// databricks_catalog and databricks_catalog_item. Every request is a GET, so nothing starts and no DBUs
// are billed. It's the workspace's catalog, never this PC's: a banner says so, and nothing here is cached
// or merged with a local table. Catalog, Synced folders (dbx-sync.js) and Volumes on this PC (dbx-volumes.js) share the Databricks tab.

const ucState = { conns: null, connection: "", who: "", open: {}, lists: {}, pick: null, detail: null, notice: null, reveal: null };

const ucHostShort = (host) => String(host || "").replace(/^https?:\/\//, "").replace(/\.azuredatabricks\.net\/?$/, "").replace(/\/$/, "");
const ucConnName = (c) => String(c.key || "").split(":").pop() || c.label || c.key;

async function renderDatabricksCatalog() {
  const body = h("div", { class: "uc-catalog" }, loading("Reading Databricks connections…"));
  setView(h("div", { class: "page" }, h("h1", {}, "Workspaces"), workspacesTabs("databricks_sync"), body));
  // Read on each visit, so a connection Settings pointed at another workspace is seen.
  const data = await rpc("engine_connections").catch(() => ({ connections: [] }));
  ucState.conns = (data.connections || []).filter((c) => c.host);
  if (state.view !== "databricks_catalog") return;
  ucUse(ucState.conns.some((c) => c.key === ucState.connection) ? ucState.connection : ucState.conns[0]?.key || "");
  ucDraw(body);
  if (ucState.connection && !ucState.lists[""]) ucLoad(body, "", { kind: "catalogs" });
  ucRevealPick(body);
}

// A table, view or volume Find (Ctrl+K) opened (find-lists.js): its catalog and schema are open, their lists
// are read if they aren't yet, and it's picked, as a click on it in the tree would.
function ucRevealPick(body) {
  const r = ucState.reveal;
  ucState.reveal = null;
  if (!r || !ucState.connection) return;
  const key = `${r.catalog}/${r.schema}`;
  Object.assign(ucState.open, { [r.catalog]: true, [key]: true });
  if (!ucState.lists[r.catalog]) ucLoad(body, r.catalog, { kind: "schemas", catalog: r.catalog });
  if (!ucState.lists[`${key}/tables`]) ucLoad(body, `${key}/tables`, { kind: "tables", catalog: r.catalog, schema: r.schema });
  if (!ucState.lists[`${key}/volumes`]) ucLoad(body, `${key}/volumes`, { kind: "volumes", catalog: r.catalog, schema: r.schema });
  ucOpen(body, { catalog: r.catalog, schema: r.schema, name: r.name, volume: !!r.volume, kind: r.kind });
}

// The tree belongs to the workspace and sign-in it was read with. Settings can point a connection at
// another workspace under the same key, so a change of either drops it, and a late answer for the last
// one isn't kept.
const ucWho = (key) => {
  const c = (ucState.conns || []).find((x) => x.key === key);
  return JSON.stringify([key, c?.host || "", c?.method || "", c?.cli || ""]);
};
function ucUse(key) {
  const who = ucWho(key);
  if (who === ucState.who) return;
  Object.assign(ucState, { connection: key, who, open: {}, lists: {}, pick: null, detail: null, notice: null });
}

function ucDraw(body) {
  if (body.isConnected) keepFocus(body, () => ucDrawNow(body));
}

function ucDrawNow(body) {
  const conns = ucState.conns || [];
  const head = h("div", { class: "row wrap uc-head" }, dbxViews("databricks_catalog"),
    conns.length ? h("label", { class: "uc-inline" }, h("b", {}, "Workspace"), h("select", { "aria-label": "Workspace",
      onchange: (e) => { ucUse(e.target.value); ucReload(body); } },
    conns.map((c) => h("option", { value: c.key, selected: c.key === ucState.connection }, `${ucConnName(c)} (${ucHostShort(c.host)})`)))) : null,
    conns.length ? btn("Refresh", null, () => ucReload(body), "tool outline small") : null);
  if (!conns.length) {
    body.replaceChildren(head, h("section", { class: "card pad uc-detail" },
      ucStatus("neu", "Not set up", "There's no Databricks workspace connection on this PC yet. Add one in Settings > Connections."),
      h("div", { class: "uc-btns" }, btn("Open Connections", null, () => { state.settingsTab = "connections"; go("settings"); }, "tool primary"))));
    return;
  }
  body.replaceChildren(head,
    h("div", { class: "uc-banner", role: "note" }, h("span", { class: "pill-s info" }, "Workspace"),
      h("span", {}, "The catalog of the Databricks workspace, read with your sign-in. It isn't this PC. A notebook here reads the attached lakehouse, never these tables.")),
    h("div", { class: "uc-split" }, h("section", { class: "card uc-tree-card", "aria-label": "Unity Catalog" }, ucTree(body)), ucDetail(body)));
}

function ucStatus(tone, pill, text) {
  return h("div", { class: `uc-status ${tone}`, role: "status" }, h("span", { class: `pill-s ${tone}` }, pill), h("span", {}, text));
}

function ucReload(body) {
  Object.assign(ucState, { open: {}, lists: {}, pick: null, detail: null, notice: null });
  ucDraw(body);
  ucLoad(body, "", { kind: "catalogs" });
}

// A refused catalog says what to ask for, in Databricks' own words (USE CATALOG).
function ucRefusal(out, params) {
  if (params.kind === "schemas" && out.status === 403) {
    return `You can see catalog ${params.catalog}, but you can't read it. Ask the catalog's owner for USE CATALOG on ${params.catalog}.`;
  }
  if (params.kind !== "catalogs" && out.status === 403) {
    return `You can't read schema ${params.catalog}.${params.schema}. Ask its owner for USE SCHEMA on it, and USE CATALOG on ${params.catalog}.`;
  }
  return out.error || "It couldn't be read. Select Refresh, or check your access in Databricks.";
}

async function ucLoad(body, key, params) {
  ucState.lists[key] = { loading: true, items: [] };
  ucDraw(body);
  const conn = ucState.connection, who = ucState.who;
  const out = await rpc("databricks_catalog", { connection: conn, ...params })
    .catch((err) => ({ ok: false, error: friendlyError(err).text }));
  if (who !== ucState.who) return;
  ucState.lists[key] = out.ok ? { items: out.value || [], note: out.note || "" } : { items: [], error: ucRefusal(out, params), status: out.status };
  // Find (Ctrl+K) finds the tables, views and volumes read here (find-lists.js, PB-149).
  if (out.ok && (params.kind === "tables" || params.kind === "volumes")) {
    const c = (ucState.conns || []).find((x) => x.key === conn);
    findRecord("databricks", { key: conn, name: c ? ucConnName(c) : conn }, who, params, out.value || []);
  }
  if (!out.ok && params.kind === "schemas") Object.assign(ucState, { notice: { key, tone: "wrn", pill: out.status === 403 ? "No access" : "Not read", text: ucRefusal(out, params) }, pick: null, detail: null });
  ucDraw(body);
}

// A tree row's open or shut mark. It's drawn, not read: the button's aria-expanded says the same, so a screen
// reader hears "main, button, expanded", not a triangle's name first (EA-030, Narrator checklist 2.3.5). The
// Snowflake tree (snowflake.js) uses it too.
function ucArrow(open) {
  return h("span", { "aria-hidden": "true" }, open ? "▾ " : "▸ ");
}

function ucTree(body) {
  const cats = ucState.lists[""];
  if (!cats || cats.loading) return loading("Reading catalogs…");
  if (cats.error) return h("p", { class: "small uc-error" }, cats.error);
  if (!cats.items.length) return h("p", { class: "muted-text small" }, "You can't see any catalog in this workspace. Ask a workspace admin for USE CATALOG on one.");
  const row = (depth, label, attrs = {}, count = null) => h("li", { class: `uc-node i${depth}${attrs.on ? " on" : ""}` },
    attrs.onclick ? h("button", { type: "button", class: "uc-node-btn", onclick: attrs.onclick, "aria-expanded": attrs.expanded ?? null, "data-fkey": attrs.fkey ?? null,
      "aria-current": attrs.on ? "true" : null }, label) : h("span", { class: "muted-text" }, label),
    count !== null ? h("span", { class: "uc-count" }, count) : null);
  const note = (depth, list) => (list?.note ? h("li", { class: `uc-node i${depth} small muted-text` }, list.note) : null);
  const items = [];
  for (const cat of cats.items) {
    const open = !!ucState.open[cat.name];
    // A catalog that couldn't be read has nothing under it, so it shows shut even while picked.
    const shown = open && !ucState.lists[cat.name]?.error;
    items.push(row(0, [ucArrow(shown), cat.name], { expanded: String(shown), fkey: `c:${cat.name}`, on: ucState.notice?.key === cat.name,
      onclick: () => {
        ucState.open[cat.name] = !open;
        if (ucState.notice?.key === cat.name) ucState.notice = null;
        if (!open && !ucState.lists[cat.name]) ucLoad(body, cat.name, { kind: "schemas", catalog: cat.name });
        else if (!open && ucState.lists[cat.name].error) {
          ucState.notice = { key: cat.name, tone: "wrn", pill: ucState.lists[cat.name].status === 403 ? "No access" : "Not read", text: ucState.lists[cat.name].error };
          ucDraw(body);
        } else ucDraw(body);
      } }));
    if (!open) continue;
    const schemas = ucState.lists[cat.name];
    if (!schemas || schemas.loading) { items.push(row(1, "Reading…")); continue; }
    if (schemas.error) continue;
    for (const sc of schemas.items) {
      const key = `${cat.name}/${sc.name}`;
      const scOpen = !!ucState.open[key];
      items.push(row(1, [ucArrow(scOpen), sc.name], { expanded: String(scOpen), fkey: `s:${key}`, onclick: () => {
        ucState.open[key] = !scOpen;
        if (!scOpen && !ucState.lists[`${key}/tables`]) {
          ucLoad(body, `${key}/tables`, { kind: "tables", catalog: cat.name, schema: sc.name });
          ucLoad(body, `${key}/volumes`, { kind: "volumes", catalog: cat.name, schema: sc.name });
        } else ucDraw(body);
      } }));
      if (!scOpen) continue;
      const tables = ucState.lists[`${key}/tables`];
      const volumes = ucState.lists[`${key}/volumes`];
      const groups = [
        ["tables", "Tables", tables, (t) => t.kind !== "view"],
        ["views", "Views", tables, (t) => t.kind === "view"],
        ["volumes", "Volumes", volumes, () => true]];
      for (const [group, label, list, keep] of groups) {
        const groupKey = `${key}/${group}`;
        const shut = ucState.open[groupKey] === false;
        const found = list && !list.loading && !list.error ? list.items.filter(keep) : null;
        items.push(row(2, [ucArrow(!shut), label], { expanded: String(!shut), fkey: `g:${groupKey}`, onclick: () => { ucState.open[groupKey] = shut; ucDraw(body); } },
          found ? String(found.length) + (list.note ? "+" : "") : null));
        if (shut) continue;
        if (!list || list.loading) { items.push(row(3, "Reading…")); continue; }
        if (list.error) { items.push(h("li", { class: "uc-node i3 small uc-error" }, list.error)); continue; }
        for (const t of found) {
          const pick = { catalog: cat.name, schema: sc.name, name: t.name, volume: group === "volumes", kind: t.kind, row: t };
          const on = ucState.pick?.catalog === cat.name && ucState.pick?.schema === sc.name && ucState.pick?.name === t.name && ucState.pick?.volume === pick.volume;
          items.push(row(3, t.name, { on, fkey: `t:${groupKey}/${t.name}`, onclick: () => ucOpen(body, pick) }));
        }
        items.push(note(3, group === "views" ? null : list));
      }
    }
    items.push(note(1, schemas));
  }
  items.push(note(0, cats));
  return h("ul", { class: "uc-tree", "aria-label": "Unity Catalog" }, items.filter(Boolean));
}

async function ucOpen(body, pick) {
  Object.assign(ucState, { pick, detail: null, notice: null });
  ucDraw(body);
  const conn = ucState.connection, who = ucState.who;
  const out = await rpc("databricks_catalog_item", { connection: conn, catalog: pick.catalog, schema: pick.schema, name: pick.name, volume: pick.volume })
    .catch((err) => ({ ok: false, error: friendlyError(err).text }));
  if (who !== ucState.who || ucState.pick !== pick) return;
  ucState.detail = out;
  ucDraw(body);
}

const UC_TABLE_TYPE = { MANAGED: "Managed table", EXTERNAL: "External table", STREAMING_TABLE: "Streaming table", MANAGED_SHALLOW_CLONE: "Shallow clone",
  EXTERNAL_SHALLOW_CLONE: "Shallow clone", FOREIGN: "Foreign table", VIEW: "View", MATERIALIZED_VIEW: "Materialized view", METRIC_VIEW: "Metric view" };
const UC_FORMAT = { DELTA: "Delta", PARQUET: "Parquet", CSV: "CSV", JSON: "JSON", AVRO: "Avro", ORC: "ORC", TEXT: "Text", ICEBERG: "Iceberg", DELTASHARING: "Delta Sharing" };
const UC_VOLUME_TYPE = { MANAGED: "Managed volume", EXTERNAL: "External volume" };

function ucWhen(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
  return days === 0 ? `Today ${timeText(d)}` : days === 1 ? `Yesterday ${timeText(d)}` : dateTimeText(d);
}

// The SQL page's ref for the connection on screen (sqlplatform.js, WR-1091): its SQL warehouse, if it names one.
function ucSqlRef() {
  const c = (ucState.conns || []).find((x) => x.key === ucState.connection);
  if (!c?.warehouse_id) return null;
  return { kind: "databricks", connection: c.key, name: ucConnName(c), conn_name: String(c.label || c.key), where: ucHostShort(c.host),
    role: "", warehouse: String(c.warehouse_id) };
}

function ucDetail(body) {
  const notice = ucState.notice;
  if (notice) return h("section", { class: "card pad uc-detail" }, ucStatus(notice.tone, notice.pill, notice.text));
  const pick = ucState.pick;
  if (!pick) return null;
  const d = ucState.detail;
  const full = `${pick.catalog}.${pick.schema}.${pick.name}`;
  if (!d) return h("section", { class: "card pad uc-detail" }, h("h2", { class: "mono" }, full), loading(pick.volume ? "Reading the volume…" : "Reading columns…"));
  if (!d.ok) return h("section", { class: "card pad uc-detail" }, h("h2", { class: "mono" }, full), ucStatus("wrn", d.status === 403 ? "No access" : "Not read", d.error));
  const v = d.value || {};
  const kv = (pairs) => h("dl", { class: "uc-kv" }, pairs.filter(([, val]) => val).map(([k, val, cls]) => [h("dt", {}, k), h("dd", { class: cls || null }, val)]));
  const sql = v.sql || full;
  if (pick.volume) {
    const files = v.files || [];
    return h("section", { class: "card pad uc-detail" },
      h("div", { class: "row" }, h("h2", { class: "grow mono" }, full), h("span", { class: "pill-s neu" }, UC_VOLUME_TYPE[v.volume_type] || "Volume")),
      kv([["Path", v.path ? [h("span", { class: "mono" }, v.path), " ",
        btn("Copy path", null, () => copyText(v.path, "Path"), "tool outline")] : null], ["Owner", v.owner]]),
      h("h3", {}, "Files"),
      files.length ? h("div", { class: "table-wrap" }, h("table", { class: "list uc-files" },
        h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Size"), h("th", {}, "Modified"))),
        h("tbody", {}, files.map((f) => h("tr", {}, h("td", { class: "mono" }, f.folder ? `${f.name}/` : f.name),
          h("td", {}, f.folder || f.size === null ? "·" : sizeText(f.size)), h("td", {}, ucWhen(f.modified) || "·"))),
        d.truncated ? h("tr", {}, h("td", { colspan: 3, class: "muted-text small" }, d.note)) : null)))
        : h("p", { class: "muted-text small" }, "The volume is empty."));
  }
  const cols = v.columns || [];
  const shown = cols.slice(0, 100);
  const pills = [UC_TABLE_TYPE[v.table_type] || (v.kind === "view" ? "View" : "Table"), UC_FORMAT[v.format] || v.format].filter(Boolean);
  return h("section", { class: "card pad uc-detail" },
    h("div", { class: "row" }, h("h2", { class: "grow mono" }, full), pills.map((p) => h("span", { class: "pill-s neu" }, p))),
    kv([["Owner", v.owner], ["Location", v.location, "mono"], ["Updated", ucWhen(v.updated_at)]]),
    h("h3", {}, `Columns (${cols.length.toLocaleString()})`),
    h("div", { class: "table-wrap" }, h("table", { class: "list uc-cols" },
      h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "Type"), h("th", {}, "Comment"))),
      h("tbody", {}, shown.map((c) => h("tr", {}, h("td", { class: "mono" }, c.name), h("td", { class: "mono" }, c.type), h("td", {}, c.comment))),
        cols.length > shown.length ? h("tr", {}, h("td", { colspan: 3, class: "muted-text small" }, `… ${(cols.length - shown.length).toLocaleString()} more`)) : null))),
    sqlPlatformTablePreview(ucState, ucSqlRef(), [pick.catalog, pick.schema, pick.name]),
    h("div", { class: "uc-btns" },
      sqlPlatformOpenButton(ucSqlRef(), [pick.catalog, pick.schema, pick.name]),
      btn("Copy name", null, () => copyText(sql, "Name"), "tool outline"),
      btn("Copy a SELECT", null, () => copySelect(`SELECT * FROM ${sql} LIMIT 100;`, "a Databricks SQL editor"), "tool outline")));
}
