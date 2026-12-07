// Workspaces > Databricks > Compute (Preview, DBX-005), from approved mockup ux/dbx-compute-jobs/mockup.html,
// screens 1a to 1e: a Databricks workspace's all-purpose clusters and SQL warehouses, read with your sign-in
// through databricks_compute (engines/databricks_compute.py). Every request is a GET, so nothing here starts,
// stops or changes compute, and reading bills no DBUs. Each cluster says whether Databricks Connect on this PC
// can use it, from the engine's verdict: never guessed here. It shares the workspace picker with Catalog
// (ucState in uc-catalog.js), so switching views keeps the workspace.

// body: the view on screen now, so a read that comes back after the view was drawn again lands in it.
// seq: only the latest read's answer is kept, so a workspace switch or Refresh never shows an older one.
const cmpState = { who: "", out: null, loading: false, pick: "", body: null, seq: 0 };

const CMP_STATE = { RUNNING: ["pass", "Running"], PENDING: ["info", "Starting"], STARTING: ["info", "Starting"],
  RESTARTING: ["info", "Restarting"], RESIZING: ["info", "Resizing"], TERMINATING: ["neu", "Stopping"], STOPPING: ["neu", "Stopping"],
  TERMINATED: ["neu", "Stopped"], STOPPED: ["neu", "Stopped"], ERROR: ["wrn", "Error"], DELETING: ["neu", "Deleting"], DELETED: ["neu", "Deleted"] };
const CMP_CHANNEL = { CHANNEL_NAME_CURRENT: "Current", CHANNEL_NAME_PREVIEW: "Preview", CHANNEL_NAME_CUSTOM: "Custom", CHANNEL_NAME_PREVIOUS: "Previous" };

const cmpStatePill = (s) => { const [tone, word] = CMP_STATE[s] || ["neu", s ? "Unknown" : "No state"]; return h("span", { class: `pill-s ${tone}` }, word); };
const cmpIdle = (mins) => (mins ? `After ${Number(mins).toLocaleString()} min idle` : "Never");
const cmpWorkers = (w) => (!w ? "" : `${w} worker${w === "1" ? "" : "s"}`);

// The Databricks Connect pill: the runtime verdict, unless the access mode already rules the cluster out.
function cmpConnect(c) {
  const v = c.connect || {};
  if (c.access_ok === false) return ["wrn", "Needs another access mode"];
  if (v.verdict === "compatible") return ["pass", "Works with Databricks Connect"];
  if (v.verdict === "needs_newer_runtime") return ["wrn", `Needs Runtime ${v.minimum_runtime} or later`];
  return ["neu", "Can't tell"];
}

async function renderDatabricksCompute() {
  const body = h("div", { class: "uc-catalog cmp" }, loading("Reading Databricks connections…"));
  setView(h("div", { class: "page" }, h("h1", {}, "Workspaces"), workspacesTabs("databricks_sync"), body));
  cmpState.body = body;
  const data = await rpc("engine_connections").catch(() => ({ connections: [] }));
  ucState.conns = (data.connections || []).filter((c) => c.host);
  if (state.view !== "databricks_compute" || cmpState.body !== body) return;
  ucUse(ucState.conns.some((c) => c.key === ucState.connection) ? ucState.connection : ucState.conns[0]?.key || "");
  if (cmpState.who !== ucState.who) Object.assign(cmpState, { who: ucState.who, out: null, loading: false, pick: "" });
  cmpDraw(body);
  if (ucState.connection && !cmpState.out && !cmpState.loading) cmpLoad();
}

function cmpDraw(body) {
  if (body.isConnected) keepFocus(body, () => cmpDrawNow(body));
}

async function cmpLoad() {
  const seq = ++cmpState.seq;
  Object.assign(cmpState, { who: ucState.who, out: null, loading: true });
  cmpDraw(cmpState.body);
  const who = ucState.who;
  const out = await rpc("databricks_compute", { connection: ucState.connection })
    .catch((err) => ({ parts: {}, signed_in: true, error: friendlyError(err).text }));
  if (seq !== cmpState.seq || who !== ucState.who) return;
  const clusters = out.parts?.clusters?.ok ? out.parts.clusters.value || [] : [];
  if (!clusters.some((c) => c.id === cmpState.pick)) cmpState.pick = clusters[0]?.id || "";
  Object.assign(cmpState, { out, loading: false });
  cmpDraw(cmpState.body);
}

function cmpDrawNow(body) {
  const conns = ucState.conns || [];
  const head = h("div", { class: "row wrap uc-head" }, dbxViews("databricks_compute"),
    conns.length ? h("label", { class: "uc-inline" }, h("b", {}, "Workspace"), h("select", { "aria-label": "Workspace",
      onchange: (e) => { ucUse(e.target.value); cmpLoad(); } },
    conns.map((c) => h("option", { value: c.key, selected: c.key === ucState.connection }, `${ucConnName(c)} (${ucHostShort(c.host)})`)))) : null,
    // While a read is out, Refresh says so and does nothing, rather than sending a second read.
    conns.length ? btn("Refresh", null, () => { if (!cmpState.loading) cmpLoad(); }, "tool outline small",
      { "aria-disabled": cmpState.loading ? "true" : null }) : null);
  if (!conns.length) {
    body.replaceChildren(head, h("section", { class: "card pad uc-detail" },
      ucStatus("neu", "Not set up", "There's no Databricks workspace connection on this PC yet. Add one in Settings > Connections."),
      h("div", { class: "uc-btns" }, btn("Open Connections", null, () => { state.settingsTab = "connections"; go("settings"); }, "tool primary"))));
    return;
  }
  const banner = h("div", { class: "uc-banner", role: "note" }, h("span", { class: "pill-s info" }, "Read only"),
    h("span", {}, "The workspace's clusters and SQL warehouses, read with your sign-in. Nothing here starts, stops or changes them, so reading bills no DBUs."));
  const out = cmpState.out;
  if (!out) { body.replaceChildren(head, banner, loading("Reading clusters and SQL warehouses…")); return; }
  if (out.error || !out.signed_in) {
    const why = out.error || out.parts?.clusters?.error || out.parts?.warehouses?.error || "";
    body.replaceChildren(head, banner, h("section", { class: "card pad uc-detail" },
      ucStatus("wrn", out.signed_in === false ? "Not signed in" : "Not read", why)));
    return;
  }
  const parts = out.parts || {};
  const cl = parts.clusters || {}, wh = parts.warehouses || {};
  const pick = cl.ok ? (cl.value || []).find((c) => c.id === cmpState.pick) : null;
  body.replaceChildren(head, banner, cmpClusters(body, cl, wh), pick ? cmpDetail(pick) : null, cmpWarehouses(wh, cl));
}

function cmpRefused(part, label, other, otherLabel) {
  // The engine's error already gives Databricks' reason and what to ask for (databricks_sql.refusal_hint).
  const kept = other.ok ? ` The ${otherLabel} were still read.` : "";
  return ucStatus("wrn", part.status === 403 ? "No access" : "Not read", `${part.error || `Couldn't list the ${label}.`}${kept}`);
}

function cmpCount(part) {
  const n = (part.value || []).length;
  return h("span", { class: "muted-text small" }, part.truncated ? `${n.toLocaleString()} shown` : n.toLocaleString());
}

function cmpClusters(body, cl, wh) {
  const title = h("h2", { class: "grow" }, "Clusters");
  if (!cl.ok) return h("section", { class: "card pad uc-detail", "aria-label": "Clusters" }, h("div", { class: "row" }, title), cmpRefused(cl, "clusters", wh, "SQL warehouses below"));
  const rows = cl.value || [];
  const foot = h("p", { class: "muted-text small cmp-foot" }, "Job clusters are left out. They start and stop with their jobs.");
  if (!rows.length) return h("section", { class: "card pad uc-detail", "aria-label": "Clusters" }, h("div", { class: "row" }, title, cmpCount(cl)),
    h("p", { class: "muted-text small" }, "You can't see any all-purpose clusters in this workspace."), foot);
  return h("section", { class: "card pad uc-detail", "aria-label": "Clusters" }, h("div", { class: "row" }, title, cmpCount(cl)),
    h("div", { class: "table-wrap" }, h("table", { class: "list cmp-table" },
      h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "State"), h("th", {}, "Size"), h("th", {}, "Runtime"), h("th", {}, "Databricks Connect"))),
      h("tbody", {}, rows.map((c) => {
        const on = c.id === cmpState.pick;
        const [tone, word] = cmpConnect(c);
        return h("tr", { class: on ? "selected" : null },
          h("td", {}, h("button", { type: "button", class: "uc-node-btn cmp-name", "aria-current": on ? "true" : null, "data-fkey": `k:${c.id}`,
            onclick: () => { cmpState.pick = c.id; cmpDraw(body); } }, c.name || c.id)),
          h("td", {}, cmpStatePill(c.state)),
          h("td", { class: "small" }, [c.node_type, cmpWorkers(c.workers)].filter(Boolean).join(" · ") || "·"),
          h("td", { class: "mono small" }, c.spark_version || "·"),
          h("td", {}, h("span", { class: `pill-s ${tone}` }, word)));
      }),
      cl.truncated ? h("tr", {}, h("td", { colspan: 5, class: "muted-text small" }, cl.note)) : null))),
    foot);
}

function cmpDetail(c) {
  const [tone, word] = cmpConnect(c);
  const v = c.connect || {};
  const accessNote = (c.notes || []).find((n) => n.startsWith("Its access mode"));
  const why = c.access_ok === false ? accessNote : v.verdict === "compatible"
    ? "A notebook on this PC can run on this cluster with Databricks Connect. Pick it in the notebook's engine picker." : v.reason;
  const driver = !c.driver_node_type || c.driver_node_type === c.node_type ? (c.node_type ? " (driver the same)" : "") : ` (driver ${c.driver_node_type})`;
  const kv = [["Cluster ID", c.id, "mono"], ["Node type", c.node_type ? `${c.node_type}${driver}` : ""], ["Workers", c.workers],
    ["Auto-terminate", cmpIdle(c.auto_stop_mins)], ["Runtime", c.spark_version, "mono"], ["Access mode", c.access_mode || "Not set"]];
  return h("section", { class: "card pad uc-detail", "aria-label": `Cluster ${c.name || c.id}` },
    h("div", { class: "row wrap" }, h("h2", { class: "grow" }, c.name || c.id), cmpStatePill(c.state),
      btn("Copy cluster ID", null, () => copyText(c.id, "Cluster ID"), "tool outline small")),
    h("p", { class: "cmp-note" }, c.state_note),
    h("dl", { class: "uc-kv" }, kv.filter(([, val]) => val).map(([k, val, cls]) => [h("dt", {}, k), h("dd", { class: cls || null }, val)])),
    ucStatus(tone, word, why || ""),
    (c.notes || []).filter((n) => n !== accessNote).map((n) => h("p", { class: "muted-text small" }, n)));
}

function cmpWarehouses(wh, cl) {
  const title = h("h2", { class: "grow" }, "SQL warehouses");
  if (!wh.ok) {
    if (wh.skipped) return null;
    return h("section", { class: "card pad uc-detail", "aria-label": "SQL warehouses" }, h("div", { class: "row" }, title), cmpRefused(wh, "SQL warehouses", cl, "clusters above"));
  }
  const rows = wh.value || [];
  const foot = h("p", { class: "muted-text small cmp-foot" }, "A SQL warehouse runs SQL, not Databricks Connect. Use it from a SQL cell with the Databricks SQL warehouse engine.");
  if (!rows.length) return h("section", { class: "card pad uc-detail", "aria-label": "SQL warehouses" }, h("div", { class: "row" }, title, cmpCount(wh)),
    h("p", { class: "muted-text small" }, "You can't see any SQL warehouses in this workspace."), foot);
  return h("section", { class: "card pad uc-detail", "aria-label": "SQL warehouses" }, h("div", { class: "row" }, title, cmpCount(wh)),
    h("div", { class: "table-wrap" }, h("table", { class: "list cmp-table" },
      h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "State"), h("th", {}, "Size"), h("th", {}, "Channel"), h("th", {}, "Auto-stop"))),
      h("tbody", {}, rows.map((w) => h("tr", {},
        h("td", {}, h("b", {}, w.name || w.id)), h("td", {}, cmpStatePill(w.state)),
        h("td", {}, [w.size, w.serverless ? "Serverless" : ""].filter(Boolean).join(" · ") || "·"),
        h("td", {}, CMP_CHANNEL[w.channel] || w.channel || "·"), h("td", {}, cmpIdle(w.auto_stop_mins)))),
      wh.truncated ? h("tr", {}, h("td", { colspan: 5, class: "muted-text small" }, wh.note)) : null))),
    foot);
}
