// Monitor > Databricks (Preview): recent job runs and Lakeflow pipeline updates in a Databricks
// workspace, and one run's tasks with the failed task's error. Reading them is GET requests only
// (engine databricks_runs and databricks_run), so nothing starts and nothing bills DBUs. DBUs per
// run come from billing, which Optimize > Cost reads after asking first.
// Mockup: https://claude.ai/artifact/XgpknxChxChHfHTKHKHugD (Jobs)

const dbxMon = { connection: "", mine: true, days: 1, kind: "all", selected: null, detail: null, reveal: null };

function dbxTook(s) {
  if (!s) return "";
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.round(s / 60)} min`;
  return `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min`;
}

function dbxOutcomeClass(o) {
  return o === "failed" ? "fail" : o === "ok" ? "pass" : o === "running" ? "info" : "neu";
}

function databricksRunsPanel() {
  const box = h("div", { class: "dbx-mon" }, loading("Reading Databricks connections…"));
  dbxMonLoad(box);
  return box;
}

async function dbxMonLoad(box) {
  const found = await rpc("engine_connections").catch((err) => ({ connections: [], error: friendlyError(err).text }));
  if (state.view !== "monitor" || monitorPage.panel !== "databricks") return;
  const conns = (found.connections || []).filter((c) => c.host);
  if (!conns.length) {
    box.replaceChildren(h("div", { class: "pad" },
      h("p", {}, found.error || "There's no Databricks connection on this PC yet."),
      h("p", { class: "muted-text small" }, "Sign in with the Databricks CLI, then add it on Settings > Connections."),
      btn("Open Settings > Connections", null, () => { state.settingsTab = "connections"; go("settings"); }, "tool outline")));
    return;
  }
  if (!conns.some((c) => c.key === dbxMon.connection)) dbxMon.connection = conns[0].key;
  ucState.conns = conns;  // the same engine_connections read Catalog takes, so Find (Ctrl+K) knows who each signs in as
  const seg = (key, label, options) => h("div", { class: "seg", role: "group", "aria-label": label }, options.map(([value, text]) =>
    h("button", { class: dbxMon[key] === value ? "on" : null, "aria-pressed": String(dbxMon[key] === value),
      onclick: () => { dbxMon[key] = value; dbxMon.selected = null; render(); } }, text)));
  monitorSlots.views?.replaceChildren(
    h("select", { class: "group-select", "aria-label": "Databricks connection", onchange: (e) => { dbxMon.connection = e.target.value; dbxMon.selected = null; render(); } },
      conns.map((c) => h("option", { value: c.key, selected: c.key === dbxMon.connection }, c.label))),
    seg("kind", "Show", [["all", "All"], ["job", "Jobs"], ["pipeline", "Lakeflow pipelines"]]),
    seg("mine", "Whose", [[true, "Mine"], [false, "Everyone"]]),
    seg("days", "Last", [[1, "24 hours"], [7, "7 days"]]));
  box.replaceChildren(loading("Reading runs… nothing starts and nothing bills DBUs."));
  const out = await attempt(() => rpc("databricks_runs", { connection: dbxMon.connection, days: dbxMon.days, mine: dbxMon.mine }),
    "Couldn't read Databricks runs");
  if (state.view !== "monitor" || monitorPage.panel !== "databricks") return;
  if (!out) { box.replaceChildren(h("p", { class: "pad muted-text" }, "The runs couldn't be read.")); return; }
  if (out.signed_in !== false && Array.isArray(out.rows)) {
    const conn = conns.find((c) => c.key === dbxMon.connection);
    findRecord("databricks", { key: conn.key, name: ucConnName(conn) }, ucWho(conn.key),
      { kind: "runs", days: dbxMon.days, mine: dbxMon.mine }, out.rows);
  }
  dbxMonDraw(box, out);
  dbxMonReveal(box, out);
}

// A job or Lakeflow pipeline Find (Ctrl+K) opened (find-lists.js): its newest run's row is marked and focused.
function dbxMonReveal(box, out) {
  const r = dbxMon.reveal;
  dbxMon.reveal = null;
  if (!r || out.signed_in === false) return;
  const row = [...box.querySelectorAll("tr[data-run-name]")].find((tr) => tr.dataset.runName === r.name && tr.dataset.runKind === r.kind);
  if (!row) { announce(`${r.name} isn't in the runs list any more. This is the current list.`); return; }
  row.classList.add("picked");
  row.setAttribute("tabindex", "-1");
  row.scrollIntoView({ block: "nearest" });
  row.focus();
}

function dbxMonDraw(box, out) {
  if (out.signed_in === false || (out.error && !out.rows?.length)) {
    box.replaceChildren(h("div", { class: "callout git-warn pad", role: "alert" }, out.error || "You aren't signed in to this workspace."));
    return;
  }
  const notes = [["jobs", "Job runs"], ["pipelines", "Lakeflow pipelines"]].filter(([k]) => out[k] && !out[k].ok)
    .map(([k, label]) => h("p", { class: "muted-text small dbx-note" }, `${label} not shown: ${out[k].error}`));
  const rows = (out.rows || []).filter((r) => dbxMon.kind === "all" || r.kind === dbxMon.kind);
  const table = rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "list dbx-runs" },
    h("thead", {}, h("tr", {}, ["Name", "Started", "Result", "Took", "Compute", "Trigger"].map((t) => h("th", {}, t)))),
    h("tbody", {}, rows.map((r) => {
      const open = r.kind === "job" ? () => dbxMonOpen(box, out, r) : null;
      return h("tr", { class: `${open ? "click" : ""}${dbxMon.selected === r.id ? " selected" : ""}`, "data-run-name": r.name, "data-run-kind": r.kind },
        h("td", {}, open ? h("button", { class: "tool link", onclick: open }, r.name) : r.name,
          r.kind === "pipeline" ? h("span", { class: "muted-text small" }, " · Lakeflow") : null),
        h("td", {}, r.started ? relTime(r.started) : ""),
        h("td", {}, h("span", { class: `pill-s ${dbxOutcomeClass(r.outcome)}` }, r.result)),
        h("td", {}, dbxTook(r.took_s)), h("td", {}, r.compute), h("td", {}, r.trigger));
    }))))
    : h("p", { class: "pad muted-text" }, `No runs in the last ${dbxMon.days === 1 ? "24 hours" : "7 days"}${dbxMon.mine ? " started by you" : ""}.`);
  box.replaceChildren(h("div", { class: "dbx-cols" },
    h("section", { class: "dbx-list", "aria-label": "Runs" }, notes, table,
      h("p", { class: "muted-text small" }, "DBUs billed per run come from billing, which Optimize > Cost reads after asking first.")),
    dbxMon.detail ? dbxDetail(dbxMon.detail) : null));
}

async function dbxMonOpen(box, out, r) {
  dbxMon.selected = r.id;
  dbxMon.detail = { loading: true, name: r.name };
  dbxMonDraw(box, out);
  const detail = await attempt(() => rpc("databricks_run", { connection: dbxMon.connection, run_id: r.id }), "Couldn't read the run");
  if (dbxMon.selected !== r.id) return;
  dbxMon.detail = detail || null;
  dbxMonDraw(box, out);
}

function dbxDetail(d) {
  if (d.loading) return h("section", { class: "card pad dbx-detail", "aria-label": "Run detail" }, loading(`Reading ${d.name}…`));
  return h("section", { class: "card pad dbx-detail", "aria-label": "Run detail" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, d.name),
      btn("Close", null, () => { dbxMon.detail = null; dbxMon.selected = null; render(); }, "tool outline small")),
    h("p", { class: "muted-text small" }, [d.started ? `Started ${relTime(d.started)}` : "", d.result, dbxTook(d.took_s)].filter(Boolean).join(" · ")),
    h("ol", { class: "dbx-tasks" }, (d.tasks || []).map((t) => h("li", { class: t.outcome === "failed" ? "dbx-failed" : "" },
      h("div", {}, h("strong", {}, t.key), `: ${t.result}`, t.took_s ? `, ${dbxTook(t.took_s)}` : ""),
      t.notebook ? h("div", { class: "muted-text small mono" }, t.notebook) : null,
      t.error ? h("pre", { class: "dbx-error small" }, t.error) : null))),
    Object.keys(d.parameters || {}).length ? h("dl", { class: "about small" },
      Object.entries(d.parameters).flatMap(([k, v]) => [h("dt", {}, k), h("dd", { class: "mono" }, v)])) : null,
    d.url ? btn("Open in Databricks", null, () => openLink(d.url), "tool outline") : null,
    h("p", { class: "muted-text small" }, "Repair run starts compute and bills DBUs, so it comes later with a confirm that says which cluster."));
}

// ---------- Databricks runs in Monitor > Runs (PB-144, WR-1101; Preview) ----------
// The KratosForge tab's Runs list also shows your Databricks job runs and Lakeflow pipeline updates of
// the last 24 hours, one read per connection with the same databricks_runs the Databricks tab uses
// (GET requests only: nothing starts and nothing bills DBUs). They're read when Monitor opens and on
// Refresh, never in the background. A connection that can't be read says so and the others still list.
// Mockup: https://claude.ai/artifact/DV9BoKSwTaypwizKFcytJA

// How a run was started, in the sub-line under its name.
const DBX_RUN_STARTED = {
  Periodic: "scheduled", Cron: "scheduled", Scheduled: "scheduled", One_Time: "started by hand", User_Action: "started by hand",
  Run_Job_Task: "started by a job", Job_Task: "started by a job", File_Arrival: "started by a file arriving",
  Table: "started by a table update", Continuous: "continuous", Retry: "retried", Api_Call: "started by the API",
};

function dbxRunSubline(r) {
  const what = r.kind === "pipeline" ? "Lakeflow pipeline update in Databricks" : "Job run in Databricks";
  const how = r.trigger === "Full refresh" ? "full refresh" : DBX_RUN_STARTED[r.trigger] || String(r.trigger || "").replace(/_/g, " ").toLowerCase();
  return how ? `${what} · ${how}` : what;
}

// The Databricks CLI profile a connection signs in with, when its key says (cli:NAME).
function dbxRunProfile(conn) {
  return String(conn?.key || "").startsWith("cli:") ? conn.key.slice(4) : "";
}

// One read per Databricks connection on this PC: { conns, results: [{ conn, out }], error }.
async function dbxMonitorRead() {
  const found = await rpc("engine_connections").catch((err) => ({ connections: [], error: friendlyError(err).text }));
  const conns = (found.connections || []).filter((c) => c.host);
  const results = await Promise.all(conns.map(async (conn) => ({
    conn,
    out: await rpc("databricks_runs", { connection: conn.key, days: 1, mine: true })
      .catch((err) => ({ signed_in: true, error: friendlyError(err).text, rows: [] })),
  })));
  return { conns, results, error: found.error || "" };
}

// Monitor > Runs keeps its last Databricks read: a filter, Connection or Problems first redraws from
// it, and only Refresh or opening Monitor again reads Databricks (forgetDbxRuns). The promise is kept,
// so redraws while a read is out wait for that read instead of starting another.
let dbxRunsCache = null;
function dbxMonitorRuns() {
  if (!dbxRunsCache) dbxRunsCache = dbxMonitorRead().catch(() => null);
  return dbxRunsCache;
}
function forgetDbxRuns() { dbxRunsCache = null; }

// A run's start as an ISO time, or "" when Databricks sent none or one Date can't hold: the row then
// shows no start and sorts last, and one odd row can't blank Runs.
function dbxStartedIso(ms) {
  const d = ms ? new Date(ms) : null;
  return d && Number.isFinite(d.getTime()) ? d.toISOString() : "";
}

// Monitor > Runs rows for what dbxMonitorRead found. open(conn, run) shows a job run's detail.
function dbxRunRows(read, open) {
  const out = [];
  for (const { conn, out: got } of read?.results || []) {
    for (const r of got?.rows || []) {
      const status = { ok: "ok", failed: "failed", running: "running" }[r.outcome] || "skipped";
      out.push({
        at: dbxStartedIso(r.started), status,
        pill: status === "skipped" ? h("span", { class: "pill-s neu" }, r.result || "Skipped") : null,
        activity: r.name, kind: dbxRunSubline(r), note: "", env: "", where: "databricks", conn: conn.key,
        envWhy: "Listed by Databricks workspace, not by one of the project's environments",
        ranOn: `Databricks · ${conn.label}`, seconds: r.took_s, tookText: r.took_s ? undefined : "", rows: "",
        reason: status === "failed" ? r.result : "",
        open: r.kind === "job" && r.id ? () => open(conn, r) : null,
      });
    }
  }
  return out;
}

// What to say above the list about the Databricks reads: a connection that couldn't be read always;
// no connection and an empty list only while Where it ran or Connection asks for Databricks.
// Each note is { title, text, button }.
function dbxRunNotes(read, where, connection) {
  if (!read) return [];
  const asked = where === "databricks" || connection !== "all";
  if (!read.conns.length) {
    return asked ? [{ title: "Runs on Databricks aren't listed.",
      text: "There's no Databricks connection on this PC yet. Add one in Settings > Connections to see its runs here.", button: "connections" }] : [];
  }
  const notes = [];
  for (const { conn, out } of read.results) {
    if (connection !== "all" && conn.key !== connection) continue;
    const name = `Databricks · ${conn.label}`;
    const profile = dbxRunProfile(conn);
    if (out.signed_in === false) {
      notes.push({ title: `${name}: your sign-in has expired.`,
        text: profile ? `Sign in again with the Databricks CLI (databricks auth login --profile ${profile}), then select Refresh. Runs from your other connections are still listed.`
          : "Check this connection in Settings > Connections, then select Refresh. Runs from your other connections are still listed." });
    } else if (out.error && !(out.rows || []).length) {
      notes.push({ title: `${name} runs not shown.`, text: dbxReadFailed(out.error) });
    } else {
      if (out.jobs && out.jobs.ok === false) notes.push({ title: `${name} runs not shown.`, text: dbxReadFailed(out.jobs.error) });
      if (out.pipelines && out.pipelines.ok === false) notes.push({ title: "", text: dbxPipelinesFailed(out.pipelines.error) });
      if (asked && !(out.rows || []).length && out.jobs?.ok !== false) {
        notes.push({ title: "", text: `No runs you started on ${name} in the last 24 hours.` });
      }
    }
  }
  return notes;
}

function dbxPipelinesFailed(reason) {
  const why = String(reason || "").trim();
  return `Lakeflow pipeline updates aren't shown. ${why ? `${why.replace(/\.?$/, ".")} ` : ""}Select Refresh to try again.`;
}

function dbxReadFailed(reason) {
  const why = String(reason || "").trim();
  return `Couldn't read job runs. ${why ? `${why.replace(/\.?$/, ".")} ` : ""}Select Refresh to try again. Runs from your other connections are still listed.`;
}

// The notes and the line saying which Databricks runs are listed, above the Runs table.
function dbxRunNotesBox(read, where, connection) {
  if (!read || (!read.conns.length && where !== "databricks" && connection === "all")) return null;
  const notes = dbxRunNotes(read, where, connection);
  return h("div", { class: "dbx-run-notes" },
    notes.map((n) => h("div", { class: n.title ? "callout git-warn dbx-run-note" : "muted-text small dbx-run-note", role: n.title ? "status" : null },
      n.title ? h("b", {}, n.title) : null, n.title ? " " : null, n.text,
      n.button ? [" ", btn("Open Settings > Connections", null, () => { state.settingsTab = "connections"; go("settings"); }, "tool outline small")] : null)),
    read.conns.length ? h("p", { class: "muted-text small" }, "Databricks runs are the ones you started in the last 24 hours. ",
      h("button", { class: "link-btn", onclick: () => { monitorPage.panel = "databricks"; render(); } }, "Change what's shown")) : null);
}

// The Connection menu: All connections, then each Databricks connection.
function dbxConnectionSelect(read) {
  if (!read?.conns.length) return null;
  if (monitorPage.connection !== "all" && !read.conns.some((c) => c.key === monitorPage.connection)) monitorPage.connection = "all";
  return h("select", { class: "group-select", "aria-label": "Connection", onchange: (e) => {
    // Runs is redrawn after its reads come back, so keepFocus can't follow it: the redraw puts focus
    // back on the new Connection menu instead, and arrow keys keep moving through the connections.
    monitorPage.connection = e.target.value; monitorPage.connectionFocus = true; render();
  } },
    h("option", { value: "all", selected: monitorPage.connection === "all" }, "All connections"),
    read.conns.map((c) => h("option", { value: c.key, selected: c.key === monitorPage.connection }, `Databricks · ${c.label}`)));
}

// A Databricks job run's detail, read-only: its tasks, the failed task's error, parameters and its page.
async function dbxRunDialog(conn, r) {
  const d = await attempt(() => rpc("databricks_run", { connection: conn.key, run_id: r.id }), "Couldn't read the run");
  if (!d) return;
  showDialog(`${d.name || r.name} · Databricks · ${conn.label}`, h("div", { class: "scroll dbx-run-detail" },
    h("p", { class: "muted-text small" }, [d.started ? `Started ${relTime(d.started)}` : "", d.result, dbxTook(d.took_s)].filter(Boolean).join(" · ")),
    h("ol", { class: "dbx-tasks" }, (d.tasks || []).map((t) => h("li", { class: t.outcome === "failed" ? "dbx-failed" : "" },
      h("div", {}, h("strong", {}, t.key), `: ${t.result}`, t.took_s ? `, ${dbxTook(t.took_s)}` : ""),
      t.notebook ? h("div", { class: "muted-text small mono" }, t.notebook) : null,
      t.error ? h("pre", { class: "dbx-error small" }, t.error) : null))),
    Object.keys(d.parameters || {}).length ? h("dl", { class: "about small" },
      Object.entries(d.parameters).flatMap(([k, v]) => [h("dt", {}, k), h("dd", { class: "mono" }, v)])) : null,
    h("p", { class: "muted-text small" }, "To repair or rerun this job, open it in Databricks. KratosForge only reads it here.")),
  [d.url ? btn("Open in Databricks", null, () => openLink(d.url), "tool outline") : null, btn("Close", null, closeDialog, "tool primary")].filter(Boolean));
}
