// The SQL query page for a lakehouse or, as the Warehouse page, a Fabric warehouse: tabs, the CodeMirror editor, running through the engine and
// paging results. Split out of app.js (HD-056). It loads before app.js, which registers renderQuery,
// and uses app.js helpers (h, rpc, state) only when its functions are called.

// ---------- SQL query page ----------

// SQL over one lakehouse's tables, run on this PC by the sidecar (DuckDB). The editor is sqleditor.js.
const QUERY_HINT = "-- Spark SQL runs on this PC. Press Ctrl+Enter to run.\n";
const SQL_AUTO_CHECK_LIMIT = 100000;  // characters; a longer query is checked when the person asks
const WAREHOUSE_HINT = "-- T-SQL runs in Fabric on this warehouse and uses capacity. It only reads unless you tick Allow changes.\n";
const sqlPage = { ref: null, tabs: [], active: 0, tables: null, cols: {}, open: {}, pending: {}, editor: null };
// Warehouses whose first run this session the person has confirmed (a warehouse run uses capacity).
const sqlWarehouseOk = new Set();
// The lakehouse or warehouse on the page, its tables, columns, catalog and monitoring were read as the last
// account, and Run would send its query as the next one, so they go and the page sends you to OneLake. The
// tabs' text stays on this PC (queryTabsKey) and comes back when the item is opened again. The run
// confirms and Allow changes (sqlchanges.js) were the last person's yes, so the next one is asked again.
onAccountChange(() => {  // features.js
  Object.assign(sqlPage, { ref: null, fabricRef: null, tabs: [], active: 0, tables: null, cols: {}, open: {}, pending: {}, catalog: null,
    whOpen: null, whFocus: null, whFilter: "", whMonitor: null, whMonitorShown: false, whCompareShown: false });
  sqlWarehouseOk.clear();
  sqlChangesOn.clear();
});

// The Explorer beside the query collapses to a thin strip with an expand button. The choice is kept on
// this PC for this Windows user; with none made yet, it starts collapsed in a window under 900 px wide,
// where the query needs the room (at 200% zoom, for one).
const SQL_EXPLORER_KEY = "fd.sql.explorer";

function sqlExplorerOpen() {
  try {
    const kept = localStorage.getItem(SQL_EXPLORER_KEY);
    if (kept === "open" || kept === "closed") return kept === "open";
  } catch { /* no storage: fall back to the window's width */ }
  return !window.matchMedia("(max-width: 900px)").matches;
}

function setSqlExplorerOpen(open) {
  try { localStorage.setItem(SQL_EXPLORER_KEY, open ? "open" : "closed"); } catch { /* kept until the page is drawn again */ }
  sqlPage.explorerOpen = open;
  // Shown or hidden in place, not drawn again, so the editor keeps its undo history, cursor and scroll.
  for (const el of document.querySelectorAll(".sql-explorer")) el.hidden = !open;
  for (const el of document.querySelectorAll(".sql-explorer-strip")) el.hidden = open;
  document.querySelector(open ? ".sql-explorer-hide" : ".sql-explorer-show")?.focus();
}

// The Explorer's collapse button, or the strip that stands in for it while collapsed.
function sqlExplorerHide() {
  return btn("", "panel", () => setSqlExplorerOpen(false), "tool small sql-explorer-hide",
    { "aria-label": "Collapse the Explorer", title: "Collapse the Explorer", "aria-expanded": "true" });
}

function sqlExplorerStrip(open) {
  return h("aside", { class: "sql-explorer-strip", "aria-label": "Explorer", hidden: open },
    btn("", "panel", () => setSqlExplorerOpen(true), "tool small sql-explorer-show",
      { "aria-label": "Expand the Explorer", title: "Expand the Explorer", "aria-expanded": "false" }));
}

// WH-01: a warehouse ref is { kind: "warehouse" | "endpoint", workspace_id, workspace_name, item_id,
// name }. For "endpoint", item_id is the lakehouse's id, as sql_start's warehouse_ref takes it.
function isWarehouseRef(ref) {
  return ref?.kind === "warehouse" || ref?.kind === "endpoint";
}

function sqlRefKey(ref) {
  if (isPlatformRef(ref)) return `${ref.kind}.${ref.connection}`;  // WR-1091 (sqlplatform.js)
  if (isLocalRef(ref)) return `local.${ref.project}`;  // WR-1094 (sqllocal.js)
  return isWarehouseRef(ref) ? `${ref.kind}.${ref.item_id}` : ref?.lakehouse_id;
}

function openSqlQuery(ref) {
  sqlPracticePolicies = null;  // policies may have changed since the last visit
  if (!isPlatformRef(ref) && !isLocalRef(ref)) sqlPage.fabricRef = ref;  // what "Runs on" offers to go back to
  if (isLocalRef(ref)) sqlPage.localRef = ref;  // likewise, for files on this PC (WR-1094)
  if (!isPlatformRef(ref) && !isWarehouseRef(ref) && !isLocalRef(ref)) sqlRecentAdd(ref);  // Create > SQL query lists it (newsql.js)
  if (sqlRefKey(sqlPage.ref) !== sqlRefKey(ref)) {
    Object.assign(sqlPage, { ref, tabs: loadQueryTabs(ref), active: 0, tables: null, cols: {}, open: {}, pending: {},
      catalog: null, whOpen: null, whFocus: null, whFilter: "" });
  }
  go("query");
}

// The Warehouse page (WH-01): the SQL query page with a warehouse or SQL analytics endpoint as its target.
function openWarehouseQuery(ref) {
  openSqlQuery(ref);
}

// SQL best practices (Preview): SQ001 to SQ010 (sqlcompat/practices.py) on T-SQL, read on this PC with
// the compatibility check as you type; nothing runs. The project's governance policies tune the rules
// (governance_practice_settings), read once per visit to the page.
const SQL_PRACTICE_TARGETS = ["warehouse", "endpoint", "sqldb"];
let sqlPracticePolicies = null;  // a promise of { settings, policies, note }

function sqlPracticeSettings() {
  if (!sqlPracticePolicies) {
    sqlPracticePolicies = rpc("governance_practice_settings", { kind: "sql" }).catch((err) => ({ settings: {}, policies: [],
      note: `The policies couldn't be read, so every rule is on as built: ${String(err.message || err).replace(/^Error: /, "")}` }));
  }
  return sqlPracticePolicies;
}

function sqlPracticeLabel(r) {
  const n = r?.findings?.length || 0;
  return n ? `Best practices · ${n}` : "Best practices";
}

// A finding's place in the text, in code points as the engine counts them: line and col start at 1.
function sqlPracticeOffset(text, line, col) {
  const lines = text.split("\n");
  let at = 0;
  for (let i = 0; i < Math.min(line - 1, lines.length); i++) at += [...lines[i]].length + 1;
  return at + Math.max(col - 1, 0);
}

function queryTabsKey(ref) {
  return isWarehouseRef(ref) || isPlatformRef(ref) || isLocalRef(ref) ? `fabric-desktop.sql.${sqlRefKey(ref)}` : `fabric-desktop.sql.${ref.lakehouse_id}`;
}

function loadQueryTabs(ref) {
  const wh = isWarehouseRef(ref);
  const plat = isPlatformRef(ref);
  try {
    const saved = JSON.parse(localStorage.getItem(queryTabsKey(ref)));
    if (Array.isArray(saved) && saved.length) {
      const tabs = saved.map((t) => ({ name: String(t.name), sql: String(t.sql), dialect: sqlDialect(t.dialect),
        ...(t.params && typeof t.params === "object" ? { params: sqlKeptParams(t.params) } : {}),
        ...(t.file && typeof t.file.name === "string" ? { file: t.file } : {}),
        ...(t.proj && typeof t.proj.path === "string" ? { proj: t.proj } : {}),
        ...(t.disk && typeof t.disk.path === "string" ? { disk: t.disk } : {}) }));
      return wh ? tabs.map((t) => ({ ...t, dialect: ref.kind })) : plat ? tabs.map((t) => ({ ...t, dialect: SQL_PLATFORMS[ref.kind].editor })) : tabs;
    }
  } catch { /* no saved tabs */ }
  if (plat) return [{ name: "Query 1", sql: sqlPlatformHint(ref), dialect: SQL_PLATFORMS[ref.kind].editor }];
  if (isLocalRef(ref)) return [{ name: "Query 1", sql: sqlLocalHint(ref), dialect: "duckdb" }];
  return [wh ? { name: "Query 1", sql: WAREHOUSE_HINT, dialect: ref.kind } : { name: "Query 1", sql: QUERY_HINT, dialect: "spark" }];
}

// S17: a tab's kept parameter values, as read back from this PC's storage: {name: {type, value}}.
function sqlKeptParams(raw) {
  const out = {};
  for (const [name, v] of Object.entries(raw || {})) {
    if (/^[A-Za-z_]\w*$/.test(name) && v && SQL_PARAM_TYPES[v.type] && typeof v.value === "string") out[name] = { type: v.type, value: v.value };
  }
  return out;
}

// "region = West, start_date = 2026-10-01": the values a run used, for the band and the history.
function sqlParamsText(list) {
  return list.map((x) => `${x.name} = ${x.value.length > 40 ? `${x.value.slice(0, 40)}…` : x.value}`).join(", ");
}

// S38: a tab's parameter values (those its SQL uses) go into its .sql file as one comment line at the top, and come back out
// when the file opens, so the values travel with the file and the SQL itself stays as written.
const SQL_FILE_PARAMS = "-- KratosForge parameters: ";

function sqlFileText(sql, params) {
  const used = new Set(sqlParamNames(sql).map((x) => x.name));  // only the values this SQL asks for
  const kept = Object.fromEntries(Object.entries(sqlKeptParams(params)).filter(([name]) => used.has(name)));
  return Object.keys(kept).length ? `${SQL_FILE_PARAMS}${JSON.stringify(kept)}\n${sql}` : sql;
}

function sqlFileSplit(text) {
  if (!text.startsWith(SQL_FILE_PARAMS)) return { sql: text, params: null };
  const end = text.indexOf("\n");
  const line = end < 0 ? text : text.slice(0, end);
  try {
    const params = sqlKeptParams(JSON.parse(line.slice(SQL_FILE_PARAMS.length)));
    return { sql: end < 0 ? "" : text.slice(end + 1), params: Object.keys(params).length ? params : null };
  } catch { return { sql: text, params: null }; /* not our line after all: the SQL keeps it */ }
}

// A tab opened from (or saved as) a .sql file has changes the file doesn't, when its text with its
// parameter line differs from what was last read or written. Unknown (null) counts as changed.
function sqlDiskDirty(t) {
  return !!t.disk && (t.disk.saved == null || sqlFileText(t.sql, t.params) !== t.disk.saved);
}

function saveQueryTabs() {
  try {
    localStorage.setItem(queryTabsKey(sqlPage.ref),
      JSON.stringify(sqlPage.tabs.map((t) => ({ name: t.name, sql: t.sql, dialect: t.dialect || "spark", ...(t.file ? { file: t.file } : {}),
        ...(t.params && Object.keys(t.params).length ? { params: t.params } : {}),
        ...(t.proj ? { proj: t.proj } : {}), ...(t.disk ? { disk: t.disk } : {}) }))));
    return true;
  } catch { return false; /* storage unavailable: tabs last for this session */ }
}

// The SQL editor's completion provider for one lakehouse (the shape is described in sqleditor.js).
// Tables are the ones the page already listed; each table's columns are asked for once.
function lakehouseSqlProvider(p, ref, changed) {
  const key = (t) => sqlTableName(t.schema, t.name);
  return {
    id: isLocalRef(ref) ? `local:${ref.project}` : `lakehouse:${ref.lakehouse_id}`,
    label: ref.name,
    tables: () => Object.entries(p.tables || {}).flatMap(([schema, names]) => names.map((name) => ({ schema, name }))),
    cachedColumns: (t) => p.cols[key(t)] || undefined,
    columns(t) {
      const k = key(t);
      if (p.cols[k]) return Promise.resolve(p.cols[k]);
      if (isLocalRef(ref)) return Promise.resolve([]);  // a project's columns come with its tables (sqllocal.js)
      if (!p.pending[k]) {
        p.pending[k] = rpc("table_columns", { lakehouse_ref: ref, table: k })
          // Kept only while the same item is open: after an account change (features.js) the page has none.
          .then((cols) => { if (p.ref !== ref) return cols || []; p.cols[k] = cols || []; changed(); return p.cols[k]; })
          .catch(() => { if (p.ref === ref) p.cols[k] = []; return []; });  // offline or no access: no column names, ask again after Refresh
      }
      return p.pending[k];
    },
  };
}

// A query that succeeds after running longer than this (engine seconds) gets a spark; quicker ones don't.
const SQL_SPARK_SECONDS = 2;

// Before the first warehouse run of this app session (a query or the explorer's catalog), ask: it
// runs in Fabric and uses capacity. Resolves true to go ahead.
async function warehouseRunOk(ref) {
  if (sqlWarehouseOk.has(sqlRefKey(ref))) return true;
  const ok = await confirmDialog(`Run this query in Fabric on ${ref.name}?`,
    `It runs on the ${ref.kind === "endpoint" ? "SQL analytics endpoint" : "warehouse"} in ${ref.workspace_name || "its workspace"}, ` +
    "as you, and uses capacity. Until you tick Allow changes, only a query that reads is sent; anything that would change the warehouse is refused before Fabric is asked. " +
    "This asks once per warehouse each time the app starts.", "Run in Fabric");
  if (ok) sqlWarehouseOk.add(sqlRefKey(ref));
  return ok;
}

// WH-08: the Messages view: what the last run did, from its status. Never the SQL.
function sqlMessages(ex, tab, target) {
  if (!ex) return h("p", { class: "muted-text", style: "padding:12px 16px" }, tab.error ? tab.error.replace(/^Error: /, "") : "No query has run in this tab yet.");
  const time = (s) => (s ? timeText(s * 1000, { seconds: true }) : "");
  const lines = [`Target: ${target}`];
  if (ex.created) lines.push(`Queued at ${time(ex.created)}`);
  if (ex.started) lines.push(`Started at ${time(ex.started)}`);
  if (ex.ended) lines.push(`Ended at ${time(ex.ended)} after ${ex.seconds} s`);
  lines.push(`State: ${SQL_STATE[ex.state]?.[1] || ex.state}${ex.state === "completed" ? ` · ${(ex.rows || 0).toLocaleString()} row${ex.rows === 1 ? "" : "s"}` +
    ` · ${(ex.columns?.length || 0).toLocaleString()} column${ex.columns?.length === 1 ? "" : "s"}` : ""}`);
  if (ex.change) lines.push(`Change: ${(ex.affected || 0).toLocaleString()} row${ex.affected === 1 ? "" : "s"} affected · ${ex.committed ? "committed" : "nothing kept"}`);
  if (ex.refused) lines.push(`Refused before it ran: statement ${ex.refused.statement} ${ex.refused.label}`);
  if (tab.multi) {  // S14: what each statement did
    for (const u of tab.multi.units) {
      const at = tab.multi.units.indexOf(u) + 1;
      const x = ex.parts?.find((p) => p.statement === at);
      lines.push(`Statement ${u.n}${u.known ? ` (line ${u.line})` : ""}: ${sqlPartLabel(u, ex, tab.multi).text.replace(/^\d+ /, "")}` +
        `${x?.seconds != null ? ` · ${x.seconds} s` : ""}`);
    }
  }
  if (ex.error) lines.push(`Message: ${ex.error}`);
  if (ex.time_limit_minutes) lines.push(`Time limit: ${ex.time_limit_minutes} minutes`);
  return h("pre", { class: "sql-messages" }, lines.join("\n"));
}

// The rows the Chart view draws: the run's snapshot, a page at a time, up to SQL_CHART_ROWS.
async function sqlChartRows(execution, part) {
  const rows = [];
  let columns = [], total = 0;
  for (let offset = 0; rows.length < SQL_CHART_ROWS;) {
    const page = await rpc("sql_page", { execution, offset, ...sqlPartArg(part) });
    if (page.rerun_needed) throw new Error(page.message);
    ({ columns, total } = page);
    rows.push(...page.rows);
    if (!page.has_next || !page.rows.length) break;
    offset += page.rows.length;
  }
  return { columns, rows: rows.slice(0, SQL_CHART_ROWS), total };
}

// A managed run's state on the Results band: [pill class, label].
// An export's format as it is said and shown: Parquet is a name, not an acronym to spell out.
const EXPORT_NAME = { csv: "CSV", json: "JSON", parquet: "Parquet", xlsx: "Excel" };
const SQL_STATE = { queued: ["busy", "Queued"], running: ["busy", "Running"], cancelling: ["busy", "Stopping"],
  completed: ["ok", "Succeeded"], failed: ["bad", "Failed"], cancelled: ["", "Stopped"], timed_out: ["bad", "Timed out"] };

// Follow a run until it finishes. Polls quickly at first, then once a second; stops following when
// the tab starts another run.
async function followRun(tab, status) {
  let wait = 150;
  while (["queued", "running", "cancelling"].includes(status.state)) {
    await new Promise((r) => setTimeout(r, wait));
    wait = Math.min(1000, wait * 1.5);
    const next = await rpc("sql_status", { execution: status.id });
    if (tab.exec?.id !== status.id) return null;
    tab.exec = status = next;
    sqlPage.redraw?.();
  }
  return status;
}

// Editor parity S14: the part (statement) of a run with several whose result is shown, as sql_page's argument.
const sqlPartArg = (part) => (part ? { part } : {});

async function loadPage(tab, offset) {
  try {
    // The grid's sort and filters (sqlgrid.js) apply to every row of the run's snapshot, or of the
    // statement's (S14) when the run had several, on this PC.
    const page = await rpc("sql_page", { execution: tab.exec.id, offset, ...sqlGridQuery(tab.grid), ...sqlPartArg(tab.multi?.part) });
    if (page.rerun_needed) { tab.result = null; tab.error = page.message; tab.errorRetry = null; return; }
    if (page.filter_error) { sqlGridState(tab).filterError = page.filter_error; return; }  // the rows on screen stay
    if (tab.grid) {  // another page: the selection and an open value were on the page before
      Object.assign(tab.grid, { filterError: null, sel: null });
      if (tab.grid.side?.kind === "value") tab.grid.side = null;
    }
    Object.assign(tab, { result: page, error: null, errorRetry: null });
  } catch (err) {
    tab.error = String(err);
    tab.errorRetry = () => loadPage(tab, offset).then(() => sqlPage.redraw?.());  // reads the same page again
  }
}

// S14: the statement whose result a finished run with several shows first: the one that failed, else the
// last that returned rows, else the last that ran.
function sqlPickPart(status) {
  if (status.failed_statement) return status.failed_statement;
  const parts = status.parts || [];
  return ([...parts].reverse().find((x) => x.columns?.length && !sqlPartIsCount(x)) || parts.at(-1))?.statement ?? null;
}

// DuckDB answers a statement that makes or changes something with one Count column; that isn't rows to show.
const sqlPartIsCount = (x) => x.columns?.length === 1 && x.columns[0].name === "Count" && x.rows <= 1;

// A statement's first word (SELECT, UPDATE, CREATE), comments and strings aside.
function sqlVerb(text) {
  return (sqlMask(text).text.trim().match(/^[A-Za-z]+/)?.[0] || "").toUpperCase();
}

// The label of a statement's result tab: its number, what it is and what it gave, as "2 SELECT · 5 rows".
function sqlPartLabel(u, ex, multi) {
  const n = (k) => k.toLocaleString();
  const at = multi.units.indexOf(u) + 1;
  const x = ex?.parts?.find((p) => p.statement === at);
  const verb = sqlVerb(u.text);
  if (x) {
    const kept = !multi.change || ex.committed || !["failed", "cancelled", "timed_out"].includes(ex.state);
    const what = x.affected != null ? `${n(x.affected)} row${x.affected === 1 ? "" : "s"} ${kept ? "changed" : "rolled back"}`
      : x.columns?.length && !sqlPartIsCount(x) ? `${n(x.rows)} row${x.rows === 1 ? "" : "s"}` : "Done";
    return { state: "done", text: `${u.n} ${verb} · ${what}` };
  }
  if (ex?.failed_statement === at) return { state: "bad", text: `${u.n} Error` };
  if (ex && ["queued", "running", "cancelling"].includes(ex.state) && (ex.statement || 1) === at) return { state: "busy", text: `${u.n} ${verb} · Running` };
  return { state: "skip", text: `${u.n} Not run` };
}

// S27: each tab's last runs that left a result, newest first, and the ones pinned. Kept in memory, so on this
// PC until the tab or the app closes; a pinned result's snapshot is kept by the engine until it's unpinned.
const SQL_RESULT_HISTORY_MAX = 20;
function sqlResultHistoryAdd(tab, entry) {
  let unpinned = 0;
  tab.history = [entry, ...(tab.history || [])].filter((e) => e.pinned || ++unpinned <= SQL_RESULT_HISTORY_MAX);
}

function cellText(v) {
  if (v === null || v === undefined) return "NULL";
  return typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: 6 }) : String(v);
}

function renderQuery() {
  const p = sqlPage;
  const ref = p.ref;
  if (!ref) return go("onelake");
  // A Databricks or Snowflake warehouse is Preview (WR-1091): with it hidden, the page goes back to Fabric.
  if (isPlatformRef(ref) && !sqlPlatformsOn()) return p.fabricRef ? openSqlQuery(p.fabricRef) : go("onelake");
  if (isLocalRef(ref) && !sqlLocalOn()) return p.fabricRef ? openSqlQuery(p.fabricRef) : go("create");
  if (!p.tabs[p.active]) p.active = 0;
  const tab = p.tabs[p.active];
  const wh = isWarehouseRef(ref);
  // WR-1091 (Preview): a Databricks SQL warehouse or a Snowflake warehouse (sqlplatform.js). Its tabs use the
  // nearest editor dialect for highlighting (Spark SQL, DuckDB's for Snowflake); the platform runs the SQL.
  const plat = isPlatformRef(ref);
  const P = plat ? SQL_PLATFORMS[ref.kind] : null;
  // WR-1094 (Preview): a local data project on this PC, files in a folder or an empty scratch database (sqllocal.js).
  // It's the lakehouse page with the project's tables, run by the local data engine: no sign-in, nothing in Fabric.
  const loc = isLocalRef(ref);
  const explorerOpen = p.explorerOpen ?? sqlExplorerOpen();
  tab.dialect = wh ? ref.kind : plat ? P.editor : sqlDialect(tab.dialect);
  const here = () => state.view === "query" && p.ref === ref && p.tabs[p.active] === tab;
  const runsHere = () => wh || plat || SQL_DIALECTS[tab.dialect].runsHere;
  const where = wh ? "in Fabric" : plat ? `in ${P.name}` : "on this PC";
  if (loc && !["duckdb", "spark"].includes(tab.dialect)) tab.dialect = "duckdb";

  const setSql = (text) => { tab.sql = text; saveQueryTabs(); drawParamChip(); drawDirty(); };
  // S38: the dot on a tab opened from a .sql file while it has changes the file doesn't.
  const drawDirty = () => { for (const [t, dot] of p.dirtyDots || []) dot.hidden = !sqlDiskDirty(t); };
  p.editor?.destroy();
  const provider = wh ? warehouseSqlProvider(ref) : plat ? SQL_PLATFORM_PROVIDER : lakehouseSqlProvider(p, ref, () => { if (here()) editor.refresh(); });
  const editor = p.editor = createSqlEditor({
    doc: tab.sql,
    dialect: tab.dialect,
    provider,
    on: {
      change: setSql,
      run: () => run(),
      runStatement: () => {
        const stmt = editor.statement();
        if (stmt.trim()) run(stmt, [], { single: true });
      },
      togglePane: () => togglePane(),
      definition: () => goToDefinition(),
      peek: () => peekDefinition(),
      save: () => {
        if (tab.disk) { saveDisk(false); return; }
        if (tab.proj) { whProjectSave(tab).then((ok) => { if (ok) { saveQueryTabs(); p.whProjectView?.refresh(); } }); return; }
        const ok = saveQueryTabs();
        toast(ok ? `Saved ${tab.name}` : "Could not save the query: this PC's app storage is unavailable", !ok);
      },
      format: () => formatSql(),
    },
    check: (text, dialect) => checkSql(text, dialect),
  });
  // F5 with focus outside the editor (app.js): runs this tab's query, as Run does.
  p.runQuery = () => { if (here()) run(); };
  const insertAtCursor = (text) => editor.insert(text);

  // SQL-002: the compatibility check, run by the editor shortly after typing stops. It reads the SQL
  // with the chosen engine's documented rules; nothing runs and nothing is sent to Fabric.
  async function checkSql(text, dialect) {
    if (plat) { tab.compat = tab.practices = null; return null; }  // the platform's own SQL: no check on this PC
    tab.compatLong = text.length > SQL_AUTO_CHECK_LIMIT && !tab.checkLong;
    if (!text.trim() || tab.running || tab.compatLong) {
      if (!text.trim()) tab.compat = tab.practices = null;
      if (here()) drawCompat();
      return null;
    }
    tab.checkLong = false;
    const failed = (err) => ({ failed: String(err).replace(/^Error: /, "") });
    const practices = async () => {
      if (!SQL_PRACTICE_TARGETS.includes(dialect)) return null;
      const pol = await sqlPracticeSettings();
      learnSetTeam("sql", pol.guidance);  // learn.js: the team's default level (GD-09)
      try {
        const out = await rpc("sql_practices", { query: text, target: dialect, settings: pol.settings || {} });
        await learnPrepareFindings(out.findings, (f) => text.split("\n")[f.line - 1]);  // learn.js: for Dismiss
        await learnPrepareFixes(out.findings, text, dialect, provider);  // learn.js: Try the fix
        return { ...out, settings: pol.settings || {}, policies: pol.policies || [], note: pol.note || "" };
      } catch (err) {
        return failed(err);
      }
    };
    // Practices draw when they arrive, so the compatibility result never waits for them.
    practices().then((bp) => {
      if (!here() || editor.text() !== text) return;
      tab.practices = bp;
      drawCompat();
    });
    const report = await rpc("sql_analyze", { query: text, target: dialect }).catch(failed);
    if (!here() || editor.text() !== text) return null;
    tab.compat = report;
    tab.compatText = text;
    drawCompat();
    return report.failed ? null : report;
  }

  // SQL-003: each run is a managed query on this PC (sql_exec.py): queued, then running in a process
  // of its own, with Stop and the time limit in Settings > Advanced > SQL queries. Results come a page at a time from
  // the run's snapshot, so a large result is never loaded whole. On the Warehouse page (WH-01) the
  // same managed run sends one query that reads to the warehouse (sql_start target "warehouse").
  //
  // S14 (Preview): a script of several statements runs them one after the other in one session, each with a
  // result tab of its own, and stops at the first that fails. `opts.units` runs these statements (Run from
  // statement n); `opts.single` runs `query` as one statement whatever it holds (Ctrl+Shift+Enter).
  async function run(query = editor.chosen(), allow = [], opts = {}) {
    if (!query.trim() || tab.running) return;
    if (p.pane === "hidden") p.pane = null;  // a run shows its results, as in SSMS
    if (plat) return runPlatform(query);
    if (!runsHere()) {
      toast(`${SQL_DIALECTS[tab.dialect].label} can't run on this PC. Pick Spark SQL or DuckDB to run here.`, true);
      return;
    }
    // S17 (Preview): the query's parameters. Run asks for their values once; the tab keeps them.
    const names = previewShown() && PREVIEW_FEATURES.sqlParams ? sqlParamNames(query) : [];
    if (names.length && (opts.ask || names.some((x) => !tab.params?.[x.name]))) {
      askParams(names, () => run(query, allow, { ...opts, ask: false }));
      return;
    }
    const used = names.map((x) => ({ name: x.name, type: tab.params[x.name].type, value: tab.params[x.name].value }));
    const withParams = used.length ? { params: used } : {};
    const units = opts.units || (previewShown() && PREVIEW_FEATURES.sqlStatements && !opts.single ? splitScript(query) : []);
    const multi = units.length > 1;
    const each = multi ? { statements: units.map((u) => u.text) } : {};
    // WH-10b: with Allow changes ticked, ask the engine what the script does first; a change has its own confirm.
    const whRef = wh ? { workspace_id: ref.workspace_id, item_id: ref.item_id, kind: ref.kind } : null;
    let change = false;
    if (wh && whChangesTicked(ref)) {
      let plan;
      try {
        plan = await rpc("sql_start", { query, target: "warehouse", dialect: "tsql", warehouse_ref: whRef, allow: ["warehouse_write"], dry_run: true, ...each, ...withParams });
      } catch (err) {
        Object.assign(tab, { error: String(err), errorRetry: () => run(query), result: null, exec: null });
        sqlPage.redraw?.();
        return;
      }
      if (plan.refused) {
        Object.assign(tab, { error: `Statement ${plan.refused.statement} was refused (${plan.refused.reason}), so nothing was sent. A warehouse change can't do this.`,
          errorRetry: null, result: null, exec: null });
        sqlPage.redraw?.();
        return;
      }
      if (plan.permission === "warehouse_write") {
        if (!(await whChangeConfirm(ref, plan))) return;
        change = true;
      }
    }
    if (wh && !change && !(await warehouseRunOk(ref))) return;
    if (wh && !sqlPage.catalog) loadCatalog();
    tab.running = true;
    const startedAt = Date.now();
    Object.assign(tab, { error: null, errorRetry: null, result: null, exec: null, ranNotice: "", chart: null, grid: sqlGridCarry(tab.grid),
      multi: multi ? { units, part: null, change, grids: {} } : null, old: null, ranParams: used });
    drawResults();
    announce("Query running");  // the pill is redrawn, not a live region: say the start and the end
    let status;
    try {
      status = await rpc("sql_start", wh
        ? { query, target: "warehouse", dialect: "tsql", warehouse_ref: whRef, ...each, ...withParams,
          ...(change ? { allow: ["warehouse_write"], confirm: true, confirm_name: ref.name } : {}) }
        : loc ? { query, target: "local", project: ref.project, dialect: tab.dialect, confirm: !!opts.confirm, ...each, ...withParams }
        : { query, lakehouse_ref: ref, dialect: tab.dialect, allow, ...each, ...withParams });
      Object.assign(tab, { exec: status, ranSql: query, ranDialect: tab.dialect });
      status = await followRun(tab, status);
    } catch (err) {
      tab.error = String(err);
      tab.errorRetry = () => run(query, allow, opts);  // runs it again through the same checks, including any confirmation
    }
    if (tab.multi && status) {
      tab.multi.part = sqlPickPart(status);
      if (status.parts?.some((x) => x.statement === tab.multi.part)) await loadPage(tab, 0);
    } else if (status?.state === "completed") await loadPage(tab, 0);
    tab.running = false;
    if (loc && status?.refused && !opts.confirm && SQL_LOCAL_CONFIRMS.includes(status.refused.permission)) {
      sqlPage.redraw?.();
      if (await sqlLocalConfirm(ref, status.refused)) return run(query, allow, { ...opts, confirm: true });
    } else if (!loc && status?.refused?.permission === "local_mutation" && !allow.length) {
      sqlPage.redraw?.();
      const ok = await confirmDialog("Let this query change its own session?",
        `Statement ${status.refused.statement} ${status.refused.label}: a temp view, a table made in the query, a cache. ` +
        "Only this run's own DuckDB session on this PC changes; no lakehouse table, file or Fabric item does. Nothing has run yet.", "Run");
      if (ok) return run(query, ["local_mutation"], opts);
    }
    if (status?.state === "completed") {
      // Local T-SQL: where this PC's answer can differ from a warehouse's (a decimal done in floating point, say).
      tab.ranNotice = wh ? "" : [loc ? "" : localNotice(query), ...(status.notes || [])].filter(Boolean).join(" ");
      if (loc && sqlLocalChanges(query)) loadTables();  // a table it made or dropped shows in the explorer
      tab.resultQuery = query;  // for Copy › INSERT statements, which names the query's table
      if (tab.exportAfter) { const [fmt, raw] = tab.exportAfter; delete tab.exportAfter; exportResult(fmt, raw); }
    } else if (status && !tab.errorRetry) {  // a failed engine call keeps its own message and Retry
      tab.error = status.error || `The query ${SQL_STATE[status.state]?.[1].toLowerCase() || status.state}.`;
      if (wh && !change && status.refused && whChangesAllowed()) tab.error += " To change the warehouse, tick Allow changes at the top of the page.";
    }
    if (change && status?.state === "completed") {
      toast(`Changed ${ref.name}: ${(status.affected || 0).toLocaleString()} row${status.affected === 1 ? "" : "s"} affected, committed.`);
      if (sqlPage.catalog) loadCatalog();  // tables, views or procedures may have changed
    }
    // S27: a run that left a result goes into this tab's result history.
    if (status && (status.state === "completed" || status.parts?.length)) {
      sqlResultHistoryAdd(tab, { id: status.id, at: startedAt, sql: query, rows: status.rows ?? 0, seconds: status.seconds ?? null,
        multi: tab.multi ? { units: tab.multi.units, change: tab.multi.change } : null, params: used, pinned: false });
    }
    // WH-07: each run that reached the engine goes into this PC's history for the warehouse. S36
    // (Preview): a lakehouse's runs go into its own, with Preview features shown.
    if ((wh || previewShown()) && status?.state) {
      sqlHistoryAdd(ref, { at: startedAt, sql: query, state: status.state, seconds: status.seconds ?? null, rows: status.rows ?? null,
        change: change || undefined, affected: change ? status.affected ?? null : undefined,
        error: status.state === "completed" ? undefined : sqlHistoryError(status.error),
        batch: status.failed_batch || undefined });  // WR-207: the error's own numbers are masked in history
      if (p.whAside === "history") p.whRedraw?.();
    }
    sqlPage.redraw?.();
    if (here()) {
      editor.recheck();
      runFx(status, allow);
      announce(status?.state === "completed" && !tab.error
        ? `Query succeeded: ${(status.rows ?? 0).toLocaleString()} row${status.rows === 1 ? "" : "s"}`
        : `Query ${(SQL_STATE[status?.state]?.[1] || "failed").toLowerCase()}`);
    }
  }

  // WR-1091: a run on the platform warehouse, one statement or several, reading only (sqlPlatformStart asks
  // first). The engine refuses anything that isn't a read before it sends it, so a refusal says "Not sent".
  async function runPlatform(query) {
    tab.running = true;
    const startedAt = Date.now();
    Object.assign(tab, { error: null, errorRetry: null, result: null, exec: null, ranNotice: "", chart: null, grid: sqlGridCarry(tab.grid),
      multi: null, old: null, ranParams: [] });
    drawResults();
    let status = null;
    try {
      status = await sqlPlatformStart(ref, { query });
      if (status) {
        announce("Query running");  // only once it's sent: a confirm the person declined runs nothing
        Object.assign(tab, { exec: status, ranSql: query, ranDialect: tab.dialect });
        status = await followRun(tab, status);
      }
    } catch (err) {
      tab.error = String(err);
      tab.errorRetry = () => run(query);
    }
    if (status?.state === "completed") await loadPage(tab, 0);
    tab.running = false;
    const refused = status?.error_kind === "permission";
    if (status?.state === "completed") {
      tab.resultQuery = query;
      sqlResultHistoryAdd(tab, { id: status.id, at: startedAt, sql: query, rows: status.rows ?? 0, seconds: status.seconds ?? null,
        multi: null, params: [], pinned: false });
    } else if (status && !tab.errorRetry) {
      // Not sent: the engine's reason and where to run it, then (Snowflake) the build-on-this-PC path.
      tab.error = refused ? `Not sent. ${String(status.error || "").replace(/^Error: /, "")}${ref.kind === "snowflake"
        ? " Or build it on this PC against a lakehouse first, then carry it to Snowflake." : ""}`
        : status.error || `The query ${SQL_STATE[status.state]?.[1].toLowerCase() || status.state}.`;
    }
    if (status?.state) {
      sqlHistoryAdd(ref, { at: startedAt, sql: query, state: status.state, seconds: status.seconds ?? null, rows: status.rows ?? null,
        refused: refused || undefined, error: status.state === "completed" ? undefined : sqlHistoryError(status.error) });
      if (p.whAside === "history") p.whRedraw?.();
    }
    sqlPage.redraw?.();
    if (here()) {
      runFx(status, []);
      announce(status?.state === "completed" && !tab.error
        ? `Query succeeded: ${(status.rows ?? 0).toLocaleString()} row${status.rows === 1 ? "" : "s"}`
        : !status && !tab.error ? "Query not run" : refused ? "Query not sent" : `Query ${(SQL_STATE[status?.state]?.[1] || "failed").toLowerCase()}`);
    }
  }

  // Check it on this PC (Databricks): the same SQL as Spark SQL in a new tab of the lakehouse this page last
  // showed, run there by DuckDB over tables already on this PC. Nothing is copied down.
  function checkOnThisPc() {
    const lh = sqlPage.fabricRef;
    const text = editor.text();
    openSqlQuery(lh);
    sqlPage.tabs.push({ name: `${tab.name} (this PC)`, sql: text, dialect: "spark" });
    sqlPage.active = sqlPage.tabs.length - 1;
    saveQueryTabs();
    if (state.view === "query") renderQuery();
  }

  // KF-MO-005: a spark on the Results pill when a query that took a while succeeds, the ember when one
  // fails; a stop, a quick query or a confirmation the person declined plays nothing. Uses the
  // engine's own seconds, and runs after the redraw, which replaces the pill. run() announces the outcome.
  function runFx(status, allow) {
    const pill = band.querySelector(".sql-pill");
    if (status?.state === "completed" && !tab.error && status.seconds > SQL_SPARK_SECONDS) forgeEvent("sql.succeeded", pill);
    else if (["failed", "timed_out"].includes(status?.state)
      && !(status.refused?.permission === "local_mutation" && !allow.length)) forgeEvent("sql.failed", pill);
  }

  // S14: the script's statements, with where each starts in the editor (when the run's text is there).
  function splitScript(query) {
    const text = editor.text();
    const sel = editor.selection();
    const at = sel.to > sel.from && text.slice(sel.from, sel.to) === query ? sel.from : text.indexOf(query);
    const firstLine = at >= 0 ? text.slice(0, at).split("\n").length : 1;
    return sqlSplitStatements(query, { tsql: wh, dialect: tab.dialect, base: Math.max(at, 0), firstLine })
      .map((u, i) => ({ ...u, n: i + 1, known: at >= 0 }));
  }
  function selectPart(n) {
    const m = tab.multi;
    if (!m || m.part === n) return;
    // Each statement's result keeps its own sort, filters and selection (the grid, sqlgrid.js).
    (m.grids ||= {})[m.part] = tab.grid;
    m.part = n;
    Object.assign(tab, { result: null, chart: null, grid: m.grids[n] || sqlGridCarry(tab.grid) });
    drawResults();
    if (tab.exec?.parts?.some((x) => x.statement === n)) loadPage(tab, 0).then(() => sqlPage.redraw?.());
  }
  // Go to line n: selects the statement in the editor, when the editor still holds it where it ran from.
  function goToStatement(u) {
    if (!u.known || editor.text().slice(u.from, u.to) !== u.text) {
      toast("The SQL changed since this run, so the statement's place isn't known. Run it again to find it.");
      return;
    }
    editor.reveal(u.from, u.to);
  }
  // Run from statement n: that statement and the ones after it, as a new run.
  function runFrom(u) {
    const m = tab.multi;
    const rest = m.units.slice(m.units.indexOf(u));
    run(rest.map((x) => x.text).join(";\n"), [], { units: rest });
  }

  // S17: the parameters panel above the results: a type and a value for each, then Run with these values.
  const paramsBox = h("section", { class: "sql-params", "aria-labelledby": "sql-params-h", hidden: true });
  function askParams(names, go) {
    const kept = tab.params || {};
    const rows = names.map((x) => {
      const k = kept[x.name] || { type: /date/i.test(x.name) ? "date" : "text", value: "" };
      const type = h("select", { "aria-label": `Type of ${x.name}` },
        Object.entries(SQL_PARAM_TYPES).map(([id, label]) => h("option", { value: id, selected: id === k.type }, label)));
      const value = h("input", { value: k.value, "aria-label": `Value of ${x.name}`, spellcheck: "false", autocomplete: "off" });
      const why = h("small", { class: "error-text", role: "alert" });
      const hint = h("small", { class: "muted-text" }, `Used on line ${x.line}`);
      return { x, type, value, why, hint, el: h("label", {}, h("span", { class: "sql-param-name" }, x.name), h("span", { class: "f" }, type, value), why, hint) };
    });
    const runIt = () => {
      let bad = null;
      for (const r of rows) {
        const problem = sqlParamProblem(r.type.value, r.value.value);
        r.why.textContent = problem;
        r.hint.hidden = !!problem;
        r.value.setAttribute("aria-invalid", String(!!problem));
        bad ||= problem ? r : null;
      }
      if (bad) { bad.value.focus(); return; }
      tab.params = { ...(tab.params || {}), ...Object.fromEntries(rows.map((r) => [r.x.name, { type: r.type.value, value: r.value.value }])) };
      saveQueryTabs();
      paramsBox.hidden = true;
      drawParamChip();
      go();
    };
    for (const r of rows) r.value.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runIt(); } });
    paramsBox.replaceChildren(h("h3", { id: "sql-params-h" }, `This query has ${names.length} parameter${names.length === 1 ? "" : "s"}`, previewTag()),
      h("div", { class: "sql-param-fields" }, rows.map((r) => r.el)),
      h("div", { class: "row" }, btn("Run with these values", "play", runIt, "tool primary"),
        btn("Cancel", null, () => { paramsBox.hidden = true; editor.focus(); }, "tool outline"),
        h("span", { class: "muted-text small" }, "They're kept with this tab, and saved with it as a comment at the top of the .sql file. " +
          "They're sent as typed values, never pasted into the SQL.")));
    paramsBox.hidden = false;
    rows[0]?.value.focus();
  }
  // The chip in the actions bar: the values the tab keeps for the query's parameters, with Change.
  const paramChip = h("span", { class: "sql-param-chip", hidden: true });
  function drawParamChip() {
    const text = editor.text();
    const names = previewShown() && PREVIEW_FEATURES.sqlParams && text.length <= SQL_AUTO_CHECK_LIMIT ? sqlParamNames(text) : [];
    const kept = names.filter((x) => tab.params?.[x.name]);
    paramChip.hidden = !kept.length;
    if (!kept.length) { paramChip.replaceChildren(); return; }
    paramChip.replaceChildren(`${names.length} parameter${names.length === 1 ? "" : "s"}: `,
      sqlParamsText(kept.map((x) => ({ name: x.name, value: tab.params[x.name].value }))),
      h("button", { class: "link-btn", onclick: () => askParams(sqlParamNames(editor.text()), () => run(undefined, [], {})) }, "Change"));
  }

  // S27: an earlier run's result, read again from its snapshot on this PC. Nothing runs.
  async function openOld(entry) {
    if (tab.running) return;
    let st;
    try {
      st = await rpc("sql_status", { execution: entry.id });
    } catch {
      toast("That result is no longer on this PC: the engine was restarted, or it was cleaned up. Run the query again.", true);
      return;
    }
    if (!tab.old) tab.old = { latest: { exec: tab.exec, result: tab.result, multi: tab.multi, error: tab.error, errorRetry: tab.errorRetry,
      ranNotice: tab.ranNotice, chart: tab.chart, ranParams: tab.ranParams, grid: tab.grid } };
    tab.old.entry = entry;
    Object.assign(tab, { exec: st, result: null, chart: null, error: null, errorRetry: null, ranNotice: "", view: "results", ranParams: entry.params || [],
      grid: sqlGridCarry(tab.grid), multi: entry.multi ? { ...entry.multi, part: sqlPickPart(st), grids: {} } : null });
    if (tab.multi ? st.parts?.some((x) => x.statement === tab.multi.part) : st.state === "completed") await loadPage(tab, 0);
    else tab.error = st.error || "That run has no result.";
    sqlPage.redraw?.();
  }
  function backToLatest() {
    if (!tab.old) return;
    Object.assign(tab, tab.old.latest, { old: null });
    drawResults();
  }
  async function pinEntry(e, on) {
    const out = await attempt(() => rpc("sql_pin", { execution: e.id, pinned: on }), on ? "Could not pin the result" : "Could not unpin the result");
    if (!out) return;
    e.pinned = on;
    drawResults();
  }
  async function compareWithLatest(e) {
    const latest = tab.old?.latest.exec;
    const out = latest && await attempt(() => rpc("learn_fix_compare", { before: e.id, after: latest.id }), "Could not compare the results");
    if (!out) return;
    const n = (k) => `${k.toLocaleString()} row${k === 1 ? "" : "s"}`;
    toast(out.result === "match" ? `Same rows as the latest run (${n(out.rows.after)}). Nothing ran.`
      : `Different from the latest run: ${n(out.rows.before)} then, ${n(out.rows.after)} in the latest. Nothing ran.`);
  }
  // The History view: this tab's runs, newest first, each opened again from its snapshot or pinned.
  function historyView() {
    const list = tab.history || [];
    if (!list.length) {
      return h("p", { class: "muted-text", style: "padding:12px 16px" },
        "No results yet. Each run's result is kept here, on this PC, until you close this tab.");
    }
    const latestId = (tab.old?.latest.exec || tab.exec)?.id;
    const first = (sql) => { const line = sql.trim().split("\n")[0]; return line.length > 80 ? `${line.slice(0, 80)}…` : line + (sql.trim().includes("\n") ? "…" : ""); };
    return h("div", { class: "sql-history" },
      h("table", { class: "sql-history-list" },
        h("thead", {}, h("tr", {}, h("th", {}, "Ran"), h("th", {}, "Query"), h("th", {}, "Rows"), h("th", {}, "Time"),
          h("th", {}, h("span", { class: "sr-only" }, "Pin")))),
        h("tbody", {}, list.map((e) => h("tr", { class: tab.old?.entry === e ? "on" : null },
          h("td", {}, timeText(e.at)),
          h("td", {}, h("button", { class: "link-btn", title: "Open this result again. Nothing runs.", onclick: () => openOld(e) }, h("code", {}, first(e.sql))),
            e.id === latestId ? h("span", { class: "sql-chip" }, "Latest") : null,
            e.multi ? h("span", { class: "muted-text" }, ` ${e.multi.units.length} statements`) : null,
            e.params?.length ? h("span", { class: "sql-chip" }, sqlParamsText(e.params)) : null),
          h("td", { class: "n" }, e.rows.toLocaleString()),
          h("td", { class: "n" }, e.seconds != null ? `${e.seconds} s` : ""),
          h("td", { class: "sql-pin-cell" }, e.pinned
            ? [h("span", { class: "sql-pin" }, "● Pinned"), btn("Unpin", null, () => pinEntry(e, false), "tool outline small sql-pinned", { title: "Kept until you unpin it" })]
            : btn("Pin", null, () => pinEntry(e, true), "tool outline small", { title: "Keep this result until you unpin it" })))))),
      h("p", { class: "muted-text sql-compat-note", style: "padding:8px 12px" },
        `The ${SQL_RESULT_HISTORY_MAX} most recent runs of this tab, kept on this PC until you close the tab or the app. Pinned results stay until you unpin them (up to 10).`));
  }

  async function stop() {
    if (!tab.exec) return;
    const out = await attempt(() => rpc("sql_cancel", { execution: tab.exec.id }), "Could not stop the query");
    if (out) { tab.exec = out; sqlPage.redraw?.(); }
  }

  async function goPage(offset) {
    if (!tab.result || tab.paging) return;
    tab.paging = true;
    await loadPage(tab, Math.max(0, offset));
    tab.paging = false;
    sqlPage.redraw?.();
  }

  // The result grid (sqlgrid.js): sort and filter read the first page again, over every row of the snapshot.
  function gridSort(column) {
    const g = sqlGridState(tab);
    g.sort = sqlGridNextSort(g.sort, column);
    goPageAgain();
  }
  function gridFilter(column, text) {
    const g = sqlGridState(tab);
    if (!g.filterOn || (g.filters[column] || "") === text) return;  // Filter turned off, or a new run, since it was typed
    g.filters[column] = text;
    goPageAgain();
  }
  function toggleFilter() {
    const g = sqlGridState(tab);
    g.filterOn = !g.filterOn;
    const had = Object.values(g.filters).some((t) => String(t).trim());
    if (!g.filterOn) {
      for (const t of Object.values(g.filterTimers || {})) clearTimeout(t);
      Object.assign(g, { filters: {}, filterError: null, filterTimers: {} });
    }
    if (!g.filterOn && had) goPageAgain();
    else drawResults();
    if (g.filterOn) grid.querySelector(".sql-filter")?.focus();
  }
  async function goPageAgain() {
    if (!tab.result) return;
    if (tab.paging) { tab.pageAgain = true; return; }  // the latest sort and filters are read when this page arrives
    tab.paging = true;
    do { tab.pageAgain = false; await loadPage(tab, 0); } while (tab.pageAgain);
    tab.paging = false;
    sqlPage.redraw?.();
  }

  // The grid's selection (sqlgrid.js): the band says how many cells, and Copy as copies them.
  function noteSelection() {
    const span = band.querySelector(".sql-run-msg");
    if (span && tab.result && !tab.error) span.textContent = resultMsg(tab.result);
  }
  async function copySelection(format) {
    const r = tab.result;
    if (!r || !r.rows.length) return;
    const g = sqlGridState(tab);
    const text = sqlGridCopyText(format, r, g.sel,
      { dialect: tab.dialect, table: format === "insert" ? sqlInsertTable(tab.resultQuery, tab.dialect) : undefined, vis: g.vis });
    const copied = await attempt(() => navigator.clipboard.writeText(text).then(() => true), "Could not copy");
    if (!copied) return;
    toast(sqlGridCopiedNote(format, sqlGridBlock(r, g.sel, g.vis)));
  }
  // Right-click or Shift+F10 on a cell: the mockup's Copy as menu.
  function cellMenu(td) {
    const g = sqlGridState(tab);
    if (!td || !g.sel) return;
    const at = { r: g.sel.f.r, c: g.vis?.[g.sel.f.c] ?? g.sel.f.c };  // the result's column, not its place on screen
    sqlGridMenu(td, grid.querySelector("table"), { copy: copySelection, open: () => openValue(at), stats: () => columnStats(at.c) });
  }
  // Columns...: show, hide and reorder the grid's columns; the dialog's list follows each change.
  function columnsDialog() {
    if (tab.result?.columns.length) sqlColumnsDialog(tab.result.columns, () => sqlGridState(tab), drawResults);
  }
  function openValue(at) {
    sqlGridState(tab).side = { kind: "value", at };
    drawSide(true);
  }
  async function columnStats(column) {
    const g = sqlGridState(tab);
    const side = { kind: "stats", column, data: { busy: true } };
    g.side = side;
    drawSide(true);
    try {
      side.data = await rpc("sql_column_stats", { execution: tab.exec.id, column, ...sqlPartArg(tab.multi?.part) });
    } catch (err) {
      side.data = { error: String(err).replace(/^Error: /, "") };
    }
    if (g.side === side && tab === sqlPage.tabs[sqlPage.active] && here()) drawSide(true);
  }
  function closeSide() {
    const g = tab.grid;
    if (!g?.side) return false;
    g.side = null;
    drawSide(true);
    return true;
  }
  function drawSide(shown) {
    const r = tab.result;
    const s = shown && r ? tab.grid?.side : null;
    const close = () => { closeSide(); grid.querySelector("table")?.focus(); };
    const panel = !s ? null : s.kind === "value" ? (r.rows[s.at.r] ? sqlValuePanel(r, s.at, { close,
      copy: (text) => attempt(() => navigator.clipboard.writeText(text).then(() => toast("Copied the value")), "Could not copy") }) : null)
      : sqlStatsPanel(r.columns[s.column], s.data, { close });
    sideBox.hidden = !panel;
    sideBox.replaceChildren(...(panel ? [panel] : []));
  }

  // Export ▾ CSV, Parquet, Excel or JSON: streamed from the run's snapshot to a new file in Downloads. A CSV puts an
  // apostrophe in front of a text cell a spreadsheet would run as a formula, unless raw (Keep raw values, WR-228).
  async function exportResult(format, raw = false) {
    if (!tab.exec || tab.exporting) return;
    const out = await attempt(() => rpc("sql_export", { execution: tab.exec.id, format, name: tab.name, ...sqlPartArg(tab.multi?.part),
      ...(raw ? { raw: true } : {}) }),
      "Could not export");
    if (!out) return;
    if (out.rerun_needed) {
      const again = await confirmDialog("Run the query again?",
        `${out.message} Running it again reads the tables as they are now, so the rows can differ.`, "Run again");
      if (again && tab.ranSql) { tab.exportAfter = [format, raw]; run(tab.ranSql); }
      return;
    }
    tab.exporting = out;
    sqlPage.redraw?.();
    announce(`Exporting ${EXPORT_NAME[format] || format}`);  // the progress line is redrawn, so it isn't read
    let st = out;
    while (st.state === "running") {
      await new Promise((r) => setTimeout(r, 300));
      try { st = await rpc("sql_export_status", { export: out.id }); } catch (err) { st = { ...st, state: "failed", error: String(err) }; }
      tab.exporting = st;
      sqlPage.redraw?.();
    }
    tab.exporting = null;
    sqlPage.redraw?.();
    // What the file couldn't keep exactly (a 19-digit ID in Excel, say) is said with it, never left silent.
    const notes = st.notes?.length ? `. ${st.notes.join(" ")}` : "";
    if (st.state === "completed") toast(`Saved ${st.rows.toLocaleString()} rows to ${st.path}${notes}`);
    else if (st.state === "cancelled") toast("Export stopped. No file was left behind.");
    else toast(`Could not export: ${st.error}`, true);
  }

  // After a run on this PC: say when the check found differences from Fabric, without blocking the run.
  function localNotice(query) {
    const r = tab.compat;
    if (!r?.diagnostics || tab.compatText === undefined || !tab.compatText.includes(query.trim())) return "";
    const local = r.diagnostics.filter((d) => d.category === "local" && d.rule !== "LOC-008").length;
    const engine = tab.dialect === "duckdb" ? "No Fabric engine runs DuckDB SQL as written"
      : `${local} finding${local === 1 ? "" : "s"} say Fabric Spark may give different results`;
    if (tab.dialect !== "duckdb" && !local) return "";
    return `Ran on this PC with DuckDB, not in Fabric. ${engine}; see Compatibility. A warning doesn't mean the query is wrong.`;
  }

  // Format the selection, or everything. The engine leaves the SQL alone and says why when it can't keep its meaning.
  async function formatSql() {
    const { from, to } = editor.selection();
    const whole = to <= from;
    const text = whole ? editor.text() : editor.text().slice(from, to);
    if (!text.trim()) return;
    const out = await attempt(() => rpc("sql_format", { query: text, dialect: tab.dialect }), "Could not format the SQL");
    if (!out || !here()) return;
    if (out.warning) toast(out.warning, true);
    else if (out.changed && editor.text().slice(whole ? 0 : from, whole ? undefined : to) === text) {
      editor.replace(out.sql, whole ? 0 : from, whole ? editor.text().length : to);
    }
  }

  async function saveAsTable() {
    const query = editor.chosen();
    if (!query.trim()) return;
    const name = await askText("Save as table", `Table name in ${ref.name}, written with the full query result`, "query_result", "Save");
    if (!name) return;
    toast(`Writing ${name}...`);
    let out = await attempt(() => rpc("save_sql", { query, lakehouse_ref: ref, table: name, dialect: tab.dialect }), "Could not save the table");
    if (out?.prod) {  // a workspace marked Prod: every write waits for the workspace's typed name (WR-249)
      const ws = out.prod, exists = out.exists;
      const go = await confirmDialog(exists ? "Replace the table in Prod?" : "Write to Prod?", exists
        ? `${ws} is a Prod workspace, and ${ref.name} already has a table called ${name}. Saving replaces all of its rows with this query's result.`
        : `${ws} is a Prod workspace. Saving writes the table ${name} to ${ref.name} there.`,
        exists ? "Replace" : "Save", { danger: true, typeToConfirm: ws });
      out = go && await attempt(() => rpc("save_sql", { query, lakehouse_ref: ref, table: name, mode: exists ? "overwrite" : "new", dialect: tab.dialect, confirm_name: ws }),
        "Could not save the table");
      if (out?.exists) {
        toast(`${ref.name} got a table called ${name} while you confirmed, so nothing was written. Save again to replace it.`, true);
        out = null;
      }
    } else if (out?.exists) {
      const replace = await confirmDialog("Replace the table?",
        `${ref.name} already has a table called ${name}. Saving replaces all of its rows with this query's result.`, "Replace", { danger: true, typeToConfirm: name });
      out = replace && await attempt(() => rpc("save_sql", { query, lakehouse_ref: ref, table: name, mode: "overwrite", dialect: tab.dialect, confirm_name: name }),
        "Could not save the table");
    }
    if (out) {
      toast(out.message);
      delete state.tree[treeKey(ref, "tables")];
      p.tables = null;
      loadTables();  // read again, so the explorer lists the new table instead of "Loading tables..."
    }
  }

  async function openInNotebook() {
    const query = editor.chosen().trim();
    await newNotebook(ref);
    if (!state.notebook) return;
    const cell = state.notebook.cells[0];
    setSource(cell, cell.source + `\ndf = lakehouse.sql("""\n${query.replace(/"""/g, '\\"\\"\\"')}\n""")\ndf\n`);
    markDirty();
    renderNotebook();
  }

  // S23: the rows on this page as tab-separated text (with headers), CSV, JSON or INSERT statements.
  const COPY_AS = { tsv: "", csv: " as CSV", json: " as JSON", insert: " as INSERT statements" };
  async function copyRows(format = "tsv") {
    const r = tab.result;
    if (!r) return;
    const text = sqlRowsAs(format, r.columns, r.rows,
      { dialect: tab.dialect, table: format === "insert" ? sqlInsertTable(tab.resultQuery, tab.dialect) : undefined });
    const copied = await attempt(() => navigator.clipboard.writeText(text).then(() => true), "Could not copy");
    if (copied) toast(sqlCopiedPageNote(r, COPY_AS[format]));
  }

  // Explorer: click a table to query it, a column to type its name.
  const tablesBox = h("div", { class: "explorer-content" });
  function queryTable(name) {
    const text = tab.dialect === "spark" || tab.dialect === "duckdb" ? `SELECT *\nFROM ${name}\nLIMIT 100;` : `SELECT TOP (100) *\nFROM ${name};`;
    if (!tab.sql.trim() || tab.sql === QUERY_HINT || tab.sql === WAREHOUSE_HINT) {
      editor.replace(text);
      run(text);
    } else {
      p.tabs.push({ name: nextTabName(), sql: text, dialect: tab.dialect, autorun: true });
      p.active = p.tabs.length - 1;
      saveQueryTabs();
      renderQuery();
    }
  }
  // S34 (Preview): Compare data, A and B each a table of this lakehouse or a query (sqlcompare.js).
  function openCompare(a) {
    if (wh) { openWarehouseCompare(a); return; }
    if (!runsHere()) { toast(`${SQL_DIALECTS[tab.dialect].label} can't run on this PC. Pick Spark SQL or DuckDB to compare data.`, true); return; }
    const tables = Object.entries(p.tables || {}).flatMap(([schema, names]) => names.map((n) => sqlTableName(schema, n, tab.dialect)));
    const provider = lakehouseSqlProvider(p, ref, () => {});
    const byName = new Map(Object.entries(p.tables || {}).flatMap(([schema, names]) => names.map((n) => [sqlTableName(schema, n, tab.dialect), { schema, name: n }])));
    sqlCompareDialog({ ref, dialect: tab.dialect, tables, a, columns: (name) => byName.has(name) ? provider.columns(byName.get(name)) : Promise.resolve([]) });
  }
  // On a warehouse, A and B are its tables, views or queries, each run in Fabric as a read with no allow,
  // after a confirm (both use capacity). Match rows on starts with a table's primary key when the
  // Diagram has read the keys; otherwise it starts empty.
  function openWarehouseCompare(a) {
    const cat = p.catalog?.key === sqlRefKey(ref) && p.catalog.state === "done" ? p.catalog : null;
    if (!cat) { toast("List the warehouse's objects first, with List objects in the Explorer."); return; }
    const list = new Map(sqlCompareWarehouseTables(cat, whName).map((t) => [t.name, t]));
    const whRef = { workspace_id: ref.workspace_id, item_id: ref.item_id, kind: ref.kind };
    sqlCompareDialog({ ref, dialect: "tsql", tables: [...list.keys()], a, where: "in Fabric",
      columns: (name) => Promise.resolve(list.get(name)?.columns || []),
      keys: (name) => [...(list.get(name)?.keys || [])],
      start: (query) => rpc("sql_start", { query, target: "warehouse", dialect: "tsql", warehouse_ref: whRef }),
      confirm: () => { const c = sqlCompareFabricConfirm(ref); return confirmDialog(c.title, c.text, "Run both"); } });
  }
  async function toggleColumns(t, name) {
    p.open[name] = !p.open[name];
    if (p.open[name] && !p.cols[name]) {
      drawTables();
      const cols = await lakehouseSqlProvider(p, ref, () => {}).columns(t);
      if (!cols.length && !p.cols[name]?.length) { p.open[name] = false; delete p.cols[name]; delete p.pending[name]; }
    }
    if (state.view === "query" && p.ref === ref) { drawTables(); if (here()) editor.refresh(); }
  }
  // S08: F12 shows the object under the cursor in the Explorer: on a lakehouse its table's row with its
  // columns open; on a warehouse its table, view, procedure or function in the tree, opened down to it.
  // Alt+F12 shows its definition in a panel under the cursor instead.
  const NOT_AN_OBJECT = wh ? "Put the cursor on the name of a table, view, procedure or function, or on an alias or one of its columns."
    : "Put the cursor on the name of a table or view, or on an alias or one of its columns.";
  // What the cursor names: { table } on a lakehouse, { object } (from the catalog) on a warehouse, or { message }.
  async function definitionTarget() {
    const text = editor.text();
    const at = editor.selection().head;
    const target = sqlHoverTarget(text, at, tab.dialect, provider.tables(), (t) => provider.cachedColumns(t));
    const table = await sqlTargetTable(target, provider);
    if (wh) {
      const cat = p.catalog?.key === sqlRefKey(ref) && p.catalog.state === "done" ? p.catalog : null;
      if (!cat) return { message: "List the warehouse's objects first: Explorer › List objects." };
      const object = table ? cat.objects.find((o) => o.schema === table.schema && o.name === table.name)
        : sqlCatalogObject(sqlNameAt(text, at), cat.objects);
      if (object) return { object };
    } else if (table) return { table };
    return { message: target?.kind === "function" ? `${target.name} is built in: hover it to see its forms.` : NOT_AN_OBJECT };
  }
  async function goToDefinition() {
    const found = await definitionTarget();
    if (found.message) { toast(found.message); return; }
    await showInExplorer(found.object || found.table);
  }
  async function peekDefinition() {
    const at = editor.selection().head;
    const found = await definitionTarget();
    if (found.message) { toast(found.message); return; }
    const o = found.object || found.table;
    const title = sqlTableLabel(o);
    const kind = { U: "table", V: "view", P: "procedure", FN: "function" }[o.type] || "table";
    const peek = sqlPeek(editor.view, at);
    const actions = (text) => [
      { label: "Open in a new tab", run: () => openTab(`${o.name} (definition)`, wh ? `${whScriptHeader(ref, "CREATE")}${text}` : text) },
      { label: "Show in Explorer", run: () => showInExplorer(o) },
    ];
    peek.show({ title, kind, text: wh && o.type !== "U" ? `Reading the definition of ${title}...` : "" });
    try {
      const text = !wh ? sqlLakehouseCreate(o, await provider.columns(o))
        : o.type === "U" ? whCreateTable(o, p.catalog.cols[`${o.schema}.${o.name}`] || [])
          : `${await whDefinition(ref, o)}\n`;
      peek.show({ title, kind, text, actions: actions(text) });
    } catch (err) {
      peek.show({ title, kind, error: `Couldn't read the definition of ${title}: ${String(err?.message || err).replace(/^Error: /, "")}`,
        actions: [{ label: "Show in Explorer", run: () => showInExplorer(o) }] });
    }
  }
  async function showInExplorer(table) {
    const row = wh ? await revealWarehouseObject(table) : await revealLakehouseTable(table);
    if (!row) return;
    row.scrollIntoView({ block: "nearest" });
    row.focus();
    row.classList.add("sql-revealed");
    setTimeout(() => row.classList.remove("sql-revealed"), 1600);
  }
  async function revealLakehouseTable(t) {
    if (!sqlPage.explorerOpen && !document.querySelector(".sql-explorer:not([hidden])")) setSqlExplorerOpen(true);
    const name = sqlTableName(t.schema, t.name);
    p.open[name] = true;
    drawTables();
    await provider.columns(t).catch(() => []);
    if (!(state.view === "query" && p.ref === ref)) return null;
    drawTables();
    return [...tablesBox.querySelectorAll(".sql-table-row .tree-row:not(.chev)")].find((b) => b.title === `Query ${name}`) || null;
  }
  async function revealWarehouseObject(t) {
    const cat = p.catalog?.key === sqlRefKey(ref) && p.catalog.state === "done" ? p.catalog : null;
    const o = cat?.objects.find((x) => x.schema === t.schema && x.name === t.name);
    if (!o) { toast("List the warehouse's objects first: Explorer › List objects."); return null; }
    const open = p.whOpen ||= new Set();
    open.delete(`s:${o.schema}`);  // schemas and the Tables group start open: in the set means closed
    if (o.type === "U") open.delete(`g:${o.schema}.U`); else open.add(`g:${o.schema}.${o.type}`);
    open.add(`o:${o.schema}.${o.name}`);
    p.whFilter = "";
    p.whFocus = `o:${o.schema}.${o.name}`;
    if (p.whAside && p.whAside !== "explorer") { p.whAside = "explorer"; renderQuery(); } else whTree.draw();
    return document.querySelector(`.wh-tree [data-tid="${CSS.escape(p.whFocus)}"]`);
  }
  // Parity item 15: the Explorer's Diagram, read only. A warehouse's lines come from its keys (one more
  // catalog query in Fabric) and from names; a lakehouse's from names only, with each table's columns
  // asked for as the Explorer asks.
  function openDiagram() {
    if (wh) {
      const cat = p.catalog;
      const tables = (cat?.objects || []).filter((o) => o.type === "U");
      openSqlDiagram({ kind: "warehouse", name: ref.name, schemas: [...new Set(tables.map((o) => o.schema))],
        tables: async (schema) => tables.filter((o) => o.schema === schema)
          .map((o) => ({ schema: o.schema, name: o.name, columns: cat.cols[`${o.schema}.${o.name}`] || [] })),
        keys: async () => {
          const keys = diagramKeys((await whCatalogQuery(ref, WH_KEYS_SQL)).rows);
          if (p.catalog === cat) cat.pks = keys.pks;  // kept with the catalog, for Compare data's key
          return keys;
        },
        reveal: showInExplorer });
      return;
    }
    openSqlDiagram({ kind: "lakehouse", name: ref.name, schemas: Object.keys(p.tables || {}),
      tables: (schema) => Promise.all((p.tables[schema] || []).slice(0, DIAGRAM_MAX_TABLES)
        .map(async (name) => ({ schema, name, columns: await provider.columns({ schema, name }) })))
        .then((list) => list.concat((p.tables[schema] || []).slice(DIAGRAM_MAX_TABLES).map((name) => ({ schema, name, columns: [] })))),
      reveal: showInExplorer });
  }
  function loadTables() {
    drawTables();
    if (loc) {
      sqlLocalCatalog(ref).then((c) => { if (p.ref === ref) Object.assign(p, { tables: c.tables, cols: c.cols, localIssues: c.issues }); },
        (err) => { if (p.ref === ref) { Object.assign(p, { tables: {}, localIssues: [] }); toast(`Couldn't list the tables: ${friendlyError(err).text}`, true); } })
        .then(() => { if (state.view === "query" && p.ref === ref) { drawTables(); drawBandNote(); if (here()) { editor.refresh(); editor.recheck(); } } });
      return;
    }
    rpc("list_tables", { workspace_id: ref.workspace_id, lakehouse_id: ref.lakehouse_id })
      // A list that lands once another item, or no item after an account change, is open isn't kept.
      .then((t) => { if (p.ref === ref) p.tables = t; })
      .catch((err) => { if (p.ref === ref) { p.tables = {}; toast(`Could not list tables: ${friendlyError(err).text}`, true); } })
      .then(() => { if (state.view === "query" && p.ref === ref) { drawTables(); if (here()) { editor.refresh(); editor.recheck(); } } });
  }

  function drawTables() {
    if (!p.tables) {
      tablesBox.replaceChildren(h("div", { class: "tree-row muted" }, "Loading tables..."));
      return;
    }
    const rows = [];
    if (loc) rows.push(h("div", { class: "tree-row muted sql-local-head" }, ref.folder ? "Tables from the folder" : "Tables you make here"));
    if (loc && !ref.folder && !Object.values(p.tables).some((names) => names.length)) rows.push(h("div", { class: "tree-row muted" }, "None yet. CREATE TABLE makes one."));
    if (!loc && previewShown() && Object.values(p.tables).some((names) => names.length)) {
      rows.push(h("div", { class: "sql-explorer-actions" }, btn("Diagram", "flowchart", openDiagram, "tool outline small",
        { title: "The tables of a schema and how their columns link, guessed from names. Read only." }),
      PREVIEW_FEATURES.sqlCompare ? btn("Compare data", "branchCompare", () => openCompare(), "tool outline small",
        { title: "Compare the rows of two tables or queries on this PC. Read only." }) : null));
    }
    for (const [schema, names] of Object.entries(p.tables)) {
      const qualify = Object.keys(p.tables).length > 1 || schema !== "dbo";
      if (qualify) rows.push(h("div", { class: "tree-row muted", style: "padding-left:6px" }, schema));
      if (!names.length) rows.push(h("div", { class: "tree-row muted", style: "padding-left:28px" }, "No tables"));
      for (const t of names) {
        const name = sqlTableName(schema, t);
        const open = !!p.open[name];
        rows.push(h("div", { class: "sql-table-row" },
          h("button", { class: "tree-row chev", "aria-label": open ? `Hide columns of ${t}` : `Show columns of ${t}`,
            style: `padding-left:${qualify ? 22 : 6}px`, onclick: () => toggleColumns({ schema, name: t }, name) }, chevron(open)),
          h("button", { class: "tree-row", title: `Query ${name}`, onclick: () => queryTable(sqlTableName(schema, t, tab.dialect)),
            // S34: the table's menu (right-click, or the menu key or Shift+F10) has Compare with.
            oncontextmenu: !loc && previewShown() && PREVIEW_FEATURES.sqlCompare ? (e) => {
              e.preventDefault();
              showMenu(e.currentTarget, [{ label: "Compare with…", icon: "branchCompare", action: () => openCompare(sqlTableName(schema, t, tab.dialect)) }]);
            } : null },
            icon("table", 15), h("span", { class: "label" }, t))));
        if (open) {
          if (!p.cols[name]) rows.push(h("div", { class: "tree-row muted", style: "padding-left:52px" }, "Loading..."));
          for (const c of p.cols[name] || []) {
            rows.push(h("button", { class: "tree-row sql-col", title: `Insert ${c.name}`,
              onclick: () => insertAtCursor(sqlQuoteIdent(c.name, tab.dialect)) },
            h("span", { class: "label" }, c.name), h("span", { class: "hint" }, c.type)));
          }
        }
      }
    }
    if (loc) rows.push(...sqlLocalExplorerFoot(ref, p, { refresh: refreshLocal, change: () => sqlLocalChangeFolder(ref) }));
    tablesBox.replaceChildren(...rows);
  }
  // Refresh reads the folder again now (the engine also checks before each query) and lists what it found.
  async function refreshLocal() {
    p.tables = null; drawTables();
    if (ref.folder) await attempt(() => rpc("local_refresh", { project: ref.project }), "Couldn't read the folder again");
    loadTables();
  }

  // WR-1094: on files on this PC, a file the engine read differently or couldn't read, above the results.
  const bandNote = h("div", { class: "sql-local-issues" });
  const drawBandNote = () => bandNote.replaceChildren(...(loc ? sqlLocalIssueNotes(p.localIssues || []) : []));
  const band = h("div", { class: "sql-band" });
  // S14: a tab for each statement of a run with several, and why the run stopped when one failed.
  const rtabs = h("div", { class: "sql-rtabs-row" });
  function drawPartTabs() {
    const m = tab.multi;
    const ex = tab.exec;
    const old = tab.old?.entry;
    rtabs.hidden = !m && !old;
    const oldNote = old ? h("div", { class: "sql-old-note", role: "status" },
      h("span", {}, h("b", {}, `Result from ${timeText(old.at)}, not the latest run.`), " Read from the snapshot on this PC; nothing ran."),
      h("div", { class: "row" }, btn("Back to the latest", null, backToLatest, "tool outline small"),
        old.pinned ? btn("Unpin it", null, () => pinEntry(old, false), "tool outline small") : btn("Pin it", null, () => pinEntry(old, true), "tool outline small"),
        tab.old.latest.exec?.state === "completed" ? btn("Compare with latest", null, () => compareWithLatest(old), "tool outline small",
          { title: "Compare this result's rows with the latest run's, on this PC. Nothing runs." }) : null)) : null;
    if (!m) { rtabs.replaceChildren(...[oldNote].filter(Boolean)); return; }
    const parts = m.units.map((u, i) => ({ u, at: i + 1, label: sqlPartLabel(u, ex, m) }));
    const list = h("div", { class: "sql-rtabs", role: "tablist", "aria-label": "Statement results",
      onkeydown: (e) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
        e.preventDefault();
        const i = parts.findIndex((x) => x.at === m.part);
        const next = e.key === "Home" ? 0 : e.key === "End" ? parts.length - 1
          : (i + (e.key === "ArrowRight" ? 1 : -1) + parts.length) % parts.length;
        selectPart(parts[next].at);
        rtabs.querySelector(".sql-rtab[aria-selected=true]")?.focus();
      } },
    parts.map(({ u, at, label }) => h("button", { role: "tab", class: `sql-rtab ${label.state}${m.part === at ? " on" : ""}`,
      "aria-selected": String(m.part === at), tabindex: m.part === at ? "0" : "-1",
      title: `Line ${u.line}: ${u.text.split("\n")[0].slice(0, 120)}`, onclick: () => selectPart(at) }, label.text)));
    const failed = ex?.failed_statement ? m.units[ex.failed_statement - 1] : null;
    let note = null;
    if (failed && ex.state === "failed") {
      const later = m.units.length - ex.failed_statement;
      const done = ex.parts?.length || 0;
      const first = m.units[0].n;
      const before = !done || /rolled back/.test(ex.error || "") ? "" : m.change
        ? ` ${done === 1 ? "The statement before it" : `The ${done} statements before it`} ran, then the whole change was rolled back, so nothing was kept.`
        : done === 1 ? ` Statement ${first} finished; its result is in its tab.`
          : ` Statements ${first} ${done === 2 ? "and" : "to"} ${m.units[done - 1].n} finished; their results are in their tabs.`;
      // The error's first line here; all of it on the statement's own tab.
      const why = String(ex.error || "").replace(/^Error: /, "").trim().split("\n")[0].replace(/[.!]$/, "");
      note = h("div", { class: "note warn sql-stop-note", role: "alert" },
        h("span", {}, h("b", {}, `Statement ${failed.n} failed${later ? `, so ${later === 1 ? `statement ${failed.n + 1} didn't` : `the ${later} after it didn't`} run` : ""}.`),
          ` ${why}${failed.known ? ` (line ${failed.line})` : ""}.${before}`),
        h("div", { class: "row" },
          failed.known ? btn(`Go to line ${failed.line}`, null, () => goToStatement(failed), "tool outline small") : null,
          btn(`Run from statement ${failed.n}`, null, () => runFrom(failed), "tool outline small",
            { title: "Run this statement and the ones after it again, as a new run. The ones before it don't run again." })));
    }
    rtabs.replaceChildren(...[oldNote, h("div", { class: "sql-rtabs-head" }, list, wh ? null : previewTag()), note].filter(Boolean));
  }
  const grid = h("div", { class: "sql-grid" });
  // The value viewer or a column's statistics, beside the grid (sqlgrid.js).
  const sideBox = h("div", { class: "sql-side-box", hidden: true,
    onkeydown: (e) => { if (e.key === "Escape" && closeSide()) { e.preventDefault(); e.stopPropagation(); grid.querySelector("table")?.focus(); } } });
  const gridRow = h("div", { class: "sql-grid-row" }, grid, sideBox);
  // The band's message for a result: its rows, sort, time and where it ran, the page, and a selection.
  function resultMsg(r) {
    const last = r.offset + r.rows.length;
    let msg = `${sqlGridCount(r, r.columns)} · ${tab.exec.seconds} s ${where}`;
    if (r.total > r.rows.length) msg += ` · rows ${(r.offset + 1).toLocaleString()} to ${last.toLocaleString()}`;
    if (tab.ranParams?.length) msg += ` · with ${sqlParamsText(tab.ranParams)}`;
    const note = sqlGridSelectionNote(tab.grid?.sel);
    return note ? `${msg} · ${note}` : msg;
  }
  function drawResults() {
    drawPartTabs();
    const r = tab.result;
    const ex = tab.exec;
    const busy = tab.running;
    // S14: the chosen statement's own result, or none when it failed or didn't run.
    const m = tab.multi;
    const partDone = !!(m?.part && ex?.parts?.some((x) => x.statement === m.part));
    const st = busy && !ex ? "queued" : ex?.state;
    const pill = st ? (plat && ex?.error_kind === "permission" ? ["bad", "Not sent"] : SQL_STATE[st]) : ["", "Not run"];
    let msg = "Press Run to see results";
    if (st === "queued" && !ex) msg = wh || plat ? "Starting..." : "Starting on this PC...";
    else if (st === "queued" && plat) msg = `Waiting to start on ${ref.name}, or another query is still running`;
    else if (st === "queued" && wh) msg = "Waiting to start: finding the warehouse's SQL connection in Fabric, or another query is still running";
    else if (st === "queued") msg = "Waiting for another query to finish (Settings > Advanced > SQL queries sets how many run at once)";
    else if (st === "completed" && !r && busy) msg = "Reading the first page...";
    else if (st === "running" || st === "cancelling") {
      msg = `${ex.seconds} s ${where}${m && ex.statement ? ` · statement ${ex.statement} of ${m.units.length}` : ""}` +
        `${ex.rows ? ` · ${ex.rows.toLocaleString()} rows so far` : ""}`;
    } else if (r) {
      msg = resultMsg(r);
    }
    const copyItem = (format, label) => h("button", { role: "menuitem",
      onclick: (e) => { e.target.closest("details").open = false; copyRows(format); } }, label);
    const copyMenu = h("details", { class: "sql-copy" },
      h("summary", { class: `tool small${!r ? " disabled" : ""}`, "aria-disabled": String(!r), title: "Copy the rows on this page",
        onclick: (e) => { if (!r) e.preventDefault(); } }, "Copy ▾"),
      h("div", { class: "sql-export-menu", role: "menu" },
        copyItem("tsv", "Rows with headers"), copyItem("csv", "CSV"), copyItem("json", "JSON"), copyItem("insert", "INSERT statements")));
    const x = tab.exporting;
    const exportMenu = h("details", { class: "sql-export" },
      h("summary", { class: `tool small${!r || x ? " disabled" : ""}`, "aria-disabled": String(!r || !!x),
        onclick: (e) => { if (!r || x) e.preventDefault(); } }, "Export ▾"),
      h("div", { class: "sql-export-menu", role: "menu" },
        h("button", { role: "menuitem", onclick: (e) => { e.target.closest("details").open = false; exportResult("csv"); } }, "CSV"),
        h("button", { role: "menuitem", title: "Each value exactly as it is. A spreadsheet runs a cell that starts with =, +, - or @ as a formula.",
          onclick: (e) => { e.target.closest("details").open = false; exportResult("csv", true); } }, "CSV, Keep raw values"),
        h("button", { role: "menuitem", onclick: (e) => { e.target.closest("details").open = false; exportResult("parquet"); } }, "Parquet"),
        h("button", { role: "menuitem", onclick: (e) => { e.target.closest("details").open = false; exportResult("xlsx"); } }, "Excel"),
        h("button", { role: "menuitem", onclick: (e) => { e.target.closest("details").open = false; exportResult("json"); } }, "JSON")));
    // Messages and Chart are Preview: on the Warehouse page the whole page already is, so they carry no
    // tag of their own there; elsewhere they carry one and go when preview features are hidden.
    // On a lakehouse, Plan and Profile are DuckDB's (S39, S40), Preview like Messages and Chart.
    const localExplainOn = !wh && !plat && !loc && previewShown() && runsHere();
    const extra = [...(wh || previewShown() ? ["messages", "chart"] : []), ...(wh || localExplainOn ? ["plan"] : []),
      ...(localExplainOn || (plat && previewShown()) ? ["profile"] : []), ...(previewShown() && PREVIEW_FEATURES.sqlHistory ? ["history"] : [])];
    const view = extra.includes(tab.view) ? tab.view : "results";
    // S35 (WR-1371): Edit rows, for a finished query's own result (not a statement of several).
    const editRowsOn = previewShown() && PREVIEW_FEATURES.sqlGridEdit && view === "results" && !m && ex?.state === "completed";
    const editing = editRowsOn && tab.edit?.on && tab.edit.run === ex?.id && tab.edit.check?.editable;
    const viewTab = (id, label) => {
      const b = h("button", { role: "tab", class: `sql-view${view === id ? " on" : ""}`, "aria-selected": String(view === id),
        onclick: () => { tab.view = id; drawResults(); } }, label);
      return id === "results" || wh ? b : preview("sqlResultViews", b);
    };
    band.replaceChildren(...[h("div", { class: "sql-views", role: "tablist", "aria-label": "Result views" },
      viewTab("results", "Results"), extra.length ? viewTab("messages", "Messages") : null, extra.length ? viewTab("chart", "Chart") : null,
      extra.includes("plan") ? viewTab("plan", "Plan") : null, extra.includes("profile") ? viewTab("profile", "Profile") : null,
      extra.includes("history") ? viewTab("history", "History") : null),
      h("span", { class: `sql-pill ${pill[0]}` }, pill[1]), h("span", { class: "muted-text sql-run-msg" }, tab.error ? "" : msg),
      ex && (st === "running" || st === "queued") ? btn("Stop", "stop", stop, "tool small", { title: "Stop this query. Only its own process ends.", "data-run-cancel": "" }) : null,
      tab.ranNotice && r && !busy ? h("span", { class: "sql-local-note", role: "note" }, tab.ranNotice) : null,
      h("span", { class: "spacer" }),
      x ? h("span", { class: "muted-text sql-export-progress", role: "status" },
        `Exporting ${EXPORT_NAME[x.format] || x.format}: ${x.rows.toLocaleString()} of ${x.total.toLocaleString()} rows`) : null,
      x ? btn("Cancel", null, () => rpc("sql_export_cancel", { export: x.id }).catch(() => {}), "tool small") : null,
      r && (r.has_previous || r.has_next) ? btn("‹ Previous", null, () => goPage(r.offset - r.limit), "tool small",
        { disabled: !r.has_previous || tab.paging, "aria-label": "Previous page" }) : null,
      r && (r.has_previous || r.has_next) ? btn("Next ›", null, () => goPage(r.offset + r.limit), "tool small",
        { disabled: !r.has_next || tab.paging, "aria-label": "Next page" }) : null,
      r && r.columns.length ? btn("Filter", null, toggleFilter, `tool small${tab.grid?.filterOn ? " toggled" : ""}`,
        { "aria-pressed": String(!!tab.grid?.filterOn),
          title: "A filter box under each column. Filters and sort apply to every row of the result on this PC; nothing runs again." }) : null,
      r && r.columns.length ? btn("Columns...", null, columnsDialog, "tool small",
        { title: "Show, hide and reorder the grid's columns" }) : null,
      editRowsOn && r && r.columns.length && !busy ? sqlEditButton(tab, ref, { redraw: drawResults, start: startEditRows, stop: stopEditRows }) : null,
      copyMenu,
      exportMenu,
      h("span", { class: "sql-sep", "aria-hidden": "true" }),
      btn(p.pane === "max" ? "Restore" : "Maximize", null, () => setPane(p.pane === "max" ? null : "max"), "tool small sql-pane-max",
        { title: p.pane === "max" ? "Show the editor again" : "Give the results the whole page, hiding the editor" }),
      btn(p.pane === "hidden" ? "Show results" : "Hide results", null, togglePane, "tool small sql-pane-hide",
        { "aria-keyshortcuts": "Control+R",
          title: p.pane === "hidden" ? "Show the results pane (Ctrl+R)" : "Hide the results pane and give the editor the room (Ctrl+R)" })].filter(Boolean));
    applyPane();
    drawSide(view === "results" && !tab.error && !!r?.columns.length);
    if (view === "history") {
      grid.replaceChildren(historyView());
    } else if (view === "plan" && !wh) {
      grid.replaceChildren(sqlLocalPlanView(tab.localPlan, { busy: tab.planning, ask: () => localExplain("plan") }));
    } else if (view === "profile" && plat) {
      grid.replaceChildren(sqlPlatformProfileView(tab, ex));  // PB-152: read from the warehouse when the tab opens
    } else if (view === "profile") {
      grid.replaceChildren(renderQueryProfile({ qprofile: tab.localProfile ||= { data: null, busy: false, error: null, gone: false },
        fetch: () => localExplain("profile") }));
    } else if (view === "plan") {
      grid.replaceChildren(tab.planning ? h("p", { class: "muted-text", style: "padding:12px 16px" }, "Asking Fabric for the estimated plan...")
        : sqlPlanView(tab.plan));
    } else if (view === "messages") {
      grid.replaceChildren(sqlMessages(ex, tab, wh ? `${ref.name}${ref.workspace_name ? ` (${ref.workspace_name})` : ""} · in Fabric`
        : plat ? `${ref.name} (${ref.where}) · in ${P.name}` : `${ref.name} · on this PC`));
    } else if (view === "chart") {
      grid.replaceChildren(r && r.columns.length && (ex?.state === "completed" || partDone)
        ? sqlChartView(tab.chart ||= {}, () => sqlChartRows(ex.id, m?.part))
        : h("p", { class: "muted-text", style: "padding:12px 16px" }, "Run a query to chart its result. The chart reads the rows already on this PC; nothing runs again."));
    } else if (m && m.part && !partDone && !busy && ex?.failed_statement === m.part && view === "results") {
      grid.replaceChildren(h("div", { class: "output error" }, h("pre", {}, String(ex.error || "").replace(/^Error: /, ""))));
    } else if (m && m.part && !partDone && !busy && ex) {
      // A statement with no result: one that never ran.
      grid.replaceChildren(h("p", { class: "muted-text", style: "padding:12px 16px" },
        ex.failed_statement ? `This statement didn't run, because statement ${m.units[ex.failed_statement - 1].n} failed first.`
          : ex.state === "completed" ? "This statement ran and returned no rows." : `This statement didn't run: the run ${SQL_STATE[ex.state]?.[1].toLowerCase() || ex.state}.`));
    } else if (tab.error && tab.errorRetry) {
      // The engine call itself failed (UX-011): a sentence, Retry and the raw text under Details.
      grid.replaceChildren(h("div", { class: "output error" }, errorPanel(tab.error, { retry: tab.errorRetry })));
    } else if (tab.error && plat && ex?.error_kind === "permission") {
      // Not sent (WR-1091): a sentence to read, not an engine's error text.
      grid.replaceChildren(h("div", { class: "output error" }, h("p", { class: "sql-not-sent" }, tab.error)));
    } else if (tab.error && !partDone) {
      // The query's own error ("Binder Error: ..."), or why it stopped, is what the person needs to read.
      grid.replaceChildren(h("div", { class: "output error" }, h("pre", {}, tab.error.replace(/^Error: /, ""))));
    } else if (r && r.columns.length && editing) {
      grid.replaceChildren(...sqlEditView({ tab, ref, r, redraw: drawResults, openTab: (name, text) => openTab(name, text),
        rerun: () => run(tab.ranSql || undefined),
        historyAdd: (entry) => { sqlHistoryAdd(ref, entry); if (p.whAside === "history") p.whRedraw?.(); } }));
    } else if (r && r.columns.length) {
      // A redraw replaces the filter boxes: the one being typed in keeps its text (typed while a page was
      // loading, and not applied yet: its filter is still waiting, sqlgrid.js), focus and caret.
      const typing = document.activeElement?.matches?.(".sql-grid .sql-filter") ? document.activeElement : null;
      const at = typing && { column: typing.dataset.column, value: typing.value, start: typing.selectionStart, end: typing.selectionEnd };
      grid.replaceChildren(...sqlResultGrid(r, sqlGridState(tab), { sort: gridSort, filter: gridFilter,
        select: noteSelection, copy: copySelection, open: openValue, menu: cellMenu, close: closeSide }));
      const box = at && grid.querySelector(`.sql-filter[data-column="${at.column}"]`);
      if (box) { box.value = at.value; box.focus(); box.setSelectionRange(at.start, at.end); }
    } else {
      grid.replaceChildren(h("p", { class: "muted-text", style: "padding:12px 16px" },
        r ? "The query ran and returned no columns."
          : wh ? "Write T-SQL as you would in Fabric's editor. It runs as you, with your permissions on the warehouse."
            : plat ? `Write ${P.dialect} as you would in ${P.name}. KratosForge sends only queries that read, and ${P.rights} decide${ref.kind === "snowflake" ? "s" : ""} what the warehouse allows.`
            : "Tables are named as in Fabric, so SELECT * FROM sales works here too."));
    }
  }
  sqlPage.redraw = () => { if (here()) drawResults(); };
  // S35: the first time on a table, Edit rows asks which columns pick out one row.
  async function startEditRows() {
    const e = sqlEditState(tab);
    if (!e.check?.editable) return;
    if (!e.keys) {  // the keys picked on this table before, while they're still columns of the result
      const can = e.check.columns.filter((c) => c.key).map((c) => c.name);
      const kept = (sqlEditKeysRead(ref, e.check.table) || []).filter((k) => can.includes(k));
      if (kept.length) e.keys = kept;
    }
    if (!e.keys) {
      const keys = await sqlEditPickKeys(ref, e.check);
      if (!keys) return;
      e.keys = keys;
    }
    e.on = true;
    e.result = null;
    drawResults();
    // After the key dialog has closed and handed focus back: then into the grid's first cell.
    setTimeout(() => grid.querySelector(".sql-edit-grid td[tabindex='0']")?.focus(), 80);
    announce(`Edit rows on. ${sqlEditSummary(e)}.`);
  }
  function stopEditRows() {
    const e = sqlEditState(tab);
    e.on = false;
    e.editing = null;
    drawResults();
    setTimeout(() => grid.closest(".sql-card")?.querySelector(".sql-edit-btn button")?.focus());
  }
  // The results pane: as it is, maximized (the editor hidden) or hidden (the editor gets the room), as
  // SSMS's Ctrl+R. Kept for the page's tabs until the page is left; a run shows hidden results again.
  function applyPane() {
    const card = grid.closest(".sql-card");
    card?.classList.toggle("sql-pane-max", p.pane === "max");
    card?.classList.toggle("sql-pane-hidden", p.pane === "hidden");
  }
  function setPane(pane) {
    p.pane = pane || null;
    drawResults();
    if (p.pane !== "max") editor.focus();
  }
  const togglePane = () => setPane(p.pane === "hidden" ? null : "hidden");
  p.togglePane = () => { if (here()) togglePane(); };

  const nextTabName = () => {
    let n = p.tabs.length + 1;
    while (p.tabs.some((t) => t.name === `Query ${n}`)) n++;
    return `Query ${n}`;
  };
  const closeTab = (i) => {
    for (const e of p.tabs[i].history || []) if (e.pinned) rpc("sql_pin", { execution: e.id, pinned: false }).catch(() => {});  // its results can go now
    p.tabs.splice(i, 1);
    p.active = Math.min(p.active, p.tabs.length - 1);
    saveQueryTabs();
    renderQuery();
  };
  const addTab = () => { p.whCompareShown = p.whMonitorShown = false; p.tabs.push({ name: nextTabName(), sql: wh ? WAREHOUSE_HINT : plat ? sqlPlatformHint(ref) : QUERY_HINT, dialect: tab.dialect }); p.active = p.tabs.length - 1; saveQueryTabs(); renderQuery(); };
  // WH-12: the compare view, when one was made for this warehouse, has a tab of its own.
  const compare = wh && p.whCompare?.key === sqlRefKey(ref) ? p.whCompare : null;
  const compareOn = !!(compare && p.whCompareShown);
  // WH-19: the Monitoring tab, once opened for this warehouse.
  const monitor = wh && p.whMonitor?.key === sqlRefKey(ref) ? p.whMonitor : null;
  const monitorOn = !!(monitor && p.whMonitorShown);
  // A tablist holds only tabs (#905): each wrapper is presentational, and its × is for the mouse; with the
  // keyboard, Delete on the tab closes it and F2 renames it (as double-click). New query sits beside the list, not in it.
  // Delete and × ask first when the query has SQL of its own (keyClose); after Delete, focus goes to the tab now selected.
  const sqlTab = (cls, on, label, iconName, select, close, extra = {}, keyClose = close, mark = null) => h("div", { class: `sql-tab${cls}${on ? " on" : ""}`, role: "none" },
    h("button", { class: "name", role: "tab", "aria-selected": String(on), onclick: select,
      ...(close || extra.rename ? { "aria-keyshortcuts": [close ? "Delete" : null, extra.rename ? "F2" : null].filter(Boolean).join(" "), onkeydown: async (e) => {
        // F2 renames the query, as double-click does, for the keyboard.
        if (e.key === "F2" && extra.rename && !e.shiftKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); extra.rename(); return; }
        if (e.key !== "Delete" || !close) return;
        e.preventDefault();
        if (await keyClose() === false) return;
        document.querySelector(".sql-tabs [aria-selected=true]")?.focus();
      } } : {}),
      ...(extra.rename ? { ondblclick: extra.rename } : {}), ...(({ rename, ...rest }) => rest)(extra) }, icon(iconName, 14), label, mark),
    close ? h("button", { class: "close", "aria-hidden": "true", tabindex: "-1", title: `Close ${label} (Delete)`, onclick: () => keyClose() }, "×") : null);
  p.dirtyDots = p.tabs.filter((t) => t.disk).map((t) => [t, h("span", { class: "sql-dirty", title: "Not saved to the file", "aria-label": "not saved", hidden: !sqlDiskDirty(t) })]);
  const dotFor = (t) => p.dirtyDots.find(([x]) => x === t)?.[1] || null;
  const tabs = h("div", { class: "sql-tabbar" },
    h("div", { class: "sql-tabs", role: "tablist", "aria-label": "Queries" },
      p.tabs.map((t, i) => sqlTab("", i === p.active && !compareOn && !monitorOn, t.name, "code",
        () => { p.active = i; p.whCompareShown = p.whMonitorShown = false; renderQuery(); },
        p.tabs.length > 1 ? () => closeTab(i) : null,
        { rename: async () => {
          const name = await askText("Rename query", "Name", t.name, "Rename");
          if (name) { t.name = name; saveQueryTabs(); renderQuery(); }
          document.querySelector(".sql-tabs [aria-selected=true]")?.focus();
        } },
        async () => {
          if (t.disk) {
            if (sqlDiskDirty(t) && !(await askSaveDisk(i))) return false;
            closeTab(i);
            return;
          }
          const sql = (t.sql || "").trim();
          if (sql && sql !== QUERY_HINT.trim() && sql !== WAREHOUSE_HINT.trim() && !(plat && sql === sqlPlatformHint(ref).trim())
            && !(await confirmDialog(`Close ${t.name}?`, "Its SQL is discarded. It isn't saved anywhere else.", "Close query", { danger: true }))) return false;
          closeTab(i);
        }, dotFor(t))),
      compare ? sqlTab(" wh-cmp-tab", compareOn, "Compare", "branchCompare",
        () => { p.whCompareShown = true; p.whMonitorShown = false; renderQuery(); },
        () => { p.whCompare = null; p.whCompareShown = false; renderQuery(); }) : null,
      monitor ? sqlTab(" wh-mon-tab", monitorOn, "Monitoring", "monitor",
        () => { p.whMonitorShown = true; p.whCompareShown = false; renderQuery(); },
        () => { p.whMonitor = null; p.whMonitorShown = false; renderQuery(); }) : null),
    h("button", { class: "sql-tab add", "aria-label": "New query", onclick: addTab }, "+"));

  const dialectPick = h("select", { class: "sql-dialect", "aria-label": "SQL dialect",
    title: "The SQL you are writing and the engine it's checked against. It sets highlighting, suggestions, formatting and the compatibility check; only Spark SQL and DuckDB run on this PC.",
    onchange: (e) => { tab.dialect = sqlDialect(e.target.value); saveQueryTabs(); editor.setDialect(tab.dialect); drawActions(); drawCompat(); } },
  // Files on this PC (WR-1094) run DuckDB SQL or Spark SQL only, so only those two are offered there.
  Object.entries(SQL_DIALECTS).filter(([id]) => !loc || ["duckdb", "spark"].includes(id))
    .map(([id, d]) => h("option", { value: id, selected: id === tab.dialect }, d.label)));
  const actions = h("div", { class: "sql-actions" });
  // The compatibility check as a chip beside Format SQL (Cleaner KratosForge): the counts at a glance.
  // Its panel beside the editor opens when the chip is pressed, or by itself when the check finds an
  // error or a warning; closing it holds until the findings change.
  // Compatibility and Best practices share the panel; each chip opens it on its own tab, or closes it.
  const showPane = (pane) => {
    const open = compatOpen() && (tab.sqlPane || "compat") === pane;
    tab.sqlPane = pane;
    tab.compatShown = { open: !open, sig: compatSig() };
    drawCompat();
  };
  const compatChip = h("button", { class: "sql-compat-chip", "aria-controls": "sql-compat", title: "Compatibility: open or close the check's findings",
    onclick: () => showPane("compat") });
  const practicesChip = h("button", { class: "sql-practices-chip", "aria-controls": "sql-compat", "data-practices": true,
    title: "Best practices: what may be slow or fragile even when it runs. Read on this PC; nothing runs.",
    onclick: () => showPane("practices") });
  // The findings to show (learn.js): dismissed ones leave the list and the counts; a rule a policy names stays.
  function practiceSplit(r) {
    const ctx = { subject: "sql", where: tab.file ? `${tab.file.place}/${tab.file.name}` : `${ref?.lakehouse_id || ref?.name || ""}/${tab.name}`, required: (id) => !!r?.settings?.[id]?.enabled, redraw: () => drawCompat(), fix: fixActions };
    const { shown, hidden } = learnSplitFindings(r?.findings, ctx.where, ctx.required);
    const counts = Object.fromEntries(["Error", "Warning", "Info"].map((s) => [s, shown.filter((f) => f.severity === s).length]));
    return { ctx, shown, hidden, counts };
  }
  // Try the fix (learn.js, GD-02). Apply is one edit in the editor, undone with Ctrl+Z. Compare runs
  // the statement as written and as fixed on the warehouse or SQL analytics endpoint, one after the
  // other, after a confirm each time: both only read, and both use capacity. A lakehouse tab's T-SQL
  // doesn't run on this PC, so it has no Compare.
  const fixActions = {
    where: "in Fabric",
    apply(f) {
      const text = editor.text();
      if (text !== tab.compatText) { toast("The SQL changed since this check. The findings update in a moment."); return false; }
      editor.view.dispatch({ changes: { from: sqlUtf16Offset(text, f.fix.start), to: sqlUtf16Offset(text, f.fix.end), insert: f.fix.text } });
      editor.view.focus();
      toast(`Applied the fix for ${f.rule_id}. Ctrl+Z undoes it.`);
      return true;
    },
    canCompare: (f) => wh && !!f.fix.compare,
    whyNoCompare: (f) => (!wh ? "Compare runs on a warehouse or SQL analytics endpoint's page; T-SQL doesn't run on this PC."
      : "Compare needs a statement that only reads, such as a SELECT or a view's query."),
    async compare(f) {
      const text = editor.text();
      if (text !== tab.compatText) throw new Error("The SQL changed since this check. Try the fix again once the findings update.");
      const ok = await confirmDialog(`Run both versions in Fabric on ${ref.name}?`,
        `Compare runs the query as written, then as fixed, on the ${ref.kind === "endpoint" ? "SQL analytics endpoint" : "warehouse"}. ` +
        "Both only read, and both use capacity. Nothing in the editor changes until you Apply.", "Run both");
      if (!ok) return null;
      const job = fixActions.job = { id: null, stopped: false };
      // Stop, or leaving this tab, ends the run in Fabric (both use capacity) and polls no more.
      const one = async (query) => {
        let st = await rpc("sql_start", { query, target: "warehouse", dialect: "tsql",
          warehouse_ref: { workspace_id: ref.workspace_id, item_id: ref.item_id, kind: ref.kind } });
        job.id = st.id;
        let wait = 150;
        while (["queued", "running", "cancelling"].includes(st.state)) {
          if (!job.stopped && !here()) fixActions.stop();
          if (job.stopped) { rpc("sql_cancel", { execution: st.id }).catch(() => {}); return null; }
          await new Promise((r) => setTimeout(r, wait));
          wait = Math.min(1000, wait * 1.5);
          st = await rpc("sql_status", { execution: st.id });
        }
        if (job.stopped) return null;
        if (st.state !== "completed") throw new Error(st.error || `The query ${SQL_STATE[st.state]?.[1].toLowerCase() || st.state}.`);
        return st;
      };
      try {
        const before = await one(f.fix.compare.before);
        const after = before && await one(f.fix.compare.after);
        return after ? await rpc("learn_fix_compare", { before: before.id, after: after.id }) : null;
      } finally {
        if (fixActions.job === job) fixActions.job = null;
      }
    },
    stop() {
      const job = fixActions.job;
      if (!job || job.stopped) return;
      job.stopped = true;
      if (job.id) rpc("sql_cancel", { execution: job.id }).catch(() => {});
    },
    job: null,
  };
  function drawPracticesChip() {
    const r = tab.practices;
    practicesChip.hidden = !SQL_PRACTICE_TARGETS.includes(tab.dialect) || !previewShown();  // Preview: hidden with the previews
    const { shown, counts } = practiceSplit(r);
    const worst = counts.Error ? "error" : counts.Warning ? "warning" : "";
    practicesChip.className = `sql-practices-chip${worst ? ` ${worst}` : ""}`;
    practicesChip.setAttribute("aria-expanded", String(compatOpen() && tab.sqlPane === "practices"));
    practicesChip.replaceChildren(r?.failed ? "Best practices: check failed" : sqlPracticeLabel({ findings: shown }), icon("chevronDown", 14));
  }
  // The engine's outcome decides the chip, so SQL it couldn't verify or didn't check never reads as clean.
  const compatStatus = () => {
    const r = tab.compat;
    if (!r || r.failed) return "";
    if (r.outcome?.status) return r.outcome.status;
    return r.counts.error ? "known_problems" : r.counts.warning ? "review" : "no_known_problems";
  };
  const compatSig = () => (tab.compat?.counts ? `${compatStatus()}/${tab.compat.counts.error}/${tab.compat.counts.warning}`
    : tab.compat?.failed ? "failed" : "");
  const compatOpen = () => {
    if (tab.compatShown && tab.compatShown.sig === compatSig()) return tab.compatShown.open;
    return !!(tab.compatLong || tab.compat?.failed || ["known_problems", "review", "unverified"].includes(compatStatus()));
  };
  function drawCompatChip() {
    const r = tab.compat;
    const c = r?.counts;
    const n = (k, one, many) => `${c[k].toLocaleString()} ${c[k] === 1 ? one : many}`;
    const status = compatStatus();
    const [cls, text] = tab.compatLong ? ["", "Check SQL"] : !r ? ["", "Compatibility"] : r.failed ? ["error", "Check failed"]
      : status === "known_problems" ? ["error", [n("error", "error", "errors"), c.warning ? n("warning", "warning", "warnings") : ""].filter(Boolean).join(", ")]
        : status === "review" ? ["warning", n("warning", "warning", "warnings")]
          : status === "unverified" ? ["unverified", "Not verified"]
            : status === "not_checked" ? ["", editor.text().trim() ? "Not checked" : "Compatibility"]
              : ["ok", "No known problems"];
    compatChip.className = `sql-compat-chip${cls ? ` ${cls}` : ""}`;
    compatChip.setAttribute("aria-expanded", String(compatOpen()));
    compatChip.replaceChildren(text, icon("chevronDown", 14));
  }
  // WH-09: Fabric's estimated plan for the query (or the selection), without running it. It has a
  // run of its own, so the tab's results stay as they were.
  // S39, S40: DuckDB's plan for the query (or the selection) on this PC, without running it, or its profile,
  // which runs it again under the profiler. One query that reads; its JSON answer comes back as one row.
  async function localExplain(mode, query = editor.chosen()) {
    if (!query.trim()) throw new Error("Write a query first, or select one.");
    if (mode === "plan") { tab.planning = true; drawResults(); }
    try {
      let status = await rpc("sql_start", { query, lakehouse_ref: ref, dialect: tab.dialect, [mode === "plan" ? "estimated_plan" : "profile"]: true });
      for (let wait = 150; ["queued", "running", "cancelling"].includes(status.state); wait = Math.min(1000, wait * 1.5)) {
        await new Promise((r) => setTimeout(r, wait));
        status = await rpc("sql_status", { execution: status.id });
      }
      if (status.state !== "completed") throw new Error(status.error || `The ${mode} ${status.state.replace("_", " ")}.`);
      const page = await rpc("sql_page", { execution: status.id, offset: 0 });
      const data = JSON.parse(String(page.rows?.[0]?.[0] ?? "{}"));
      if (mode === "plan") tab.localPlan = { ...data, at: new Date() };
      return data;
    } catch (err) {
      if (mode !== "plan") throw err;
      tab.localPlan = { error: String(err).replace(/^Error: /, "") };
      return null;
    } finally {
      if (mode === "plan") { tab.planning = false; sqlPage.redraw?.(); }
    }
  }
  async function estimatedPlan(query = editor.chosen()) {
    if (!query.trim() || tab.planning) return;
    if (!(await warehouseRunOk(ref))) return;
    Object.assign(tab, { planning: true, plan: null, view: "plan" });
    drawResults();
    try {
      let status = await rpc("sql_start", { query, target: "warehouse", dialect: "tsql",
        warehouse_ref: { workspace_id: ref.workspace_id, item_id: ref.item_id, kind: ref.kind }, estimated_plan: true });
      let wait = 150;
      while (["queued", "running", "cancelling"].includes(status.state)) {
        await new Promise((r) => setTimeout(r, wait));
        wait = Math.min(1000, wait * 1.5);
        status = await rpc("sql_status", { execution: status.id });
      }
      if (status.state !== "completed") tab.plan = { error: status.error || `The estimated plan ${status.state}.` };
      else {
        const page = await rpc("sql_page", { execution: status.id, offset: 0 });
        tab.plan = { xml: String(page.rows?.[0]?.[0] ?? ""), at: new Date() };
      }
    } catch (err) {
      tab.plan = { error: String(err) };
    } finally {
      tab.planning = false;
      sqlPage.redraw?.();
    }
  }
  function drawActions() {
    if (plat) {
      const lh = sqlPage.fabricRef && !isWarehouseRef(sqlPage.fabricRef) ? sqlPage.fabricRef : null;
      actions.replaceChildren(...[sqlRunsOnPicker(ref), h("span", { class: "sql-target-note" }, P.dialect),
        h("span", { class: "pill-s warn", title: "KratosForge sends only queries that read here." }, "Reads only"),
        btn("Run", "play", () => run(), "tool primary", { title: "Run the selected text, or the whole query when nothing is selected (F5 or Ctrl+Enter).", "aria-keyshortcuts": "F5 Control+Enter Control+Shift+Enter" }),
        h("span", { class: "muted-text" }, "F5 or Ctrl+Enter runs it, or select text to run just that"),
        h("span", { class: "sql-sep", "aria-hidden": "true" }),
        btn("Format SQL", null, formatSql, "tool outline", { title: "Format the selection, or the whole query (Shift+Alt+F)" }),
        h("span", { class: "spacer" }),
        ref.kind === "databricks" && lh ? btn("Check it on this PC", null, checkOnThisPc, "tool outline",
          { title: `Open this SQL as Spark SQL on ${lh.name}, run by DuckDB over tables already on this PC. Nothing is copied down.` }) : null]
        .filter(Boolean));
      return;
    }
    if (wh) {
      actions.replaceChildren(btn("Run", "play", () => run(), "tool primary", { title: "Run the selected text, or the whole query when nothing is selected (F5 or Ctrl+Enter). Ctrl+Shift+Enter runs only the statement at the cursor.", "aria-keyshortcuts": "F5 Control+Enter Control+Shift+Enter" }),
        btn("Estimated plan", "flowchart", () => estimatedPlan(), "tool outline",
          { title: "How Fabric would run the query (or the selection), without running it. Uses a little capacity." }),
        h("span", { class: "muted-text" }, "F5 or Ctrl+Enter runs it, or select text to run just that"),
        h("span", { class: "sql-sep", "aria-hidden": "true" }),
        h("span", { class: "sql-target-note" }, SQL_DIALECTS[tab.dialect].label),
        btn("Format SQL", null, formatSql, "tool outline", { title: "Format the selection, or the whole query (Shift+Alt+F)" }),
        compatChip, practicesChip, paramChip);
      return;
    }
    const local = runsHere();
    actions.replaceChildren(btn("Run", "play", () => run(), "tool primary", { disabled: !local, title: "Run the selected text, or the whole query when nothing is selected (F5 or Ctrl+Enter). Ctrl+Shift+Enter runs only the statement at the cursor.", "aria-keyshortcuts": "F5 Control+Enter Control+Shift+Enter" }),
      h("span", { class: "muted-text" }, local ? "F5 or Ctrl+Enter runs it, or select text to run just that"
        : `${SQL_DIALECTS[tab.dialect].short} is formatted here, not run`),
      h("span", { class: "sql-sep", "aria-hidden": "true" }),
      dialectPick,
      btn("Format SQL", null, formatSql, "tool outline", { title: "Format the selection, or the whole query (Shift+Alt+F)" }),
      compatChip, practicesChip, paramChip,
      h("span", { class: "spacer" }),
      ...(loc ? [] : [btn("Save as table", "save", saveAsTable, "tool outline", { disabled: !local }),
        btn("Open in notebook", "notebook", openInNotebook, "tool outline", { disabled: tab.dialect !== "spark" })]));
  }
  drawActions();
  drawParamChip();

  // The Compatibility panel beside the editor: the last check's outcome and findings, newest SQL first.
  const compat = h("aside", { class: "sql-compat", id: "sql-compat", "aria-label": "Compatibility" });
  const compatBody = h("div", { class: "sql-compat-body" });
  compat.append(compatBody);
  async function exportCompat() {
    const out = await attempt(() => rpc("sql_compat_export", { query: editor.text(), target: tab.dialect, name: tab.name }),
      "Could not export the report");
    if (out) toast(`Saved the compatibility report to ${out.path}`);
  }
  function drawCompat() {
    compat.hidden = !compatOpen();
    drawCompatChip();
    drawPracticesChip();
    if (practicesChip.hidden) tab.sqlPane = "compat";
    if (tab.sqlPane === "practices") { drawPractices(); return; }
    const r = tab.compat;
    const label = SQL_DIALECTS[tab.dialect].label;
    const head = h("div", { class: "sql-compat-head" }, h("b", {}, "Compatibility"), previewShown() ? previewTag() : null,
      btn("Export JSON", null, exportCompat, "tool outline small", { disabled: !r || !!r.failed || !editor.text().trim(),
        title: "Save this report, with the SQL it checked, as a JSON file in Downloads" }));
    if (tab.compatLong) {
      compatBody.replaceChildren(head, h("p", { class: "muted-text" },
        `This query is long (${editor.text().length.toLocaleString()} characters), so it's checked when you ask.`),
      btn("Check now", null, () => { tab.checkLong = true; editor.recheck(); }, "tool outline small"));
      return;
    }
    if (!r) {
      compatBody.replaceChildren(head, h("p", { class: "muted-text" },
        `Write SQL to check it against ${label}. Nothing runs and nothing is sent to Fabric.`));
      return;
    }
    if (r.failed) {
      compatBody.replaceChildren(head, h("p", { class: "output error" }, `Could not check the SQL: ${r.failed}`));
      return;
    }
    const c = r.counts;
    const chip = (n, one, many, cls) => h("span", { class: `sql-chip ${cls}` }, `${n.toLocaleString()} ${n === 1 ? one : many}`);
    const list = r.diagnostics.map((d) => h("button", { class: `sql-finding ${d.severity}`,
      title: `${d.message} ${d.action}`,
      onclick: () => {
        const text = editor.text();
        if (text === tab.compatText) editor.reveal(sqlUtf16Offset(text, d.from), sqlUtf16Offset(text, d.to));
        tab.compatPicked = d;
        drawCompat();
      } },
    h("b", {}, SQL_SEVERITY_LABEL[d.severity]), ` · Ln ${d.line} · ${d.title}`));
    const picked = tab.compatPicked && r.diagnostics.includes(tab.compatPicked) ? tab.compatPicked : null;
    compatBody.replaceChildren(...[head,
      h("div", { class: "muted-text" }, `${label} · rules ${r.rule_version} · ${r.statements.toLocaleString()} statement${r.statements === 1 ? "" : "s"}`),
      h("div", { class: "sql-chips" }, chip(c.error, "error", "errors", "error"), chip(c.warning, "warning", "warnings", "warning"),
        chip(c.information, "note", "notes", "information"), chip(c.unverified, "unverified", "unverified", "unverified")),
      h("div", { class: `sql-outcome ${r.outcome.status}`, role: "status" }, r.outcome.text),
      picked ? h("div", { class: "sql-finding-detail" },
        h("b", {}, `${picked.rule} · ${picked.title}`), h("div", {}, picked.message), h("div", {}, picked.action),
        h("div", { class: "muted-text" }, `Confidence: ${picked.confidence} · `,
          h("a", { href: "#", onclick: (e) => { e.preventDefault(); attempt(() => invoke("open_link", { url: picked.doc }), "Could not open the link"); } },
            "Source"))) : null,
      list.length ? h("div", { class: "sql-findings" }, list) : null,
      r.truncated ? h("p", { class: "muted-text" }, `Showing the first ${r.diagnostics.length.toLocaleString()} findings; the counts include all of them.`) : null,
      h("p", { class: "muted-text sql-compat-note" }, "Static check: the SQL was read, not run. No findings isn't proof it runs in Fabric.")]
      .filter(Boolean));
  }
  // The Best practices tab of the panel: findings worst first, each with Line n to select it.
  function drawPractices() {
    const r = tab.practices;
    const head = h("div", { class: "sql-compat-head" }, h("b", {}, "Best practices"), previewShown() ? previewTag() : null);
    const intro = h("p", { class: "muted-text sql-compat-note" },
      "Read on this PC as you type; nothing runs. What may be slow or fragile even when it runs. It never changes the compatibility result.");
    if (!r) {
      compatBody.replaceChildren(head, intro, h("p", { class: "muted-text" }, "Write T-SQL to check it."));
      return;
    }
    if (r.failed) {
      compatBody.replaceChildren(head, h("p", { class: "output error" }, `Could not check the SQL: ${r.failed}`));
      return;
    }
    const chip = (n, label, cls) => h("span", { class: `sql-chip ${cls}` }, `${n.toLocaleString()} ${label}${n === 1 || label === "info" ? "" : "s"}`);
    const { ctx, shown, hidden, counts } = practiceSplit(r);
    const list = shown.map((f) => h("div", { class: "sql-practice", "data-rule": f.rule_id },
      h("div", {}, h("b", { class: `sql-practice-sev ${f.severity.toLowerCase()}` }, f.severity), ` · ${f.rule}`),
      h("div", { class: "muted-text" }, f.description),
      h("div", {}, h("button", { class: "link-btn", onclick: () => {
        const text = editor.text();
        if (text !== tab.compatText) { toast("The SQL changed since this check. The findings update in a moment."); return; }
        const at = sqlPracticeOffset(text, f.line, f.col);
        editor.reveal(sqlUtf16Offset(text, at), sqlUtf16Offset(text, at + 1));
      } }, `Line ${f.line}`), h("span", { class: "muted-text" }, ` · ${f.rule_id} · ${f.category}${f.url ? " · " : ""}`),
      f.url ? docLink(f.url, `About ${f.rule_id}`) : null), learnFindingActions(f, ctx)));
    compatBody.replaceChildren(...[head, intro,
      h("div", { class: "sql-chips" }, chip(counts.Error, "error", "error"), chip(counts.Warning, "warning", "warning"), chip(counts.Info, "info", "information")),
      r.note ? h("p", { class: "muted-text" }, r.note) : null,
      list.length ? h("div", { class: "sql-findings" }, list) : h("p", { class: "muted-text" }, "Nothing to look at. Every rule that's on passes."),
      learnDismissedBlock(hidden, ctx),
      h("p", { class: "muted-text sql-compat-note" }, r.policies.length
        ? `Tuned by ${r.policies.join(", ")}: a rule a policy turns off isn't shown.`
        : "No policy for this project names a SQL rule, so every rule is on as built. A governance policy can name them in Checked by."),
      learnTeamNote("sql")]
      .filter(Boolean));
  }
  drawCompat();

  const edit = h("div", { class: "sql-edit" });
  edit.append(editor.view.dom);
  // A new tab holding text from the explorer's Script as or a template (WH-03, WH-04).
  const openTab = (name, text, dialect) => {  // dialect: a lakehouse template's own (S10), else this tab's
    p.whCompareShown = p.whMonitorShown = false;
    p.tabs.push({ name, sql: text, dialect: dialect || tab.dialect });
    p.active = p.tabs.length - 1;
    saveQueryTabs();
    renderQuery();
  };
  // WH-02: the object explorer, from the warehouse's catalog. It lists by itself once runs on this
  // warehouse are confirmed this session; before that it waits for List objects.
  // Once the catalog is in, check again: Try the fix needs column types (learnPrepareFixes).
  const loadCatalog = () => whLoadCatalog(ref, () => {
    if (state.view === "query" && p.ref === ref) p.whRedraw?.();
    if (here() && p.catalog?.state === "done") editor.recheck();
  });
  const whTree = wh ? whExplorer(ref, {
    load: async () => { if (await warehouseRunOk(ref)) loadCatalog(); },
    query: (name) => queryTable(name),
    insert: (text) => insertAtCursor(text),
    open: (name, text) => openTab(name, text),
    diagram: () => openDiagram(),
    compare: (name) => openCompare(name),
  }) : null;
  // WH-06: saved and shared queries, on the explorer's Queries tab. A saved query opens in its own
  // tab, or in the tab that already holds it.
  const openSaved = (q) => {
    p.whCompareShown = p.whMonitorShown = false;
    const at = p.tabs.findIndex((t) => t.file?.place === q.place && t.file?.name === q.name);
    if (at < 0) p.tabs.push({ name: q.title, sql: q.sql, dialect: tab.dialect,
      file: { place: q.place, name: q.name, place_label: q.place_label, title: q.title, description: q.description || "",
        warehouse: q.warehouse || "", version: q.version || "" } });
    p.active = at < 0 ? p.tabs.length - 1 : at;
    saveQueryTabs();
    renderQuery();
  };
  // S37 (Preview): the lakehouse page has saved queries too, listing only the ones saved on this lakehouse.
  const savedOn = wh || (previewShown() && !loc);
  const whSaved = savedOn ? whQueries(ref, { open: openSaved }) : null;
  const openInsight = (name, text) => {
    p.whCompareShown = p.whMonitorShown = false;
    p.tabs.push({ name, sql: text, dialect: tab.dialect, autorun: true });
    p.active = p.tabs.length - 1;
    saveQueryTabs();
    renderQuery();
  };
  // S36 (Preview): the lakehouse page's Query history: this PC's runs on this lakehouse, with a filter.
  // It sits in the Explorer, apart from the result pane's History, which keeps one tab's results.
  const whRuns = wh ? whHistory(ref, { open: (name, text) => openTab(name, text), insight: openInsight })
    : plat || previewShown() ? whHistory(ref, { open: (name, text) => openTab(name, text), insight: null }) : null;
  const saveQuery = async (asNew) => {
    const file = await saveSqlQuery(ref, tab, asNew);
    if (!file) return;
    if (asNew || !tab.file) tab.name = file.title;
    tab.file = file;
    saveQueryTabs();
    await sqlLoadQueries();
    if (p.ref === ref && state.view === "query") renderQuery();
  };
  // S38 (Preview): .sql files on this PC. Open .sql... and Save as .sql... use the Windows file dialog;
  // the engine reads and writes the file (sql_files.py), keeping its encoding and line endings. A tab
  // opened from a file saves back to it, and a file another program changed is never written over
  // without asking.
  const filesOn = previewShown() && !!PREVIEW_FEATURES.sqlFiles;
  const diskOf = (f, text) => ({ path: f.path, name: f.name, version: f.version, encoding: f.encoding, newline: f.newline, saved: text });
  const openDisk = async () => {
    const path = await attempt(() => invoke("pick_sql_file", { start: tab.disk?.path || null, saveName: null }), "Could not show the Open dialog");
    if (!path) return;
    const at = p.tabs.findIndex((t) => t.disk?.path?.toLowerCase() === path.toLowerCase());
    if (at < 0) {
      const f = await attempt(() => rpc("sql_file_read", { path }), "Could not open the file");
      if (!f) return;
      const { sql, params } = sqlFileSplit(f.text);
      p.tabs.push({ name: f.name, sql, dialect: tab.dialect, ...(params ? { params } : {}), disk: diskOf(f, sqlFileText(sql, params)) });
    }
    p.whCompareShown = p.whMonitorShown = false;
    p.active = at < 0 ? p.tabs.length - 1 : at;
    saveQueryTabs();
    renderQuery();
  };
  const saveDisk = async (asNew, t = tab) => {
    let path = asNew ? null : t.disk?.path;
    if (!path) {
      const name = t.disk?.name || `${(t.name || "query").replace(/[<>:"/\\|?*\x00-\x1f]+/g, " ").trim().replace(/\.sql$/i, "") || "query"}.sql`;
      path = await attempt(() => invoke("pick_sql_file", { start: t.disk?.path || null, saveName: name }), "Could not show the Save dialog");
      if (!path) return false;
    }
    const same = !!t.disk && path.toLowerCase() === t.disk.path.toLowerCase();
    const text = sqlFileText(t.sql, t.params);
    // The Save dialog itself asks before replacing a file, so Save as may write over one.
    const write = (expect, overwrite) => attempt(() => rpc("sql_file_write", { path, text, expect, overwrite,
      encoding: t.disk?.encoding || "utf-8", newline: t.disk?.newline || "\r\n" }), "Could not save the file");
    let out = await write(same ? t.disk.version : "", !same);
    if (out?.conflict) {
      if (!(await confirmDialog(`Save ${out.name}?`, `${out.message} Saving writes this tab over the file, and the other version is lost.`,
        "Save anyway", { danger: true }))) return false;
      out = await write("", true);
    }
    if (!out || out.conflict) return false;
    t.disk = diskOf(out, text);
    if (!same) t.name = out.name;
    saveQueryTabs();
    toast(`Saved ${out.name}`);
    if (p.ref === ref && state.view === "query") renderQuery();
    return true;
  };
  // Closing a tab with changes the file doesn't have: Save, Don't save, or Cancel (false).
  const askSaveDisk = (i) => new Promise((resolve) => {
    const t = p.tabs[i];
    let settled = false;
    const done = (v) => { if (settled) return; settled = true; closeDialog(); resolve(v); };
    showDialog(`Save changes to ${t.disk.name}?`,
      h("div", {}, h("p", { class: "text" }, "You changed this tab since it was saved. If you don't save, the file on this PC stays as it was.")),
      [btn("Cancel", null, () => done(false), "tool outline"), btn("Don't save", null, () => done(true), "tool outline"),
        btn("Save", null, async () => { settled = true; closeDialog(); resolve(await saveDisk(false, t)); }, "tool primary")],
      () => done(false));
  });
  // The file's line above the editor, and a note when another program changed the file on this PC.
  const diskNote = h("div", { class: "sql-disk-note", hidden: true });
  const fileRow = tab.disk && filesOn ? h("div", { class: "sql-file-row" },
    h("span", { class: "sql-file-chip", title: tab.disk.path }, `File on this PC: ${tab.disk.path}`),
    h("span", { class: "muted-text" }, "Ctrl+S saves to this file."), diskNote) : null;
  const checkDisk = async () => {
    const d = tab.disk;
    if (!d || !filesOn || !here()) return;
    const now = await rpc("sql_file_info", { path: d.path }).catch(() => null);
    if (!now || tab.disk !== d || !here()) return;
    const dirty = sqlDiskDirty(tab);
    const load = async () => {
      const f = await attempt(() => rpc("sql_file_read", { path: d.path }), "Could not read the file");
      if (!f) return;
      const { sql, params } = sqlFileSplit(f.text);
      Object.assign(tab, { sql, params: params || {}, disk: diskOf(f, sqlFileText(sql, params)) });
      saveQueryTabs();
      renderQuery();
    };
    const keep = () => { tab.disk = { ...d, version: now.version || "", saved: null }; saveQueryTabs(); renderQuery(); };
    if (!now.exists) {
      diskNote.replaceChildren(h("span", null, h("b", null, `${d.name} isn't on this PC any more.`), " Save as .sql... keeps this tab in a file."));
    } else if (now.version !== d.version) {
      const at = now.changed ? timeText(new Date(now.changed * 1000)) : "";
      diskNote.replaceChildren(h("span", null, h("b", null, `${d.name} changed on this PC`), at ? ` (another program saved it at ${at}). ` : ". ",
        dirty ? "Your tab has unsaved changes; loading the new version discards them." : "Your tab has no unsaved changes."),
        h("div", { class: "row" }, btn("Load the new version", null, load, "tool primary"), btn("Keep this tab as it is", null, keep, "tool outline")));
    } else { diskNote.hidden = true; return; }
    diskNote.hidden = false;
    diskNote.setAttribute("role", "alert");
  };
  p.checkDisk = checkDisk;
  const fileButtons = () => filesOn ? [btn("Open .sql...", "folderOpen", openDisk, "tool", { title: "Open a .sql file on this PC in a new tab" }),
    btn("Save as .sql...", null, () => saveDisk(true), "tool", { title: "Save this tab as a .sql file on this PC. The tab then saves to that file." })] : [];
  // WH-11: the warehouse's project in Git, on the explorer's Project tab. A file opens in its own
  // tab, or in the tab that already holds it; Save writes it back.
  const openProjectFile = async (f, project) => {
    p.whCompareShown = p.whMonitorShown = false;
    const at = p.tabs.findIndex((t) => t.proj?.repo === project.repo && t.proj?.folder === project.folder && t.proj?.path === f.path);
    if (at < 0) {
      const file = await attempt(() => rpc("wh_project_read", { repo: project.repo, folder: project.folder, path: f.path }), "Could not open the file");
      if (!file) return;
      p.tabs.push({ name: f.path.slice(f.path.lastIndexOf("/") + 1).replace(/\.sql$/i, ""), sql: file.text, dialect: tab.dialect,
        proj: { repo: project.repo, folder: project.folder, path: f.path, version: file.version } });
    }
    p.active = at < 0 ? p.tabs.length - 1 : at;
    saveQueryTabs();
    renderQuery();
  };
  const whProj = wh && ref.kind === "warehouse" ? (p.whProjectView = whProject(ref, { open: openProjectFile })) : null;
  const saveFile = async () => { if (await whProjectSave(tab)) { saveQueryTabs(); whProj?.refresh(); } };
  const lhViews = !wh && !plat && savedOn ? ["queries", "history"] : [];  // the lakehouse page's explorer views, besides Explorer
  const asideView = plat ? (["queries", "history"].includes(p.whAside) ? p.whAside : "explorer")
    : wh ? (["queries", "history", ...(whProj ? ["project"] : [])].includes(p.whAside) ? p.whAside : "explorer")
    : lhViews.includes(p.whAside) ? p.whAside : "explorer";
  // Roving tabindex: only the selected view is in the Tab order; the arrow keys move between them (app.js).
  const asideTab = (id, label) => h("button", { role: "tab", class: `sql-view${asideView === id ? " on" : ""}`, "aria-selected": String(asideView === id),
    tabindex: asideView === id ? "0" : "-1",
    // renderQuery focuses the editor: give focus back to the view that was picked, as the result tabs do.
    onclick: () => { p.whAside = id; renderQuery(); document.querySelector(".sql-views[aria-label=\"Explorer views\"] [role=tab][aria-selected=true]")?.focus(); } }, label);
  p.whRedraw = plat ? () => { whSaved.draw(); whRuns.draw(); if (here()) editor.refresh(); } : wh ? () => { whTree.draw(); whSaved.draw(); whRuns.draw(); whProj?.draw(); if (here()) editor.refresh(); }
    : savedOn ? () => { whSaved.draw(); whRuns?.draw(); if (here()) editor.refresh(); } : null;
  const lhSaveButtons = () => savedOn ? [
    btn("Save query", "save", () => saveQuery(false), "tool", { title: tab.file ? `Save to ${tab.file.name} in ${tab.file.place === "mine" ? "My queries" : tab.file.place_label}` : "Save this tab as a .sql file in My queries or a Git repository" }),
    tab.file ? btn("Save as new", null, () => saveQuery(true), "tool") : null] : [];
  const fabricLink = wh ? fabricItemLink({ type: ref.kind === "endpoint" ? "Lakehouse" : "Warehouse", workspace_id: ref.workspace_id, item_id: ref.item_id }) : null;
  setView(plat ? sqlPlatformPage({ ref, P, explorerOpen, asideView, asideTab, whSaved, whRuns, addTab,
    save: [btn("Save query", "save", () => saveQuery(false), "tool", { title: tab.file ? `Save to ${tab.file.name} in ${tab.file.place === "mine" ? "My queries" : tab.file.place_label}` : "Save this tab as a .sql file in My queries or a Git repository" }),
      tab.file ? btn("Save as new", null, () => saveQuery(true), "tool") : null, ...fileButtons()],
    main: h("section", { class: "sql-main" }, tabs,
      h("div", { class: "sql-card" }, actions, fileRow, h("div", { class: "sql-editor-row" }, edit, compat), paramsBox, band, rtabs, gridRow)) })
    : wh ? h("div", { class: "sql-page warehouse-page" },
    h("div", { class: "ribbon" }, h("div", { class: "toolbar" }, sqlRunsOnPicker(ref),
      h("div", { class: "split" }, btn("New SQL query", "add", addTab),
        h("button", { class: "tool split-more", "aria-label": "More ways to start a query", title: "More ways to start a query",
          onclick: (e) => showMenu(e.currentTarget, [{ label: "SQL from a template", icon: "document",
            action: () => openSqlTemplates(ref, openTab, { draft: () => editor.text() }) }]) }, icon("chevronDown", 14))),
      tab.proj ? btn("Save file", "save", saveFile, "tool", { title: `Save to ${tab.proj.path} in ${tab.proj.folder} (Ctrl+S). Commit it in Source control.` })
        : btn("Save query", "save", () => saveQuery(false), "tool", { title: tab.file ? `Save to ${tab.file.name} in ${tab.file.place === "mine" ? "My queries" : tab.file.place_label}` : "Save this tab as a .sql file in My queries or a Git repository" }),
      tab.file && !tab.proj ? btn("Save as new", null, () => saveQuery(true), "tool") : null,
      ...fileButtons(),
      btn("Open in Fabric", "open", () => openInFabric(fabricLink)),
      whSsmsButton(ref, () => editor.text()),
      btn("Monitoring", "monitor", () => whMonitorOpen(ref), "tool", { title: "Fabric's workspace monitoring for this warehouse, and its monitoring views" }),
      h("span", { class: "spacer" }),
      whChangesSwitch(ref, () => renderQuery()),
      h("span", { class: `sql-capacity-note${whChangesTicked(ref) ? " changes" : ""}`, role: "note",
        title: whChangesTicked(ref) ? `Queries run in Fabric on ${ref.name} and use capacity. A change runs only after it shows what it changes and you confirm.`
          : `Queries run in Fabric on ${ref.name} and use capacity. Only a query that reads runs here.` },
        whChangesTicked(ref) ? "Runs in Fabric · uses capacity · changes after you confirm" : "Runs in Fabric · uses capacity · reads only"),
      learnMore("warehouse-queries-preview"))),
    h("div", { class: "nb-body" },
      sqlExplorerStrip(explorerOpen), h("aside", { class: "explorer sql-explorer", hidden: !explorerOpen }, h("div", { class: "explorer-head sql-views-head" },
        h("div", { class: "sql-views", role: "tablist", "aria-label": "Explorer views" },
          asideTab("explorer", "Explorer"), asideTab("queries", "Queries"), asideTab("history", "History"), whProj ? asideTab("project", "Project") : null),
        sqlExplorerHide()),
        asideView === "queries" ? whSaved.el : asideView === "history" ? whRuns.el : asideView === "project" ? whProj.el : null,
        asideView !== "explorer" ? null : h("div", { class: "tree-row", style: "margin:4px 8px 0;font-weight:600;cursor:default" },
          itemIcon(ref.kind === "endpoint" ? "SQLEndpoint" : "Warehouse", 16), h("span", { class: "label" }, ref.name), previewTag()),
        asideView !== "explorer" ? null : h("div", { class: "tree-row muted", style: "cursor:default" }, ref.kind === "endpoint" ? "SQL analytics endpoint" : "Warehouse",
          ref.workspace_name ? ` · ${ref.workspace_name}` : ""),
        asideView !== "explorer" ? null : whTree.el,
        h("div", { class: "warehouse-how" }, howItWorks("warehouse.query", {
          reads: "The warehouse's SQL connection, from Fabric, then the rows your query asks for. The explorer reads the warehouse's catalog views (sys.objects, sys.columns) the same way. It signs in as you, with a token for Azure SQL.",
          changes: "Nothing, until you tick Allow changes. Then a script that changes the warehouse (DDL, DML, EXEC) runs only after it shows what it changes and you confirm, typing the warehouse's name in Prod; it runs in one transaction, so a failure keeps nothing.",
          results: "A snapshot of the rows on this PC, read a page at a time, with Copy and Export to Downloads. The query text stays on this PC.",
          more: [["Capacity", "The query runs in Fabric, so it uses capacity on the warehouse's workspace."],
            ["Open in SSMS", "Starts SQL Server Management Studio (or VS Code's MSSQL extension) on this warehouse with its server and database from Fabric. It signs in on its own with Microsoft Entra; the app passes it no password or token. With this query, the editor's text is written to a .sql file in the app's data folder first."],
            ["Your templates", "Saving, importing or deleting a template of your own writes or removes a .sql file in My templates (the app's data folder) or in the sql-templates folder of a Git repository you opened. Export writes a new file in Downloads."],
            ["Saved queries", "Save query writes the tab to a .sql file in My queries (the app's data folder) or in the sql-queries folder of a Git repository you opened; Delete removes that file. Nothing is committed for you."],
            ["Project", "The Project tab reads and writes .sql files in a <warehouse>.Warehouse folder of a Git repository you opened, in Fabric's Git layout. Import from the warehouse and Compare run catalog queries in Fabric. Import writes new files and, only if you tick it, replaces files that differ; Compare writes nothing unless you take the warehouse's version of an object. Nothing is committed and no file is removed. Deploy changes the warehouse: it previews each change and runs only the ones you tick, each as a confirmed change; Test and Prod deploy only committed, pushed files."],
            ["Monitoring", "Reads the workspace's monitoring KQL database (Fabric's WarehouseExecutions table), one small KQL query a view, as you; it uses capacity at Eventhouse rates. Build views creates or updates a KQL queryset per warehouse in the workspace, after you confirm, or without asking in a workspace where you ticked that; other tabs in it stay. Who runs what lists each person's sign-in name with their queries and CPU time."],
            ["History", "Each run here is kept with its SQL in the app's storage on this PC (up to 200 per warehouse) until you clear it. Query insights run a query on the warehouse's queryinsights views in Fabric."]],
          anchor: "warehouse-queries-preview" }))),
      h("section", { class: "sql-main" }, tabs,
        monitorOn ? whMonitorView(ref, { insight: openInsight })
          : compareOn ? whCompareView(ref, { open: openProjectFile })
          : h("div", { class: "sql-card" }, actions, fileRow, h("div", { class: "sql-editor-row" }, edit, compat), paramsBox, band, rtabs, gridRow))))
    : h("div", { class: "sql-page" },
    h("div", { class: "ribbon" }, h("div", { class: "toolbar" }, sqlRunsOnPicker(ref),
      // S10 (Preview): SQL from a template, for Spark SQL and DuckDB, as on the Warehouse page.
      previewShown() ? h("div", { class: "split" }, btn("New SQL query", "add", addTab),
        h("button", { class: "tool split-more", "aria-label": "More ways to start a query", title: "More ways to start a query",
          onclick: (e) => showMenu(e.currentTarget, [{ label: "SQL from a template", icon: "document",
            action: () => openSqlTemplates(ref, openTab, { dialect: tab.dialect }) }]) }, icon("chevronDown", 14)))
        : btn("New SQL query", "add", addTab),
      loc ? null : btn("New notebook", "notebook", () => newNotebook(ref)),
      btn("Refresh", "sync", loc ? refreshLocal : () => { p.tables = null; p.cols = {}; p.pending = {}; renderQuery(); }),
      ...lhSaveButtons(),
      ...fileButtons(),
      h("span", { class: "spacer" }),
      loc ? h("span", { class: "sql-local-pill", role: "note" }, "No sign-in · starts nothing in Fabric") : null,
      loc ? learnMore("sql-on-files-on-this-pc")
        : h("span", { class: "muted-text" }, "Queries run on this PC with DuckDB, so no Fabric job starts. Reading OneLake still uses some capacity. ", learnMore("sql-queries")))),
    h("div", { class: "nb-body" },
      sqlExplorerStrip(explorerOpen), h("aside", { class: "explorer sql-explorer", hidden: !explorerOpen },
        lhViews.length ? h("div", { class: "explorer-head sql-views-head" },
          h("div", { class: "sql-views", role: "tablist", "aria-label": "Explorer views" },
            asideTab("explorer", "Explorer"), lhViews.includes("queries") ? asideTab("queries", "Queries") : null,
            lhViews.includes("history") ? asideTab("history", "Query history") : null),
          sqlExplorerHide())
          : h("div", { class: "explorer-head" }, "Explorer", sqlExplorerHide()),
        asideView === "queries" ? whSaved.el : null,
        asideView === "history" ? whRuns.el : null,
        asideView !== "explorer" ? null : h("div", { class: "tree-row", style: "margin:4px 8px 0;font-weight:600;cursor:default" }, icon(loc ? "folder" : "lakehouse", 16),
          h("span", { class: "label" }, ref.name), loc ? previewTag() : null),
        asideView !== "explorer" ? null : tablesBox),
      h("section", { class: "sql-main" }, tabs,
        h("div", { class: "sql-card" }, actions, fileRow, h("div", { class: "sql-editor-row" }, edit, compat), paramsBox, bandNote, band, rtabs, gridRow),
        loc ? sqlLocalFoot(ref) : null))));
  drawResults();
  drawTables();
  if (tab.autorun) { delete tab.autorun; run(tab.sql); }
  if (wh && !p.catalog && sqlWarehouseOk.has(sqlRefKey(ref))) loadCatalog();
  if (wh) whMonitorAutoCheck(ref);
  if (wh && !p.envRead) { p.envRead = true; whEnvRead(); }
  if (!p.tables && !wh && !plat) loadTables();
  drawBandNote();
  checkDisk();
  editor.focus();
}

// S38: coming back to the app (another program may have saved the file) checks the open tab's .sql file.
window.addEventListener("focus", () => { if (state.view === "query") sqlPage.checkDisk?.(); });

// The query tabs' own key, listed in the Keyboard shortcuts dialog while the SQL page is open (sqlTab above).
registerShortcuts("SQL query", [
  { keys: ["F5", "Ctrl+Enter"], label: "Run the selected text, or the whole query when nothing is selected", when: () => state.view === "query" },
  { keys: ["Ctrl+Shift+Enter"], label: "Run only the statement the cursor is in (or the selected text)", when: () => state.view === "query" },
  { keys: ["Ctrl+R"], label: "Hide or show the results pane", when: () => state.view === "query" },
  { keys: ["Ctrl+Shift+U", "Ctrl+Shift+L"], label: "In the editor: make the selection (or the word at the cursor) upper or lower case", when: () => state.view === "query" },
  { keys: ["Ctrl+G"], label: "In the editor: go to a line", when: () => state.view === "query" },
  { keys: ["F12"], label: "In the editor: show the table under the cursor (or an alias's or column's table) in the Explorer", when: () => state.view === "query" },
  { keys: ["Ctrl+F2"], label: "In the editor: bookmark the cursor's line, or remove its bookmark", when: () => state.view === "query" },
  { keys: ["F2", "Shift+F2"], label: "In the editor: go to the next or previous bookmark", when: () => state.view === "query" },
  { keys: ["Ctrl+Shift+F2"], label: "In the editor: remove every bookmark", when: () => state.view === "query" },
  { keys: ["Delete"], label: "On a query tab: close it (asks first when it has SQL of its own)", when: () => !!document.querySelector(".sql-tabs") },
  { keys: ["F2"], label: "On a query tab: rename it", when: () => !!document.querySelector(".sql-tabs") },
]);

// Ctrl+R on the SQL page hides or shows the results pane wherever focus is (the editor handles it itself
// first), and never reloads the window, which would lose open work.
document.addEventListener("keydown", (e) => {
  if (state.view !== "query" || !(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "r") return;
  const handled = e.defaultPrevented;
  e.preventDefault();
  if (handled || document.getElementById("dialog-root")?.childElementCount || document.getElementById("palette")) return;
  sqlPage.togglePane?.();
});
