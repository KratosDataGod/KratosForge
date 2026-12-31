// The SQL page on a Databricks SQL warehouse or a Snowflake warehouse (WR-1091, Preview), from the approved
// mockup ux/sql-editor-platforms/mockup.html. The page's "Runs on" picker lists this page's lakehouse or
// warehouse and, with Preview on, the Databricks and Snowflake connections in Settings > Connections that
// name a warehouse. On one of those the page runs the tab's SQL on that warehouse through
// platform_sql_start, and follows it like any other run (sql_status, sql_page, sql_cancel, sql_export).
// KratosForge sends only queries that read there: the engine checks each statement before anything is
// sent. A run can start or resume the warehouse, so the first one on each warehouse asks; "Don't ask
// again" skips that only while the warehouse is running, and IT can take it away (sql_platform_remember).
// Catalog pages (uc-catalog.js, snowflake.js) open a table here or preview its rows (sqlPlatformPreview).
// Everything the platform says (names, errors, rows) is drawn as text.

const SQL_PLATFORMS = {
  databricks: { name: "Databricks", dialect: "Databricks SQL", editor: "spark", place: "SQL warehouse", spend: "DBUs",
    stops: "auto-stops", rights: "your permissions", running: ["running"] },
  snowflake: { name: "Snowflake", dialect: "Snowflake SQL", editor: "duckdb", place: "warehouse", spend: "credits",
    stops: "auto-suspends", rights: "your role", running: ["started", "resizing"] },
};

// A platform ref is { kind: "databricks" | "snowflake", connection (the engine's key), name (what the page
// calls the warehouse), conn_name, where (host or account), role, warehouse (its id or name) }.
function isPlatformRef(ref) {
  return !!ref && Object.prototype.hasOwnProperty.call(SQL_PLATFORMS, ref.kind) && !!ref.connection;
}

const sqlPlatformHint = (ref) => `-- ${SQL_PLATFORMS[ref.kind].dialect} runs in ${SQL_PLATFORMS[ref.kind].name} on ${ref.name}. KratosForge sends only queries that read.\n`;
const sqlPlatformHost = (host) => String(host || "").replace(/^https?:\/\//, "").replace(/\/$/, "");

function sqlPlatformRef(profile, c) {
  const sf = c.platform === "snowflake";
  return { kind: c.platform, connection: `profile:${profile.id}:${c.id}`, name: sf ? String(c.warehouse_id) : String(c.label || c.id),
    conn_name: String(c.label || c.id), where: sf ? String(c.account || "") : sqlPlatformHost(c.host), role: String(c.role || ""),
    warehouse: String(c.warehouse_id) };
}

// The platform connections the picker offers: saved connections with a warehouse. Read on each opening, so
// a connection Settings changed is seen.
async function sqlPlatformConnections() {
  const data = await rpc("engine_profiles").catch(() => ({ profiles: [] }));
  const list = [];
  for (const p of data.profiles || []) {
    for (const c of p.connections || []) {
      if (Object.prototype.hasOwnProperty.call(SQL_PLATFORMS, c.platform) && c.warehouse_id) list.push(sqlPlatformRef(p, c));
    }
  }
  return list;
}

// "Runs on" at the head of the SQL page. Only with Preview on: without it the page is as it was.
function sqlRunsOnPicker(ref) {
  const localOn = typeof sqlLocalOn === "function" && sqlLocalOn();
  if (!sqlPlatformsOn() && !localOn) return null;
  const plat = isPlatformRef(ref);
  const label = plat ? `${ref.name} · ${ref.where}` : isLocalRef(ref) ? `${sqlLocalLabel(ref)} · this PC`
    : `${ref.name} · ${isWarehouseRef(ref) ? "Fabric" : "This PC"}`;
  return h("button", { class: "tool sql-runs-on", "aria-haspopup": "menu", "aria-expanded": "false", "data-menu-key": "sql-runs-on",
    title: "Where this page's queries run", onclick: (e) => sqlRunsOnMenu(e.currentTarget, ref) },
  "Runs on: ", h("b", {}, label), icon("chevronDown", 14));
}

async function sqlRunsOnMenu(anchor, ref) {
  const conns = sqlPlatformsOn() ? await sqlPlatformConnections() : [];
  if (!anchor.isConnected) return;
  const fabric = sqlPage.fabricRef;
  const items = [];
  if (fabric) {
    const wh = isWarehouseRef(fabric);
    items.push({ info: wh ? "Fabric" : "This PC" },
      { label: `${fabric.name} · ${wh ? "warehouse, uses capacity" : "Fabric lakehouse, runs on this PC"}`, action: () => openSqlQuery(fabric) });
  }
  // WR-1094 (Preview): files on this PC or the scratch database, with no sign-in (sqllocal.js).
  if (typeof sqlLocalOn === "function" && sqlLocalOn()) {
    const mine = sqlPage.localRef;
    items.push({ info: "This PC · no sign-in" });
    if (mine) items.push({ label: `${sqlLocalLabel(mine)}${sqlRefKey(mine) === sqlRefKey(ref) ? " (open)" : ""}`, action: () => openSqlQuery(mine) });
    items.push({ label: "Files in a folder…", action: async () => { const path = await sqlLocalPickFolder(); if (path) sqlLocalOpen(() => sqlLocalFolderRef(path), "Couldn't open that folder"); } },
      { label: "Empty scratch database", action: () => sqlLocalOpen(sqlLocalScratchRef, "Couldn't open the scratch database") });
  }
  for (const kind of Object.keys(SQL_PLATFORMS)) {
    const mine = conns.filter((c) => c.kind === kind);
    if (!mine.length) continue;
    items.push({ info: SQL_PLATFORMS[kind].name });
    for (const c of mine) {
      items.push({ label: `${c.name} · ${c.where}${c.role ? ` · ${c.role}` : ""}${sqlRefKey(c) === sqlRefKey(ref) ? " (open)" : ""}`,
        action: () => openSqlQuery(c) });
    }
  }
  if (sqlPlatformsOn()) items.push({ label: "Add a connection in Settings > Connections", action: () => { state.settingsTab = "connections"; go("settings"); } });
  showMenu(anchor, items);
}

// "Don't ask again", per platform, account or host, warehouse and role, on this PC.
const SQL_PLATFORM_NO_ASK = "kf.sql.platform.noask";
const sqlPlatformAskId = (ref, ask) => [ref.kind, String(ask.account || ask.host || ref.where || "").toLowerCase(),
  String(ask.warehouse?.name || ask.warehouse?.id || ref.warehouse || "").toUpperCase(), String(ask.role || "").toUpperCase()].join("|");
function sqlPlatformNoAsk() {
  try {
    const kept = JSON.parse(localStorage.getItem(SQL_PLATFORM_NO_ASK) || "[]");
    return Array.isArray(kept) ? kept.filter((x) => typeof x === "string") : [];
  } catch { return []; }
}
function sqlPlatformRemember(id) {
  if (sqlPlatformNoAsk().includes(id)) return;
  try { localStorage.setItem(SQL_PLATFORM_NO_ASK, JSON.stringify([...sqlPlatformNoAsk(), id])); } catch { /* asks again next time */ }
}

// The confirm before a run, naming where it runs and what it may start. Resolves { ok, remember }.
function sqlPlatformConfirm(ref, ask, why = null) {
  const p = SQL_PLATFORMS[ref.kind];
  const w = ask.warehouse || {};
  const name = w.name || ref.name;
  const state = String(w.state || "");
  const running = p.running.includes(state);
  const mins = w.auto_suspend ? Math.round(w.auto_suspend / 60) : w.auto_stop_mins || 0;
  const idle = mins ? ` (after ${mins} minute${mins === 1 ? "" : "s"} idle)` : "";
  const startText = running ? "" : ref.kind === "snowflake"
    ? ` ${name} is ${state || "in a state that couldn't be read"}. Running this resumes it, and it uses credits until it ${p.stops}${idle}.`
    : ` It's ${state || "in a state that couldn't be read"}. Running this starts it, and it uses DBUs until it ${p.stops}${idle}.`;
  const lead = h("p", { class: "text" }, `This runs your query on ${p.place} `, h("b", {}, name), " in ", h("b", {}, ask.account || sqlPlatformHost(ask.host) || ref.where),
    ref.kind === "snowflake" ? (ask.role ? `, as role ${ask.role}.` : ", as your default role.") : ", as you.", startText,
    w.error ? ` Its state couldn't be read: ${w.error}` : "");
  const items = ["Only queries that read are sent: SELECT, WITH, SHOW, DESCRIBE, EXPLAIN.",
    `${ref.kind === "snowflake" ? "Your role still decides" : "Your permissions still decide"} what the warehouse allows. Results stay on this PC.`];
  if (ref.kind === "databricks") items.push("A query that calls ai_query uses model serving, which Databricks bills separately.");
  return new Promise((resolve) => {
    let settled = false;
    const box = ask.remember === false ? null : h("input", { type: "checkbox" });
    const done = (ok) => { if (settled) return; settled = true; const r = { ok, remember: !!box?.checked }; closeDialog(); resolve(r); };
    const cancel = btn("Cancel", null, () => done(false), "tool outline");
    showDialog(`Run on ${name}?`, h("div", { class: "sf-confirm sql-platform-confirm" }, why, lead,
      h("ul", { class: "gate-list" }, items.map((t) => h("li", {}, t))),
      box ? h("label", { class: "check" }, box, "Don't ask again for this warehouse on this PC")
        : h("p", { class: "muted-text small" }, "Your organization asks for this every time.")),
    [cancel, btn(`Run on ${name}`, null, () => done(true), "tool primary")],
    () => { if (!settled) { settled = true; resolve({ ok: false, remember: false }); } });
    // Focus starts on Cancel, not on Don't ask again, so a stray Space can't opt the person out.
    if (cancel.isConnected) cancel.focus();
  });
}

// Starts a run (platform_sql_start, or platform_sql_preview with { parts }), asking first when the engine
// says so. Resolves the run's first status, or null when the person said no. Throws what the engine threw.
async function sqlPlatformStart(ref, args, method = "platform_sql_start") {
  const params = { connection: ref.connection, ...args };
  let out = await rpc(method, params);
  if (out.needs_confirm) {
    const id = sqlPlatformAskId(ref, out);
    const running = SQL_PLATFORMS[ref.kind].running.includes(String(out.warehouse?.state || ""));
    // A remembered yes skips the confirm only while the warehouse runs: one that would start still asks.
    const remembered = out.remember !== false && sqlPlatformNoAsk().includes(id) && running;
    if (!remembered) {
      const why = out.remember !== false && sqlPlatformNoAsk().includes(id) && !running
        ? h("p", { class: "sf-why" }, `It's ${String(out.warehouse?.state || "stopped")}, so you're asked even though you checked Don't ask again.`) : null;
      const answer = await sqlPlatformConfirm(ref, out, why);
      if (!answer.ok) return null;
      if (answer.remember) sqlPlatformRemember(id);
    }
    out = await rpc(method, { ...params, confirmed: true, remembered });
    if (out.needs_confirm) {  // a remembered yes the organization doesn't take: ask
      const answer = await sqlPlatformConfirm(ref, out);
      if (!answer.ok) return null;
      out = await rpc(method, { ...params, confirmed: true });
    }
  }
  if (!out.ok) throw new Error(out.error || "The warehouse wasn't asked.");
  return out.run;
}

// A table on a catalog page, opened in a new tab of the SQL page on that connection, with its SELECT.
async function sqlPlatformOpenTable(ref, parts) {
  const out = await attempt(() => rpc("platform_sql_select", { connection: ref.connection, parts }), "Couldn't write the SELECT");
  if (!out) return;
  openSqlQuery(ref);
  sqlPage.tabs.push({ name: parts.at(-1), sql: out.sql, dialect: SQL_PLATFORMS[ref.kind].editor });
  sqlPage.active = sqlPage.tabs.length - 1;
  saveQueryTabs();
  if (state.view === "query") renderQuery();
}

// Preview rows on a catalog page: the first 100 rows, read on the connection's warehouse after a click
// (and the first-run confirm), drawn into `box`. Never cached or kept beside this PC's tables.
async function sqlPlatformPreview(box, ref, parts) {
  const p = SQL_PLATFORMS[ref.kind];
  const show = (...nodes) => box.replaceChildren(...nodes);  // the box is kept across the page's redraws
  // The button that started a read is replaced, so focus moves to what replaced it, unless the person has
  // moved elsewhere on the page while the read ran.
  const take = (el) => { const a = document.activeElement; if (box.isConnected && (!a || a === document.body || box.contains(a))) el.focus(); };
  const ask = (focus = false) => {
    const go = btn("Preview rows", null, () => read(), "tool primary");
    show(h("div", { class: "sql-platform-ask" },
      h("p", { class: "muted-text" }, `Preview reads the first 100 rows with one query on ${p.place} ${ref.name}, so it asks first.`), go));
    if (focus) take(go);
  };
  async function read() {
    show(loading(`Reading the first 100 rows on ${ref.name}…`));
    let status;
    try {
      status = await sqlPlatformStart(ref, { parts }, "platform_sql_preview");
      if (!status) { ask(true); return; }
      while (["queued", "running", "cancelling"].includes(status.state)) {
        await new Promise((r) => setTimeout(r, 300));
        status = await rpc("sql_status", { execution: status.id });
      }
      if (status.state !== "completed") throw new Error(status.error || `The preview ${SQL_STATE[status.state]?.[1].toLowerCase() || status.state}.`);
      const page = await rpc("sql_page", { execution: status.id, offset: 0 });
      const at = timeText(Date.now());
      const again = btn("Refresh", null, () => read(), "tool outline small", { title: "Read them again (a query on the warehouse)" });
      show(h("p", { class: "muted-text small" }, `First ${page.rows.length.toLocaleString()} rows, read on ${ref.name}${ref.role ? ` as role ${ref.role}` : ""} at ${at}. Not cached. `,
        again),
      h("div", { class: "table-wrap sql-platform-rows" }, h("table", { class: "list" },
        h("thead", {}, h("tr", {}, page.columns.map((c) => h("th", { title: c.type || "" }, c.name)))),
        h("tbody", {}, page.rows.map((r) => h("tr", {}, r.map((v) => h("td", {}, cellText(v)))))))));
      take(again);
      announce(`Showing ${page.rows.length.toLocaleString()} row${page.rows.length === 1 ? "" : "s"} from ${ref.name}`);
    } catch (err) {
      const retry = btn("Try again", "sync", () => read(), "tool outline small");
      show(h("div", { class: "output error", role: "alert" }, String(err.message || err).replace(/^Error: /, "")), retry);
      take(retry);
    }
  }
  ask();
}

// The feature is Preview: its picker entries and catalog buttons show only with Preview on and this one shown.
const sqlPlatformsOn = () => previewShown() && !!PREVIEW_FEATURES.sqlPlatforms;

// The editor's suggestions know no platform tables yet: the catalog pages list them.
const SQL_PLATFORM_PROVIDER = { tables: () => [], columns: async () => [], cachedColumns: () => [] };

// The page around the editor (renderQuery builds the tabs, editor and results in `main`): the ribbon, and
// an Explorer with the warehouse, its saved queries and this PC's runs on it.
function sqlPlatformPage({ ref, P, explorerOpen, asideView, asideTab, whSaved, whRuns, addTab, save, main }) {
  const catalog = ref.kind === "databricks" ? "databricks_catalog" : "snowflake_objects";
  return h("div", { class: "sql-page platform-page" },
    h("div", { class: "ribbon" }, h("div", { class: "toolbar" },
      btn("New SQL query", "add", addTab),
      ...save,
      h("span", { class: "spacer" }),
      h("span", { class: "sql-capacity-note", role: "note",
        title: `Queries run in ${P.name} on ${ref.name} and use ${P.spend}. KratosForge sends only queries that read.` },
      `Runs in ${P.name} · uses ${P.spend} · reads only`),
      previewTag(),
      learnMore("sql-on-databricks-and-snowflake-preview"))),
    h("div", { class: "nb-body" },
      sqlExplorerStrip(explorerOpen), h("aside", { class: "explorer sql-explorer", hidden: !explorerOpen },
        h("div", { class: "explorer-head sql-views-head" },
          h("div", { class: "sql-views", role: "tablist", "aria-label": "Explorer views" },
            asideTab("explorer", "Warehouse"), asideTab("queries", "Queries"), asideTab("history", "History")),
          sqlExplorerHide()),
        asideView === "queries" ? whSaved.el : asideView === "history" ? whRuns.el : null,
        asideView !== "explorer" ? null : h("div", { class: "explorer-content sql-platform-about" },
          h("div", { class: "tree-row", style: "font-weight:600;cursor:default" }, h("span", { class: "label" }, ref.name)),
          h("dl", { class: "sql-platform-kv" },
            h("dt", {}, "Platform"), h("dd", {}, `${P.name} ${P.place}`),
            h("dt", {}, ref.kind === "snowflake" ? "Account" : "Workspace"), h("dd", {}, ref.where || "·"),
            ref.kind === "snowflake" ? [h("dt", {}, "Role"), h("dd", {}, ref.role || "your default role")] : null,
            h("dt", {}, "Connection"), h("dd", {}, ref.conn_name)),
          h("p", { class: "muted-text wh-note" }, `Browse its tables in Workspaces > ${P.name}, where each table has Open in SQL editor and Preview rows.`),
          btn(`Browse ${P.name} tables`, null, () => go(catalog), "tool outline small"))),
      main));
}

// A catalog page's table: Preview rows, kept on `holder` (the page's state) by connection and name, so the
// page's redraws keep what was read. Only with Preview on and a connection that names a warehouse.
function sqlPlatformTablePreview(holder, ref, parts) {
  if (!ref?.warehouse || !sqlPlatformsOn()) return null;
  const key = JSON.stringify([ref.connection, ...parts]);
  if (holder.preview?.key !== key) {
    const box = h("div", { class: "sql-platform-preview" });
    holder.preview = { key, box };
    sqlPlatformPreview(box, ref, parts);
  }
  return [h("h3", {}, "Preview rows ", previewTag()), holder.preview.box];
}

function sqlPlatformOpenButton(ref, parts) {
  if (!ref?.warehouse || !sqlPlatformsOn()) return null;
  return btn("Open in SQL editor", null, () => sqlPlatformOpenTable(ref, parts), "tool primary",
    { title: `A new SQL tab with a SELECT on this table, running on ${ref.name}` });
}

// PB-152: the Profile tab of a run on a Databricks or Snowflake warehouse (platform_sql_profile). Read
// from the warehouse only when the tab opens, once per run; kept on the tab while it shows the same run.
function sqlPlatformProfileView(tab, ex) {
  const pad = (...kids) => h("p", { class: "muted-text", style: "padding:12px 16px" }, ...kids);
  if (!ex || ex.target !== "platform" || ex.state !== "completed") {
    return pad("Run the query to see its profile. It's read from the warehouse when you open this tab.");
  }
  if (!ex.platform?.statement) return pad("This run has no profile because the warehouse gave it no statement ID.");
  const q = tab.platProfile?.run === ex.id ? tab.platProfile : (tab.platProfile = { run: ex.id, data: null, busy: false, error: null });
  // Snowflake reads the profile with one more SELECT on the warehouse, which can resume it and uses credits, so
  // it reads only after Read profile, whose label says so. Databricks reads query history (no compute) at once.
  const snow = ex.platform.platform === "snowflake";
  const wh = ex.platform.warehouse || "the warehouse";
  const box = h("div", { class: "qprofile sql-platform-profile", tabindex: "-1", role: "region", "aria-label": "Profile" });
  const redraw = () => box.replaceChildren(...draw().filter(Boolean));
  // Focus moves with what the person clicked (Read profile, Try again): to the box while it reads, so the
  // status is under focus, then to Try again if it failed, or stays on the box with the profile.
  const read = (clicked = false) => {
    q.busy = true; q.error = null; q.ask = false; redraw();
    if (clicked) box.focus();
    rpc("platform_sql_profile", { run_id: ex.id, confirmed: snow && clicked }).then((res) => {
      q.busy = false;
      if (res.ok) q.data = res;
      else if (res.needs_confirm) q.ask = true;
      else q.error = res.error || "The warehouse didn't give this run's profile.";
      if (!box.isConnected) return;
      redraw();
      if (res.ok) announce("Profile read");  // an error is a role=alert of its own: said once
      if (clicked && (q.error || q.ask)) box.querySelector("button")?.focus();
    }, (err) => {
      q.busy = false; q.error = friendlyError(err).text;
      if (box.isConnected) { redraw(); if (clicked) box.querySelector("button")?.focus(); }
    });
  };
  const seconds = (s) => (s < 10 ? `${(Math.round(s * 10) / 10).toFixed(1)} s` : `${Math.round(s)} s`);
  const value = (t) => t.text ?? (t.bytes != null ? sizeText(t.bytes) : t.count != null ? t.count.toLocaleString() : t.seconds != null ? seconds(t.seconds) : "");
  const draw = () => {
    if (q.busy) return [h("p", { class: "muted-text", role: "status" }, "Reading the profile from the warehouse…")];
    if (q.error) {
      return [h("div", { class: "callout sql-platform-profile-warn", role: "alert" }, h("p", {}, q.error)),
        h("div", {}, btn("Try again", null, () => read(true), "tool outline small"))];
    }
    if (q.ask) {
      return [h("p", { id: "sql-profile-ask" }, `Reading the profile runs one more query on ${wh}. It uses credits, and resumes ${wh} if it's suspended.`),
        h("div", {}, btn("Read profile", null, () => read(true), "tool primary small", { "aria-describedby": "sql-profile-ask" }))];
    }
    const p = q.data;
    if (!p) return [];
    const stat = (t) => h("div", { class: "qprofile-stat" }, h("span", {}, t.label), h("b", {}, value(t)));
    const steps = p.steps.length ? [h("h3", {}, "Steps, most time first"), h("div", { class: "out-table-scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Operator"), h("th", {}, "Share of time"), h("th", { class: "n" }, "Rows out"), h("th", {}, "Notes"))),
      h("tbody", {}, p.steps.map((s) => h("tr", {}, h("td", {}, String(s.id ?? "")), h("td", { class: "mono" }, s.name),
        h("td", {}, h("span", { class: "qprofile-bar", "aria-hidden": "true", style: `width:${Math.max(2, Math.round(s.share * 1.4))}px` }), h("span", { class: "muted-text" }, ` ${s.share}%`)),
        h("td", { class: "n" }, s.rows == null ? "" : s.rows.toLocaleString()), h("td", { class: "muted-text" }, s.note || "")))))),
      p.more_steps ? h("p", { class: "muted-text small" }, "Only the first 200 steps are listed.") : null] : [];
    const facts = p.facts.length ? h("dl", { class: "sql-platform-facts" }, ...p.facts.flatMap((f) => [h("dt", {}, f.label), h("dd", {}, value(f))])) : null;
    return [h("div", { class: "qprofile-stats" }, ...p.tiles.map(stat)), facts, ...steps,
      h("div", { class: "qprofile-head" }, h("span", { class: "muted-text small grow" }, p.source),
        p.link ? h("a", { href: "#", onclick: (e) => { e.preventDefault(); openLink(p.link); } }, p.link_label) : null)];
  };
  if (snow && !q.data && !q.busy && !q.error) q.ask = true;
  if (!q.data && !q.busy && !q.error && !q.ask) read(); else redraw();
  return box;
}
