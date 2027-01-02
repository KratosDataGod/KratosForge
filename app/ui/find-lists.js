// Find (Ctrl+K) on every platform (Preview, PB-149, from approved mockup board 6 of "Databricks and Snowflake
// screens"): the command bar also finds tables and items in the lists this PC has already read, labelled by
// platform. The lists are the ones the browsers read: the OneLake catalog (Workspaces > OneLake), Unity Catalog
// (Workspaces > Databricks > Catalog, and the jobs and Lakeflow pipelines in Monitor > Databricks, from the
// runs it lists) and Snowflake (Workspaces > Snowflake, and the tasks in Monitor > Snowflake > Tasks, from
// SHOW TASKS). Typing sends nothing: the bar
// searches what is already here. The lists are kept for this session only, in memory, never written to disk.
// "Read lists again" sends the same reads the browsers sent (GETs on Databricks, SHOW in Snowflake), so
// no cluster or warehouse starts. A list belongs to the connection, and to who that
// connection signs in as: Settings pointing a connection at another workspace, account or role drops what it
// read, as the browsers do (ucWho, sfWho). The OneLake catalog's lists go with the Fabric account
// (workspacesForAccount resets catalogPage).

const findLists = { lists: new Map(), reading: false };
const FIND_PER_GROUP = 6;      // hits per platform when every platform is shown
const FIND_ONE_PLATFORM = 50;  // hits when one platform is picked
const FIND_LISTS_KEPT = 300;   // lists kept; the oldest read goes first
const FIND_REREAD = 40;        // lists "Read lists again" reads, the most recent first
const FIND_DBX_RUNS_GROUP = "Databricks: Jobs and pipelines";  // below Unity Catalog's hits

const FIND_PLATFORMS = {
  fabric: { label: "Fabric", group: "Fabric: OneLake catalog", place: "OneLake" },
  databricks: { label: "Databricks", group: "Databricks: Unity Catalog", place: "Databricks" },
  snowflake: { label: "Snowflake", group: "Snowflake", place: "Snowflake" },
};

// The bar's scopes, in the order of its chips.
const FIND_SCOPES = [["all", "All"], ["pc", "This PC"], ["fabric", "Fabric"], ["databricks", "Databricks"],
  ["snowflake", "Snowflake"], ["pages", "Pages and commands"]];

// A browser read a list: keep its names. `conn` is { key, name, ... } as the browser shows it; `params` are the
// read's own parameters, so Read lists again can send the same read.
function findRecord(platform, conn, who, params, items) {
  if (!conn?.key || !FIND_PLATFORMS[platform] || platform === "fabric") return;
  for (const [k, l] of findLists.lists) {
    if (l.platform === platform && l.conn.key === conn.key && l.who !== who) findLists.lists.delete(k);
  }
  const key = JSON.stringify([platform, conn.key, params]);
  findLists.lists.delete(key);  // re-added last: the map's order is the order the lists were read
  findLists.lists.set(key, { platform, conn: { ...conn }, who, params: { ...params },
    items: (items || []).filter((t) => t?.name).map((t) => ({ name: String(t.name), kind: String(t.kind || ""),
      type: String(t.table_type || t.volume_type || t.type || ""),
      // A list across databases (Snowflake's tasks) names each item's own database and schema.
      ...(t.database ? { database: String(t.database), schema: String(t.schema || "") } : {}) })),
    at: Date.now() });
  while (findLists.lists.size > FIND_LISTS_KEPT) findLists.lists.delete(findLists.lists.keys().next().value);
}

// Lists read by who a connection signs in as now. A connection Settings has since pointed elsewhere keeps no
// list here, even before its browser is opened again.
function findCurrentLists(platform) {
  const conns = platform === "databricks" ? ucState.conns : sfState.conns;
  const whoNow = platform === "databricks" ? ucWho : sfWho;
  return [...findLists.lists.values()].filter((l) => l.platform === platform
    && (!conns || (conns.some((c) => c.key === l.conn.key) && whoNow(l.conn.key) === l.who)));
}

// How well a name matches the typed text: 0 is no match. The name itself beats its catalog and schema.
function findScore(q, name, full) {
  const n = name.toLowerCase();
  if (n === q) return 4;
  if (n.startsWith(q)) return 3;
  if (n.includes(q)) return 2;
  return full.toLowerCase().includes(q) ? 1 : 0;
}

const FIND_SF_KIND = { TABLE: "Table", TRANSIENT: "Transient table", TEMPORARY: "Temporary table", EXTERNAL: "External table",
  DYNAMIC: "Dynamic table", HYBRID: "Hybrid table", ICEBERG: "Iceberg table", VIEW: "View", MATERIALIZED_VIEW: "Materialized view" };

// The hits for typed text on one platform, best first, as command bar rows.
function findHits(platform, text, max) {
  const q = text.trim().toLowerCase();
  if (!q) return [];
  const hits = [];
  const add = (score, row) => { if (score) hits.push({ score, row }); };
  if (platform === "fabric") {
    const items = catalogPage.data?.items || [];
    for (const r of items) {
      add(findScore(q, r.name, `${r.workspace_name}/${r.name}`), {
        label: r.name, detail: `${typeLabel(r.type)} · ${r.workspace_name}`, icon: r.type === "Lakehouse" ? "lakehouse" : "table",
        run: () => findRevealOneLake(r.name, null) });
    }
    for (const r of items.filter((x) => x.type === "Lakehouse")) {
      for (const full of catalogPage.tables?.[r.item_id] || []) {
        const at = full.indexOf(".");
        const schema = at > 0 ? full.slice(0, at) : "";
        const name = at > 0 ? full.slice(at + 1) : full;
        add(findScore(q, name, `${r.workspace_name}/${r.name}/${full}`), {
          label: name, detail: `Table · ${r.workspace_name} / ${r.name}${schema ? ` / ${schema}` : ""}`, icon: "table",
          run: () => findRevealOneLake(name, r.item_id) });
      }
    }
  } else {
    for (const l of findCurrentLists(platform)) {
      for (const t of l.items) {
        const runs = platform === "databricks" && l.params.kind === "runs";
        const parts = runs ? [t.name] : platform === "databricks" ? [l.params.catalog, l.params.schema, t.name]
          : [t.database || l.params.database, t.schema || l.params.schema, t.name];
        const full = parts.join(".");
        const row = runs ? findDatabricksRunRow(l, t) : platform === "databricks" ? findDatabricksRow(l, t, parts) : findSnowflakeRow(l, t, parts);
        add(findScore(q, t.name, full), { label: full, ...row });
      }
    }
  }
  // Rows with a group of their own (Databricks jobs and pipelines) come after the platform's tables. The sort is
  // stable, so a job's runs stay newest first and Enter opens the newest.
  hits.sort((a, b) => !!a.row.group - !!b.row.group || b.score - a.score || a.row.label.localeCompare(b.row.label));
  // A name read twice (two pages of one list, a view listed with the tables, or a job's many runs) shows once.
  const seen = new Set();
  const per = {};
  return hits.map((x) => x.row).filter((r) => {
    const k = `${r.label}\u0000${r.detail}`;
    if (seen.has(k)) return false;
    seen.add(k);
    const g = r.group || "";
    per[g] = (per[g] || 0) + 1;
    return per[g] <= max;
  }).map((r) => ({ ...r, group: r.group || FIND_PLATFORMS[platform].group, scope: platform, platform }));
}

function findDatabricksRow(l, t, parts) {
  const volume = t.kind === "volume";
  const type = volume ? (UC_VOLUME_TYPE[t.type] || "Volume") : (UC_TABLE_TYPE[t.type] || (t.kind === "view" ? "View" : "Table"));
  const conn = (ucState.conns || []).find((c) => c.key === l.conn.key);
  const ref = !volume && conn?.warehouse_id ? { kind: "databricks", connection: conn.key, name: ucConnName(conn), conn_name: String(conn.label || conn.key),
    where: ucHostShort(conn.host), role: "", warehouse: String(conn.warehouse_id) } : null;
  return { detail: `${type} · ${l.conn.name}`, icon: volume ? "folder" : "table",
    run: () => findRevealDatabricks(l.conn.key, { catalog: parts[0], schema: parts[1], name: t.name, volume, kind: t.kind }),
    alt: ref && sqlPlatformsOn() ? { label: "Open in SQL editor", run: () => sqlPlatformOpenTable(ref, parts) } : null };
}

// A job or Lakeflow pipeline from the runs Monitor > Databricks listed: one row per name, opening its newest run.
function findDatabricksRunRow(l, t) {
  const pipeline = t.kind === "pipeline";
  return { detail: `${pipeline ? "Lakeflow pipeline" : "Job"} · ${l.conn.name}`, icon: "flow", group: FIND_DBX_RUNS_GROUP,
    run: () => findRevealDatabricksRun(l.conn.key, { name: t.name, kind: pipeline ? "pipeline" : "job" }, l.params) };
}

function findSnowflakeRow(l, t, parts) {
  const who = l.conn.role ? `${l.conn.role} role` : l.conn.name;
  if (l.params.kind === "tasks") {
    return { detail: `Task · ${who}`, icon: "flow", run: () => findRevealSnowflakeTask(l.conn.key, parts.join(".")) };
  }
  const view = l.params.kind === "views";
  const conn = (sfState.conns || []).find((c) => c.key === l.conn.key);
  const ref = conn?.warehouse ? { kind: "snowflake", connection: conn.key, name: conn.warehouse, conn_name: conn.name, where: conn.account,
    role: conn.role, warehouse: conn.warehouse } : null;
  const type = FIND_SF_KIND[t.kind] || (view ? "View" : "Table");
  return { detail: `${type} · ${who}`, icon: "table",
    run: () => findRevealSnowflake(l.conn.key, { database: parts[0], schema: parts[1], name: t.name, view }),
    alt: ref && sqlPlatformsOn() ? { label: "Open in SQL editor", run: () => sqlPlatformOpenTable(ref, parts) } : null };
}

// When each platform's lists were last read, for the bar's footer: { fabric: ms, databricks: ms, snowflake: ms }.
function findReadTimes() {
  const out = {};
  if (catalogPage.data && catalogPage.readAt) out.fabric = catalogPage.readAt;
  for (const p of ["databricks", "snowflake"]) {
    const at = Math.max(0, ...findCurrentLists(p).map((l) => l.at));
    if (at) out[p] = at;
  }
  return out;
}

// Read lists again: the same reads the Unity Catalog and Snowflake browsers sent, one at a time, the most
// recent first. A list that can't be read again keeps what was read before. The OneLake catalog reads its own
// lists on its page.
async function findReadAgain(done) {
  if (findLists.reading) return;
  const lists = [...findCurrentLists("databricks"), ...findCurrentLists("snowflake")].sort((a, b) => b.at - a.at).slice(0, FIND_REREAD);
  findLists.reading = true;
  done?.();
  let failed = 0;
  try {
    for (const l of lists) {
      const tasks = l.platform === "snowflake" && l.params.kind === "tasks";
      const runs = l.platform === "databricks" && l.params.kind === "runs";
      const method = runs ? "databricks_runs" : l.platform === "databricks" ? "databricks_catalog" : tasks ? "snowflake_tasks" : "snowflake_objects";
      const params = tasks ? {} : runs ? { days: l.params.days, mine: l.params.mine }
        : { ...l.params, ...(l.platform === "snowflake" ? { after: "" } : {}) };
      const out = await rpc(method, { connection: l.conn.key, ...params }).catch(() => ({ ok: false }));
      // The runs read has no ok: it says it wasn't signed in, or gives an error with no rows.
      const read = runs ? Array.isArray(out?.rows) && out.signed_in !== false && !(out.error && !out.rows.length) : out?.ok;
      if (!read) { failed++; continue; }
      let items = runs ? out.rows : l.platform === "databricks" ? out.value : out.items;
      // A Snowflake list read page by page comes back as its first page: the later pages read before are kept.
      if (l.platform === "snowflake" && out.next) {
        const fresh = new Set((items || []).map((t) => t.name));
        items = [...(items || []), ...l.items.filter((t) => !fresh.has(t.name))];
      }
      findRecord(l.platform, l.conn, l.who, l.params, items);
    }
  } finally {
    findLists.reading = false;
  }
  if (failed) announce(`${failed} of ${lists.length} list${lists.length === 1 ? "" : "s"} couldn't be read again. They keep what was read before.`);
  else announce(`Read ${lists.length} list${lists.length === 1 ? "" : "s"} again.`);
  done?.();
}

// Open a hit where its own browser shows it.

function findRevealOneLake(name, lakehouseId) {
  Object.assign(catalogPage, { query: name, scope: "all", type: "all", env: "all" });
  if (lakehouseId) catalogPage.open.add(lakehouseId);
  go("onelake");
}

function findRevealDatabricks(key, pick) {
  ucUse(key);
  ucState.reveal = pick;
  go("databricks_catalog");
}

// A job or Lakeflow pipeline opens in Monitor > Databricks, with the connection and the Last and Whose choices
// of the list it was found in, its newest run's row marked and focused (dbx-monitor.js dbxMonReveal).
function findRevealDatabricksRun(key, pick, params) {
  Object.assign(dbxMon, { connection: key, days: params.days, mine: params.mine, kind: "all", selected: null, detail: null, reveal: pick });
  monitorPage.panel = "databricks";
  go("monitor");
}

// A task opens in Monitor > Snowflake > Tasks, its row marked and focused (snowflake.js sfMonReveal).
function findRevealSnowflakeTask(key, full) {
  if (sfWho(key) !== sfState.who) { sfUse(key); sfMonForget(); }
  Object.assign(sfState.monitor, { view: "tasks", run: null, reveal: full });
  monitorPage.panel = "snowflake";
  go("monitor");
}

function findRevealSnowflake(key, pick) {
  sfUse(key);
  // A filter the name doesn't start with would hide it: the tree is read again without one.
  if (sfState.filter && !pick.name.startsWith(sfState.filter)) Object.assign(sfState, { filter: "", filterTyped: null, open: {}, lists: {} });
  sfState.reveal = pick;
  go("snowflake_objects");
}
