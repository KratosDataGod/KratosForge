// Optimize: what the organization could improve, what it fixed and what it could save, shared through
// one optimization lakehouse (sidecar optimize/ and optimize_service.py). Setting it up never
// blocks the page: until a lakehouse is connected, Cost and savings still shows this PC's figures.

const optimizePage = { tab: "overview", closed: false, localDismissed: false };

const OPTIMIZE_TABS = [["overview", "Overview"], ["opportunities", "Opportunities"], ["assessment", "Assessment"], ["cost", "Cost and savings"], ["settings", "Settings history"]];
// Tabs that read neither the shared lakehouse nor its status: they draw themselves.
const OPTIMIZE_OWN_TABS = ["assessment", "cost", "settings"];

// A recommendation's state as people say it, and the moves offered from it (shared.TRANSITIONS).
const REC_STATE = { open: "Open", accepted: "Accepted", applied: "Applied", dismissed: "Dismissed", verified: "Verified", superseded: "Superseded" };
const REC_MOVES = {
  open: [["accepted", "Accept"], ["applied", "Mark applied"], ["dismissed", "Dismiss..."]],
  accepted: [["applied", "Mark applied"], ["dismissed", "Dismiss..."], ["open", "Reopen"]],
  applied: [["verified", "Mark verified"], ["open", "Reopen"]],
  dismissed: [["open", "Reopen"]],
  verified: [["open", "Reopen"]],
  superseded: [],
};

async function renderOptimize() {
  if (!OPTIMIZE_TABS.some(([id]) => id === optimizePage.tab) || (optimizePage.tab === "assessment" && !previewShown())) optimizePage.tab = "overview";
  // The page layout every tabbed page shares (docs/ui-guidelines.md): which lakehouse results are shared
  // through is the line under the title, setting one up is the page's buttons, then the tabs and Refresh.
  const band = h("p", { class: "sub optimize-band" }, "Reading Optimize's settings...");
  const sync = h("p", { class: "sub optimize-sync", hidden: true });
  const actions = h("div", { class: "head-actions" });
  const body = h("div", { class: "optimize-body" });
  const intro = pageIntro("What your Fabric estate could do better, what was fixed and what it could save, shared with everyone on your optimization lakehouse. ",
    learnMore("optimize-preview"));
  // Living Experience (home-hero.js, Preview): Chris's header art with the page's name on its sky. The
  // shared-lakehouse line and its setup buttons stay under it, buttons at the right.
  const hero = typeof pageHero === "function" ? pageHero("optimize", "Optimize ", { tag: previewTag() }) : null;
  setView(h("div", { class: hero ? "page optimize living-head" : "page optimize" },
    hero ? [hero, h("div", { class: "page-head" }, h("div", {}, band, sync, intro), actions)]
      : h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Optimize ", previewTag()), band, sync, intro), actions),
    h("div", { class: "subtabs", role: "tablist", "aria-label": "Optimize views" }, OPTIMIZE_TABS.filter(([id]) => id !== "assessment" || previewShown()).map(([id, label]) =>
      h("button", { class: `tab${optimizePage.tab === id ? " active" : ""}`, role: "tab", "aria-selected": optimizePage.tab === id ? "true" : "false",
        onclick: () => { optimizePage.tab = id; render(); } }, label))),
    h("div", { class: "row mesh-view-row" }, h("span", { class: "spacer" }), btn("Refresh", "sync", () => render(), "tool outline")),
    body));
  // Cost and savings doesn't need the shared lakehouse: it reads this PC's runs.
  if (optimizePage.tab === "cost") {
    body.append(costPanel(), previewShown() ? databricksCostSection() : "",
      previewShown() ? snowflakeCreditsSection() : "", previewShown() ? platformCompareSection() : "");
  }
  // Settings history reads the central lakehouse's fdcap_ and fdten_ tables itself.
  if (optimizePage.tab === "settings") body.append(settingsHistoryPanel());
  // Assessment reads straight from Fabric, no lakehouse needed: Excellence (optimize-excellence.js) first,
  // then Opportunities (optimize-assess.js) and Gaps.
  if (optimizePage.tab === "assessment") optimizeExcellenceTabs(body);
  const status = await rpc("optimize_status").catch(() => null);
  if (state.view !== "optimize" || !band.isConnected) return;
  const [line, buttons] = optimizeBand(status);
  band.replaceChildren(...line);
  const synced = status?.allowed && status.active ? optimizeSyncLine(status.outbox) : null;
  sync.hidden = !synced;
  sync.replaceChildren(...(synced || []));
  actions.replaceChildren(...buttons);
  actions.classList.toggle("optimize-setup", !!status?.allowed && !status.active);
  if (OPTIMIZE_OWN_TABS.includes(optimizePage.tab)) return;
  if (!status?.active) {
    const note = h("p", { class: "muted-text" }, status && !status.allowed
      ? "Your organization has turned off shared optimization lakehouses. Ask IT to change allow_optimize_lakehouse in Group Policy or the policy file."
      : "Connect an optimization lakehouse to see what every KratosForge installation found, and act on it together. One lakehouse holds what every installation finds, fixes and saves, and your organization usually needs only one. Cost and savings works without one.");
    // Overview still acts on what this PC's own Estate X-ray found (AF-5).
    if (optimizePage.tab === "overview") fill(body, optimizeLocalCard(), note);
    else fill(body, note);
    return;
  }
  fill(body, h("p", { class: "muted-text" }, "Reading shared results..."));
  const [findings, recs, dash] = await Promise.all([
    rpc("optimize_findings"),
    rpc("optimize_recommendations", { include_closed: optimizePage.tab === "opportunities" && optimizePage.closed }),
    // OPT-005: Overview's figures. Without them the page still lists the findings.
    optimizePage.tab === "overview" ? rpc("optimize_dashboard").catch(() => null) : null,
  ]).catch((err) => { if (body.isConnected) fill(body, h("p", { class: "muted-text" }, friendlyError(err).text)); return [null, null, null]; });
  if (!findings || state.view !== "optimize" || !body.isConnected) return;
  const writable = status.active.access === "write";
  if (optimizePage.tab === "overview") fill(body, ...optimizeDashboard(dash), ...optimizeOverview(findings, recs, writable, !!dash));
  else fill(body, ...optimizeOpportunities(findings, recs, writable));
}

// The line under the title (which lakehouse this PC shares results through) and the page's buttons
// (how to set one up), as [line, buttons].
function optimizeBand(status) {
  if (!status) return [["Optimize's settings can't be read until the local engine is running."], []];
  if (!status.allowed) return [["Shared optimization lakehouses are turned off by your organization. Cost and savings still shows this PC's figures."], []];
  const c = status.active;
  if (!c) {
    return [["Results from this PC only · not shared with your team yet"],
      [btn("Connect to a lakehouse", null, () => optimizeConnectFlow(), "tool outline"),
        btn("Create a lakehouse", "add", () => optimizeCreateFlow(), "tool outline")]];
  }
  const access = { write: "Read and write", read: "Read only", none: "No access" }[c.access] || c.access;
  return [["Shared through lakehouse ", h("b", {}, c.lakehouse_name || c.lakehouse_id), c.workspace_name ? ` in ${c.workspace_name}` : "", ` · ${access}`],
    [btn("Lakehouses", "settings", () => { state.settingsTab = "general"; go("settings"); }, "tool outline")]];
}

// Under the band, for a connected lakehouse (PR-OPT-006, mockup approved 2026-11-03): whether everything
// this PC wrote reached the lakehouse, what waits on this PC because it couldn't, and what was dropped.
// Nothing sends from here: waiting results go with the next scan or share, or a connect or switch.
function optimizeSyncLine(o) {
  if (!o) return null;
  const details = h("a", { href: "#", onclick: (e) => { e.preventDefault(); optimizeSyncDetails(o); } }, "Details");
  if (o.pending) {
    return [h("span", { class: "pill-s wrn" }, "Waiting on this PC"), " ",
      `${o.pending} result${o.pending === 1 ? "" : "s"} (${o.pending_rows} row${o.pending_rows === 1 ? "" : "s"}) couldn't reach the lakehouse`,
      o.last_error ? `: ${o.last_error}` : "", ". They go with the next scan, or when you connect again. ", details];
  }
  if (o.dropped) {
    return [h("span", { class: "pill-s fail" }, `${o.dropped} dropped`), " ",
      "Older than 30 days or over the 200-item limit before the lakehouse could be reached. Run the X-ray again to record them. ", details];
  }
  if (o.last_sync) return ["Everything from this PC is in the lakehouse · last sent ", when(o.last_sync)];
  return null;
}

function optimizeSyncDetails(o) {
  const row = (label, value) => [h("span", { class: "muted-text" }, label), h("span", {}, value)];
  showDialog("Sync with the lakehouse", h("div", {},
    h("div", { class: "optimize-sync-grid" },
      ...row("Waiting", o.pending ? [`${o.pending} result${o.pending === 1 ? "" : "s"}, ${o.pending_rows} rows, oldest `, when(o.oldest)] : "Nothing"),
      ...row("Last sent", o.last_sync ? when(o.last_sync) : "Not yet"),
      ...row("Last error", o.last_error ? `${o.last_error} (secrets removed)` : "None"),
      ...row("Dropped", String(o.dropped || 0))),
    h("p", { class: "muted-text small" }, "Nothing sends in the background. Waiting results never count in Overview's totals until they're in the lakehouse.")),
  [btn("Close", null, () => closeDialog(), "tool outline")]);
}

// Before a shared lakehouse is connected: this PC's last Estate X-ray findings, most severe first,
// each with the fix the X-ray already offers (xray.js). It reads the saved scan and never starts one.
const OPTIMIZE_LOCAL_LIMIT = 5;
const XRAY_IMPACT = { high: "High", medium: "Medium", low: "Low" };

function optimizeLocalCard() {
  const box = h("section", { class: "card pad optimize-local" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Recommended improvements")),
    h("p", { class: "muted-text" }, state.user ? "Reading this PC's last Estate X-ray scan..."
      : "Sign in and scan with the Estate X-ray on Home, and what it finds shows here with a fix for each."));
  if (state.user) loadOptimizeLocal(box);
  return box;
}

async function loadOptimizeLocal(box) {
  const res = await rpc("xray", { refresh: false, auto: false }).catch(() => null);
  if (!box.isConnected) return;
  drawOptimizeLocal(box, res);
}

function drawOptimizeLocal(box, res) {
  const result = res?.result;
  const rank = { high: 0, medium: 1, low: 2 };
  const all = (result?.findings || []).filter((f) => !f.fixed);
  const dismissed = all.filter((f) => f.dismissed);
  const open = all.filter((f) => !f.dismissed || optimizePage.localDismissed).sort((a, b) => rank[a.severity] - rank[b.severity]);
  const redraw = () => drawOptimizeLocal(box, res);
  const home = (label) => btn(label, null, () => go("home"), "tool link small");
  fill(box,
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Recommended improvements"),
      result ? h("span", { class: "muted-text small" }, "From this PC's last Estate X-ray scan, ", when(result.scanned)) : null),
    !res ? h("p", { class: "muted-text" }, "This PC's Estate X-ray couldn't be read just now.")
      : !result ? h("p", { class: "muted-text" }, "No Estate X-ray scan on this PC yet. ", home("Scan on Home"))
      : !open.length ? h("p", { class: "muted-text" }, "Nothing needs attention in the last scan.")
      : h("table", { class: "list" },
        h("thead", {}, h("tr", {}, ["Improvement", "Impact", "Effort", "State", ""].map((c) => h("th", {}, c)))),
        h("tbody", {}, open.slice(0, OPTIMIZE_LOCAL_LIMIT).map((f, i) => h("tr", { "data-finding": f.id },
          h("td", {}, h("b", {}, f.title), h("div", { class: "muted-text small" }, f.detail),
            xrayWhere(f) ? h("div", { class: "muted-text small" }, xrayWhere(f)) : null),
          h("td", {}, XRAY_IMPACT[f.severity] || ""),
          h("td", { title: f.effort === "Low" ? "One button that asks first, then runs in Fabric" : "Steps you take yourself" }, f.effort || ""),
          h("td", {}, f.dismissed ? h("span", { title: f.dismissed.reason || "" }, "Dismissed")
            : f.fix?.state === "submitted" ? "Fix submitted" : f.fix?.state === "failed" ? "Fix didn't finish" : "Open"),
          h("td", { class: "n" }, f.dismissed ? btn("Reopen", null, () => optimizeLocalDismiss(f, true, box), "tool outline small")
            : f.fix?.state === "submitted" ? null
            : [xrayAction(f, redraw, res, { small: true, solid: i === 0 }),
              btn("Dismiss...", null, () => optimizeLocalDismiss(f, false, box), "tool link small")]))))),
    dismissed.length ? h("label", { class: "check small" }, h("input", { type: "checkbox", checked: !!optimizePage.localDismissed,
      onchange: (e) => { optimizePage.localDismissed = e.target.checked; redraw(); } }), `Show dismissed (${dismissed.length})`) : null,
    open.length > OPTIMIZE_LOCAL_LIMIT ? home(`All ${open.length} in the Estate X-ray on Home`) : null);
}

// Dismissing one of this PC's findings asks why and is kept on this PC only (OPT-010): it stays
// dismissed when the next scan finds it again, until it is reopened. Nothing changes in Fabric.
async function optimizeLocalDismiss(f, reopen, box) {
  let reason = "";
  if (!reopen) {
    reason = await new Promise((resolve) => {
      const input = h("input", { maxlength: "500", placeholder: "For example: the table is retired next month" });
      showDialog("Dismiss this improvement?", h("div", {},
        h("p", { class: "text" }, "It's hidden from this list on this PC, with your reason, and stays dismissed when the next scan finds it again. You can reopen it. Nothing changes in Fabric."),
        h("label", { class: "field" }, "Why", input)), [
        btn("Cancel", null, () => { closeDialog(); resolve(null); }, "tool outline"),
        btn("Dismiss", null, () => { closeDialog(); resolve(input.value.trim()); }, "tool primary")]);
    });
    if (reason === null) return;
  }
  const done = await attempt(() => rpc("xray_dismiss", { finding_id: f.id, reason, reopen }), "Could not update the improvement");
  if (done) { toast(reopen ? "Reopened" : "Dismissed on this PC"); loadOptimizeLocal(box); }
}

// Findings by fingerprint, so a recommendation can show what it is about.
function optimizeFindingIndex(findings) {
  return Object.fromEntries((findings || []).map((f) => [f.fingerprint, f]));
}

// OPT-005 (mockup approved 2026-12-21): work done in the last 30 days, then savings grouped by how sure
// they are. Groups are never added together and no total crosses them; Measured and Estimated say why
// they're empty instead of showing 0. Every figure with rows behind it opens its evidence.
const OPT_UNITS = { cu_hours: "CU h", cu_seconds: "CU s", seconds: "s", percent: "%", count: "" };
const optWords = (s) => String(s || "other").replace(/_/g, " ");
const optFigure = (t) => `${Number(t.value).toLocaleString(undefined, { maximumFractionDigits: 2 })}${OPT_UNITS[t.unit] === "" ? "" : ` ${OPT_UNITS[t.unit] ?? t.unit}`}`;

function optimizeBreakdown(list, rest = "other") {
  if (!list?.length) return null;
  const top = list.slice(0, 2).map((x) => `${x.count} ${optWords(x.name)}`);
  const more = list.slice(2).reduce((n, x) => n + x.count, 0);
  return [...top, more ? `${more} ${rest}` : null].filter(Boolean).join(" · ");
}

function optimizeDashboard(dash) {
  if (!dash) return [];
  const w = dash.work;
  const s = dash.savings;
  const tile = (label, value, note) => h("div", { class: "cmp-stat" }, h("span", { class: "v" }, String(value)), h("span", { class: "k" }, label),
    note ? h("span", { class: "k" }, note) : null);
  const proveLink = () => docLink("prove/how-proofs-work.md", "How to start a baseline");
  const group = (cls, title, emptyHead, emptyWhy, note) => {
    const g = s[cls];
    const box = h("div", { class: `opt-saving ${cls}` }, h("span", { class: `pill-s ${cls === "measured" ? "pass" : "info"}` }, title));
    if (!g.rows) {
      box.append(...[h("b", { class: "opt-saving-v muted" }, emptyHead), h("p", { class: "muted-text small" }, emptyWhy), optimizeLeftOut(g), proveLink()].filter(Boolean));
      return box;
    }
    box.append(...[h("b", { class: "opt-saving-v" }, g.totals.length ? g.totals.map(optFigure).join(" · ") : "Percentages, shown row by row"),
      h("p", { class: "muted-text small" }, note(g)), optimizeLeftOut(g),
      btn("Evidence", null, () => optimizeSavingEvidence(cls, title, g), "tool link small")].filter(Boolean));
    return box;
  };
  const count = (cls, title, value, text) => h("div", { class: `opt-saving ${cls}` }, h("span", { class: "pill-s neu" }, title),
    h("b", { class: "opt-saving-v" }, String(value)), h("p", { class: "muted-text small" }, text));
  return [
    h("section", { class: "card pad opt-work" },
      h("h2", {}, "Work done ", h("span", { class: "muted-text small" }, `Last ${w.days} days`)),
      h("div", { class: "cmp-stats" },
        tile("Open findings", w.open_findings, optimizeBreakdown(w.open_by_rule)),
        tile("Fixed", w.fixed, optimizeBreakdown(w.fixed_by_kind)),
        tile("Dismissed", w.dismissed, w.dismissed ? "each with a reason" : null),
        tile("Installations reporting", w.installations, w.last_analysis ? `last analysis ${relTime(w.last_analysis)}` : null))),
    h("section", { class: "card pad opt-savings" },
      h("h2", {}, "Savings, by how sure we are"),
      h("div", { class: "opt-saving-grid" },
        group("measured", "Measured", "Not measured yet", "Needs a measured Fabric CU baseline and a measured run to compare with.",
          (g) => `From ${g.rows} measured row${g.rows === 1 ? "" : "s"}.`),
        group("estimated", "Estimated", "Not estimated yet", "Needs measured Fabric runs of the same workload to calibrate from.",
          (g) => `Calibrated, from ${g.rows} row${g.rows === 1 ? "" : "s"}.`),
        count("potential", "Potential", s.potential.recommendations, "recommendations not yet applied. Not a saving until applied and measured."),
        count("unknown", "Unknown", s.unknown.fixes, "fixes with no baseline. Their effect isn't known.")),
      h("p", { class: "muted-text small" }, "Figures in different groups are never added together. ",
        docLink("finops/cost-evidence.md#the-four-classifications", "How savings are classified"))),
  ];
}

// Rows a group's figure leaves out: corrected or reversed in the ledger, or an earlier period of a
// workload measured again. Nothing when none were.
function optimizeLeftOut(g) {
  const { corrected = 0, older = 0 } = g.left_out || {};
  const parts = [corrected ? `${corrected} corrected or reversed` : null, older ? `${older} replaced by a later measurement` : null].filter(Boolean);
  return parts.length ? h("p", { class: "muted-text small" }, `Left out: ${parts.join(", ")}.`) : null;
}

// A figure's evidence: the rows behind it, with method and assumptions as stored.
function optimizeSavingEvidence(cls, title, g) {
  const cell = (v) => h("td", {}, v == null || v === "" ? "" : String(v));
  showDialog(`${title}: ${g.totals.length ? g.totals.map(optFigure).join(" · ") : "percentages, shown row by row"}`, h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Rows behind this figure" },
    h("p", { class: "muted-text small" }, `From fdopt_savings, classification ${title} · ${g.rows} row${g.rows === 1 ? "" : "s"}`),
    g.evidence.some((e) => e.stored_as && e.stored_as !== cls)
      ? h("p", { class: "muted-text small" }, "Rows marked Measured that lack a baseline or compared runs are shown here as Estimated.") : null,
    g.evidence.some((e) => e.unit === "percent") ? h("p", { class: "muted-text small" }, "Percentages are shown on their rows and never added up.") : null,
    h("table", { class: "list" },
      h("thead", {}, h("tr", {}, ["Workload", "Figure", "Method", "Runs (baseline, compared)", "Period", "Assumptions"].map((c) => h("th", {}, c)))),
      h("tbody", {}, g.evidence.map((e) => h("tr", {}, cell(e.workload_key), cell(optFigure(e)), cell(e.method),
        cell(e.baseline_runs != null || e.compared_runs != null ? `${e.baseline_runs ?? "?"}, ${e.compared_runs ?? "?"}` : ""),
        cell([e.period_start, e.period_end].filter(Boolean).map((d) => dateText(d)).join(" to ")), cell(e.assumptions)))))),
  [btn("Close", null, () => closeDialog(), "tool outline")]);
}

function optimizeOverview(findings, recs, writable, dashboard = false) {
  const open = recs.filter((r) => r.state === "open" || r.state === "accepted");
  const bySev = (s) => findings.filter((f) => f.severity === s).length;
  const tile = (label, value, note) => h("div", { class: "cmp-stat" }, h("span", { class: "v" }, String(value)), h("span", { class: "k" }, label),
    note ? h("span", { class: "k" }, note) : null);
  return [
    dashboard ? null : h("div", { class: "cmp-stats" },
      tile("Problems found", findings.length, `${bySev("high")} high, ${bySev("medium")} medium`),
      tile("Open improvements", open.length, `${open.filter((r) => r.state === "accepted").length} accepted`),
      tile("Seen again and again", findings.filter((f) => f.occurrences > 1).length, "in more than one analysis")),
    h("section", { class: "card pad" },
      h("div", { class: "row" }, h("h2", { class: "grow" }, "Recommended improvements"),
        open.length > 5 ? btn(`All ${open.length}`, null, () => { optimizePage.tab = "opportunities"; render(); }, "tool link small") : null),
      open.length ? optimizeRecTable(open.slice(0, 5), optimizeFindingIndex(findings), writable)
        : h("p", { class: "muted-text" }, findings.length ? "Nothing open: every recommendation has been acted on."
          : "Nothing found yet. Results appear here once an installation records an analysis.")),
    h("p", { class: "muted-text small" }, "Cost figures are under Cost and savings, each badged Measured, Estimated, Scenario or Unknown with how it was worked out."),
  ];
}

function optimizeOpportunities(findings, recs, writable) {
  const index = optimizeFindingIndex(findings);
  return [
    h("div", { class: "row" },
      h("label", { class: "check" }, h("input", { type: "checkbox", checked: optimizePage.closed ? true : null,
        onchange: (e) => { optimizePage.closed = e.target.checked; render(); } }), "Show dismissed and verified"),
      h("span", { class: "spacer" }),
      btn("How each fix works", "help", () => openXrayDoc(null), "tool link small")),
    recs.length ? optimizeRecTable(recs, index, writable)
      : h("p", { class: "muted-text" }, "No recommendations yet."),
  ];
}

function optimizeRecTable(recs, index, writable) {
  return h("table", { class: "list" },
    h("thead", {}, h("tr", {}, ["Improvement", "Impact", "Effort", "State", ""].map((c) => h("th", {}, c)))),
    h("tbody", {}, recs.map((r) => {
      const f = index[r.fingerprint] || {};
      return h("tr", {},
        h("td", {}, h("b", {}, f.title || r.kind), h("div", { class: "muted-text small" },
          [f.target, r.reason].filter(Boolean).join(" · ") || r.artifact_key)),
        h("td", {}, r.impact || ""), h("td", {}, r.effort || ""),
        h("td", {}, REC_STATE[r.state] || r.state, r.state_reason ? h("div", { class: "muted-text small" }, r.state_reason) : null),
        h("td", { class: "n" }, writable ? (REC_MOVES[r.state] || []).map(([to, label]) =>
          btn(label, null, () => optimizeMove(r, to), "tool outline small")) : null));
    })));
}

// Moving a recommendation on is shared with everyone on the lakehouse; dismissing asks why.
async function optimizeMove(rec, to) {
  let reason = "";
  if (to === "dismissed") {
    reason = await new Promise((resolve) => {
      const input = h("input", { maxlength: "500", placeholder: "For example: the table is retired next month" });
      showDialog("Dismiss this improvement?", h("div", {},
        h("p", { class: "text" }, "Everyone using this lakehouse sees it as dismissed, with your reason, and it stays dismissed when it's found again. Anyone can reopen it."),
        h("label", { class: "field" }, "Why", input)), [
        btn("Cancel", null, () => { closeDialog(); resolve(null); }, "tool outline"),
        btn("Dismiss", null, () => { closeDialog(); resolve(input.value.trim()); }, "tool primary")]);
    });
    if (reason === null) return;
  }
  const done = await attempt(() => rpc("optimize_set_recommendation", { recommendation_id: rec.recommendation_id, state: to, reason }),
    "Could not update the recommendation");
  if (done) {
    toast(`Marked ${(REC_STATE[to] || to).toLowerCase()}`);
    if (to === "applied") forgeEvent("optimize.recommendation.applied", document.getElementById("toast"));  // motion.js
    render();
  }
}

// ---------- create, connect and manage lakehouses ----------

async function optimizeCreateFlow() {
  const workspaces = await loadWorkspaces();
  if (!workspaces?.length) { toast("Sign in and open a workspace first", true); return; }
  const ws = await pickWorkspace(workspaces, { title: "Create an optimization lakehouse",
    note: "Pick a workspace everyone who shares results can reach, such as your platform workspace. Readers need Read all data on the lakehouse; writers need Contributor on the workspace." });
  if (!ws) return;
  const status = await rpc("optimize_status").catch(() => ({ default_name: "FabricDesktop_Central" }));
  const name = await new Promise((resolve) => {
    const input = h("input", { value: status.default_name, spellcheck: "false" });
    showDialog("Create an optimization lakehouse", h("div", {},
      h("label", { class: "field" }, "Name", input),
      h("p", { class: "text" }, `This creates a lakehouse in ${ws.displayName}, adds Optimize's tables (all named fdopt_) and connects this PC. It uses a little OneLake storage and capacity as results are written.`)), [
      btn("Cancel", null, () => { closeDialog(); resolve(null); }, "tool outline"),
      btn("Create", null, () => { closeDialog(); resolve(input.value.trim()); }, "tool primary")]);
  });
  if (!name) return;
  toast(`Creating ${name}...`);
  const res = await attempt(() => rpc("optimize_create", { workspace_id: ws.id, name, workspace_name: ws.displayName }), "Could not create the lakehouse");
  if (res) { toast(`${name} is ready: ${res.access.message}`); render(); }
}

async function optimizeConnectFlow() {
  const workspaces = await loadWorkspaces();
  if (!workspaces?.length) { toast("Sign in and open a workspace first", true); return; }
  const ws = await pickWorkspace(workspaces, { title: "Connect to an optimization lakehouse" });
  if (!ws) return;
  const found = await attempt(() => rpc("optimize_discover", { workspace_id: ws.id }), "Could not list the lakehouses");
  if (!found) return;
  const ours = found.filter((l) => l.optimize);
  const others = found.filter((l) => !l.optimize);
  const pick = await new Promise((resolve) => {
    const row = (l) => h("tr", {},
      h("td", {}, h("b", {}, l.lakehouse_name), l.error ? h("div", { class: "muted-text small" }, l.error)
        : !l.optimize && l.other_tables ? h("div", { class: "muted-text small" }, `${l.other_tables} other tables, left untouched`) : null),
      h("td", { class: "n" }, l.error ? null : btn("Connect", null, () => { closeDialog(); resolve(l); }, l.optimize ? "tool primary small" : "tool outline small")));
    showDialog(`Lakehouses in ${ws.displayName}`, h("div", { class: "scroll" },
      ours.length ? h("table", { class: "list" }, h("tbody", {}, ours.map(row)))
        : h("p", { class: "text" }, "No optimization lakehouse in this workspace yet."),
      others.length ? h("details", {}, h("summary", {}, `Other lakehouses (${others.length})`),
        h("p", { class: "muted-text small" }, "Optimize can add its own tables beside the ones already there. It asks first and never changes theirs."),
        h("table", { class: "list" }, h("tbody", {}, others.map(row)))) : null),
    [btn("Cancel", null, () => { closeDialog(); resolve(null); }, "tool outline")]);
  });
  if (!pick) return;
  const args = { workspace_id: ws.id, lakehouse_id: pick.lakehouse_id, workspace_name: ws.displayName, lakehouse_name: pick.lakehouse_name };
  let res = await attempt(() => rpc("optimize_connect", args), "Could not connect");
  if (res?.needs_confirmation) {
    const i = res.inspection;
    const ok = await confirmDialog(`Set up Optimize in ${pick.lakehouse_name}?`,
      `${i.message} This adds ${i.adds.length} table${i.adds.length === 1 ? "" : "s"} named fdopt_ and changes nothing else.`, "Set up and connect");
    if (!ok) return;
    res = await attempt(() => rpc("optimize_connect", { ...args, initialize: true }), "Could not set it up");
  }
  if (res?.connected) { toast(res.access.message); render(); }
}

// Settings > Optimize lakehouses. With one lakehouse it is one line.
async function optimizeSettingsSection() {
  const s = await rpc("optimize_status").catch(() => null);
  if (!s) return null;
  const section = h("section", { class: "card pad" }, h("h2", {}, "Optimize lakehouses ", previewTag()));
  if (!s.allowed) {
    section.append(h("p", { class: "muted-text small" }, "Your organization has turned off shared optimization lakehouses. Ask IT to change allow_optimize_lakehouse in Group Policy or the policy file."));
    return section;
  }
  const access = { write: "Read and write", read: "Read only", none: "No access" };
  const line = (c) => {
    const active = s.active?.lakehouse_id === c.lakehouse_id;
    const name = c.lakehouse_name || "this lakehouse";
    const chip = c.check && OPT_CHECK_CHIP[c.check.state];
    const p = c.pending || {};
    const older = c.check ? ["upgrade", "incomplete"].includes(c.check.state)
      : Boolean(c.schema_version && s.app_schema_version && c.schema_version < s.app_schema_version);
    const pendingText = p.pending
      ? [`${p.pending_rows} row${p.pending_rows === 1 ? "" : "s"} in ${p.pending} batch${p.pending === 1 ? "" : "es"} ${p.pending_rows === 1 ? "is" : "are"} waiting to send.`,
        p.last_error ? `Last error at ${dateTimeText(p.last_error_at)}: ${p.last_error}` : null].filter(Boolean).join(" ")
      : `Nothing waiting to send.${p.last_sync ? ` Last sent ${dateTimeText(p.last_sync)}` : ""}`;
    return h("div", { class: "setting opt-lakehouse", "data-lakehouse": c.lakehouse_id },
      h("div", { class: "setting-text" }, h("b", {}, c.lakehouse_name || c.lakehouse_id, active && s.connections.length > 1 ? " (active)" : ""),
        h("div", { class: "muted-text small" }, [c.workspace_name, access[c.access] || c.access, c.schema_version ? `schema ${c.schema_version}` : null].filter(Boolean).join(" · ")),
        c.check ? h("div", { class: "small opt-check" }, chip ? h("span", { class: `pill-s ${chip[1]}` }, chip[0]) : null,
          `${c.check.message}${c.checked_at ? ` Checked ${relTime(c.checked_at)}.` : ""}`) : null,
        h("div", { class: "muted-text small opt-pending" }, pendingText)),
      h("div", { class: "setting-control row" },
        p.pending ? btn("Discard…", null, () => optimizeDiscardPending(c, p), "tool outline small") : null,
        older ? btn("Upgrade…", null, () => optimizeUpgradeFlow(c), "tool outline small") : null,
        active ? null : btn("Make active", null, async () => {
          if (await attempt(() => rpc("optimize_switch", { lakehouse_id: c.lakehouse_id }), "Couldn't switch")) render();
        }, "tool outline small"),
        btn("Check", null, async () => {
          const res = await attempt(() => rpc("optimize_connect", { workspace_id: c.workspace_id, lakehouse_id: c.lakehouse_id,
            workspace_name: c.workspace_name, lakehouse_name: c.lakehouse_name }), "Couldn't check the lakehouse");
          if (res?.needs_confirmation) toast(res.inspection.message);
          else if (res) { toast(res.access.message); render(); }
        }, "tool outline small"),
        btn("Disconnect…", null, async () => {
          if (!(await confirmDialog(`Disconnect ${name}?`,
            "This PC stops writing to it. Its data stays, and everyone else connected keeps using it. You can connect again at any time.", "Disconnect"))) return;
          if (await attempt(() => rpc("optimize_disconnect", { lakehouse_id: c.lakehouse_id }), "Couldn't disconnect")) render();
        }, "tool outline small")));
  };
  if (s.connections.length) {
    const checkAll = btn("Check all", null, async () => {
      checkAll.disabled = true;
      const res = await attempt(() => rpc("optimize_check_all"), "Couldn't check the lakehouses");
      checkAll.disabled = false;
      if (res) { toast(`Checked ${res.results.length} lakehouse${res.results.length === 1 ? "" : "s"}. Nothing was written to them.`); render(); }
    }, "tool outline small");
    const head = section.querySelector("h2");
    const wrap = h("div", { class: "opt-lakehouses-head" });
    head.replaceWith(wrap);
    wrap.append(head, checkAll);
  }
  const label = h("input", { value: s.label || "", maxlength: "80", placeholder: "For example: Build server" });
  section.append(
    h("p", { class: "muted-text small" }, "This PC writes its findings, fixes and savings to the active lakehouse. ", learnMore("optimize-preview")),
    ...(s.connections.length ? s.connections.map(line) : [h("p", { class: "muted-text small" }, "Not connected to an optimization lakehouse.")]),
    h("div", { class: "row" },
      btn("Connect to a lakehouse", null, () => optimizeConnectFlow(), "tool outline"),
      btn("Create a lakehouse", "add", () => optimizeCreateFlow(), "tool outline")),
    h("details", {}, h("summary", {}, "Advanced"),
      settingRow("Installation ID", "A random id made on this PC, not tied to you or your account. Everyone who can read the lakehouse sees it on the rows this PC writes.",
        h("div", { class: "row" }, h("span", { class: "mono" }, s.installation_id), btn("New installation ID", null, async () => {
          if (!(await confirmDialog("Use a new installation ID?", "Rows already written keep the old ID. New rows use the new one.", "Use a new ID"))) return;
          if (await attempt(() => rpc("optimize_new_installation_id"), "Could not reset the ID")) render();
        }, "tool outline small"))),
      settingRow("Name this installation", "Optional. Everyone with access to the lakehouse sees it.",
        h("div", { class: "row" }, label, btn("Save", null, async () => {
          if (await attempt(() => rpc("optimize_set_label", { label: label.value.trim() }), "Could not save the name")) toast("Saved");
        }, "tool outline small")))));
  return section;
}

// OPT-007: each lakehouse's last Check all result, as a pill beside its message.
const OPT_CHECK_CHIP = {
  ready: ["Checked", "pass"], upgrade: ["Older schema", "wrn"], incomplete: ["Setup unfinished", "wrn"],
  newer: ["Read only", "neu"], conflict: ["Can't use", "fail"], no_access: ["No access", "fail"], error: ["Couldn't check", "wrn"],
};

// Upgrade asks first and lists exactly what it adds; it never removes or changes data.
async function optimizeUpgradeFlow(c) {
  const plan = await attempt(() => rpc("optimize_upgrade_plan", { lakehouse_id: c.lakehouse_id }), "Couldn't read the lakehouse");
  if (!plan) return;
  if (!plan.upgradable) { toast(plan.message); render(); return; }
  const name = plan.lakehouse_name || c.lakehouse_name || "this lakehouse";
  const go = await new Promise((resolve) => {
    const items = [
      ...plan.add_tables.map((t) => h("li", {}, "Table ", h("span", { class: "mono" }, t), " (new)")),
      ...Object.entries(plan.add_columns).map(([t, cols]) => h("li", {}, "Columns ", h("span", { class: "mono" }, cols.join(", ")), " on ", h("span", { class: "mono" }, t))),
      h("li", {}, "A row in ", h("span", { class: "mono" }, "fdopt_schema_version"), " and ", h("span", { class: "mono" }, "fdopt_audit"))];
    showDialog(`Upgrade ${name} to schema ${plan.to}?`, h("div", { class: "opt-upgrade" },
      h("p", { class: "text" }, "This adds to the lakehouse. It doesn't remove or change any data:"),
      h("ul", {}, items),
      h("p", { class: "muted-text small" }, "Other installations on an older version keep reading it. They can't write the new columns until they update.")), [
      btn("Cancel", null, () => { closeDialog(); resolve(false); }, "tool outline"),
      // resolve before closeDialog, which runs the close handler below
      btn(`Upgrade to schema ${plan.to}`, null, () => { resolve(true); closeDialog(); }, "tool primary")], () => resolve(false));
  });
  if (!go) return;
  const res = await attempt(() => rpc("optimize_upgrade", { lakehouse_id: c.lakehouse_id, approve: true, confirm: plan.confirm }), "Couldn't upgrade the lakehouse");
  if (res) { toast(`${name} is at schema ${res.schema_version}. ${res.access.message}`); render(); }
}

// Discard drops only this PC's unsent rows for the lakehouse; nothing already in it changes.
async function optimizeDiscardPending(c, p) {
  const name = c.lakehouse_name || "this lakehouse";
  const rows = `${p.pending_rows} row${p.pending_rows === 1 ? "" : "s"}`;
  if (!(await confirmDialog(`Discard ${rows} waiting to send to ${name}?`,
    "These are findings, fixes and runs this PC recorded while the lakehouse couldn't be reached. They haven't been sent, and once you discard them they're gone. What's already in the lakehouse doesn't change.",
    `Discard ${rows}`, { danger: true }))) return;
  const res = await attempt(() => rpc("optimize_discard_pending", { lakehouse_id: c.lakehouse_id, approve: true, confirm: p.confirm }), "Couldn't discard the rows");
  if (res) { toast(`Discarded ${res.rows ?? 0} row${res.rows === 1 ? "" : "s"}`); render(); }
}

registerFeature({
  id: "optimize", preview: true,
  rail: { label: "Optimize", icon: "gauge", order: 60 },
  views: { optimize: renderOptimize },
  commands: [
    { label: "Optimize", icon: "gauge", keywords: "improvements recommendations findings savings", preview: true, run: () => { optimizePage.tab = "overview"; go("optimize"); } },
    { label: "Cost and savings", icon: "gauge", keywords: "cost capacity cu spend saved avoided monitor", preview: true, run: () => { optimizePage.tab = "cost"; go("optimize"); } },
    { label: "Create an optimization lakehouse", icon: "add", keywords: "optimize shared lakehouse set up", preview: true, run: () => optimizeCreateFlow() },
    { label: "Connect to an optimization lakehouse", icon: "onelake", keywords: "optimize shared lakehouse set up", preview: true, run: () => optimizeConnectFlow() },
  ],
});

// ---------- Settings history (item 30) ----------
// What tenant and capacity settings were at each read, and what changed between two reads, from the
// central lakehouse's fdten_ (Enterprise readiness) and fdcap_ (FinOps) tables. The page only reads;
// the buttons each read Fabric once and add rows. Who changed a setting, and exactly when, aren't known.

// busy: the read running now, so a second press while the first is still checking the lakehouse
// (several seconds over OneLake) neither queues another read nor opens another dialog.
// lakehouse: the active central lakehouse's id, which the setup answer below is remembered for.
const settingsHistoryPage = { scope: "all", overrides: false, busy: null, lakehouse: null };
const SH_SETUP_KEY = "fd.settingsHistory.setup";

// The setup a person turned down with Cancel, remembered on this PC for one lakehouse: the page then
// offers "Set up history" inline, and a read button asks no more until it is set up.
// Only the two reads are kept or replayed from storage, never their params (Set up history uses the
// Include capacity overrides box as it is now); with no known
// lakehouse (optimize_status failed) nothing is remembered, so the dialog asks next time.
const SH_SETUP_METHODS = { capacity_settings_read: "Capacities", tenant_settings_read: "Tenant settings" };
function settingsHistorySetup(value) {
  const lakehouse = settingsHistoryPage.lakehouse;
  try {
    if (value === null) localStorage.removeItem(SH_SETUP_KEY);
    else if (value && lakehouse && SH_SETUP_METHODS[value.method]) localStorage.setItem(SH_SETUP_KEY, JSON.stringify(value));
    const saved = JSON.parse(localStorage.getItem(SH_SETUP_KEY) || "null");
    if (!lakehouse || !saved || saved.lakehouse !== lakehouse || !SH_SETUP_METHODS[saved.method]) return null;
    return { lakehouse, method: saved.method, label: SH_SETUP_METHODS[saved.method], text: String(saved.text || "") };
  } catch { return null; /* not remembered: the dialog asks again next time */ }
}

function settingsHistoryPanel() {
  const panel = h("div", { class: "settings-history" }, h("p", { class: "muted-text" }, "Reading the settings history..."));
  Promise.all([rpc("tenant_settings_history", {}), rpc("optimize_status").catch(() => null)])
    .then(([hist, status]) => {
      settingsHistoryPage.lakehouse = status?.active?.lakehouse_id || null;
      if (panel.isConnected) fill(panel, ...settingsHistoryBody(hist));
    })
    .catch((err) => { if (panel.isConnected) fill(panel, h("p", { class: "muted-text" }, friendlyError(err).text)); });
  return panel;
}

// Capacity names, from the latest displayName each capacity was seen with. A capacity is named by
// its id until one is known.
function settingsHistoryNames(changes) {
  const names = {};
  for (const c of [...(changes || [])].reverse()) {  // oldest first, so the newest name wins
    if (c.scope_type !== "capacity" || c.setting !== "displayName" || c.new_json === null || c.new_json === undefined) continue;
    try { names[c.scope_id] = JSON.parse(c.new_json); } catch { /* not JSON: keep the id */ }
  }
  return names;
}

// Failed reads since the last good one, newest first, one line per kind of scope: pressing a read
// button again without access adds a row each time, and the warning shouldn't grow with it.
function settingsHistoryGaps(gaps) {
  const out = {};
  for (const g of gaps || []) {  // newest first, as tenant_settings_history returns them
    if (out[g.scope_type]) out[g.scope_type].count += 1;
    else out[g.scope_type] = { ...g, count: 1 };
  }
  return Object.values(out);
}

// The table's rows, filtered: "all", "tenant", "capacity" or one capacity's id.
function settingsHistoryRows(changes, names, scope) {
  return (changes || []).filter((c) => scope === "all" || c.scope_type === scope || c.scope_id === scope).map((c) => ({
    after: c.changed_after,
    by: c.changed_by_time,
    scope: c.scope_type === "tenant" ? "Tenant" : `Capacity ${names[c.scope_id] || c.scope_id}`,
    setting: String(c.setting || "").startsWith("override:") ? `Override: ${c.setting.slice(9)}` : c.setting,
    was: c.old_json ?? null,
    now: c.new_json ?? null,
  }));
}

function settingsHistoryBody(hist) {
  if (!hist?.connected) {
    return [h("p", { class: "muted-text" }, "Connect this PC to a central lakehouse (Settings > Optimize lakehouses) to keep a settings history.")];
  }
  const names = settingsHistoryNames(hist.changes);
  const last = hist.last_read || {};
  const lastRead = (label, iso, note) => h("div", { class: "sh-last" }, h("span", { class: "muted-text small" }, label),
    h("b", {}, iso ? when(iso) : "Never read"), h("span", { class: "muted-text small" }, note));
  const reads = h("section", { class: "card pad" },
    h("div", { class: "row wrap" },
      lastRead("Capacities last read", last.capacity, "The capacities you can see"),
      lastRead("Tenant settings last read", last.tenant, "Fabric administrators only")),
    h("div", { class: "row wrap" },
      btn("Read capacities now", "sync", () => settingsHistoryRead("capacity_settings_read", "Capacities",
        settingsHistoryPage.overrides ? { admin: true } : {}), "tool primary sh-read", shBusy()),
      h("label", { class: "check", title: "Also reads the tenant settings each capacity overrides. Only a Fabric administrator can; anyone else's capacities are still read." },
        h("input", { type: "checkbox", checked: settingsHistoryPage.overrides ? true : null,
          onchange: (e) => { settingsHistoryPage.overrides = e.target.checked; } }),
        "Include capacity overrides (administrators)"),
      btn("Read tenant settings (administrators)", null, () => settingsHistoryRead("tenant_settings_read", "Tenant settings"), "tool outline sh-read", shBusy())),
    h("p", { class: "muted-text small" }, "Anyone who can read the central lakehouse sees this history, including the tenant settings an administrator read."));
  const declined = settingsHistorySetup();
  const setup = declined ? h("div", { class: "card pad sh-setup", role: "status" },
    h("p", { class: "small" }, `The settings history tables aren't set up yet. ${declined.text}`),
    h("div", { class: "row" }, btn("Set up history", null, () => settingsHistoryRead(declined.method, declined.label,
      declined.method === "capacity_settings_read" && settingsHistoryPage.overrides ? { admin: true } : {}, { approve: true }),
    "tool outline sh-read", shBusy()))) : null;
  const failed = settingsHistoryGaps(hist.gaps);
  const gaps = failed.length ? h("div", { class: "card pad sh-gap", role: "status" },
    h("b", {}, (hist.gaps || []).length === 1 ? "One read couldn't be completed" : `${hist.gaps.length} reads couldn't be completed`),
    ...failed.map((g) => h("p", { class: "small" }, `${g.scope_type === "tenant" ? "Tenant settings" : "Capacities"}, `,
      g.count > 1 ? [`${g.count} reads since the last good one, the latest `, when(g.read_at)] : when(g.read_at),
      `: ${g.outcome}. ${g.reason || ""}`)),
    h("p", { class: "small" }, "Changes made while reads fail aren't seen, so this period is a gap, not a quiet one.")) : null;
  const ids = [...new Set((hist.changes || []).filter((c) => c.scope_type === "capacity").map((c) => c.scope_id))];
  const choices = [["all", "Everything"], ["tenant", "Tenant"], ["capacity", "All capacities"], ...ids.map((id) => [id, names[id] || id])];
  if (!choices.some(([v]) => v === settingsHistoryPage.scope)) settingsHistoryPage.scope = "all";
  const rows = settingsHistoryRows(hist.changes, names, settingsHistoryPage.scope);
  const json = (v, none) => (v === null ? h("span", { class: "muted-text" }, none) : h("code", {}, v));
  const table = rows.length ? h("div", { class: "sh-scroll" }, h("table", { class: "list" },
    h("thead", {}, h("tr", {}, ["Changed between", "Scope", "Setting", "Was", "Now"].map((x) => h("th", {}, x)))),
    h("tbody", {}, rows.map((r) => h("tr", {},
      h("td", {}, r.after ? [when(r.after), " and ", when(r.by)] : ["First seen ", when(r.by)]),
      h("td", {}, r.scope), h("td", { class: "mono" }, r.setting),
      h("td", {}, json(r.was, "Not seen before")), h("td", {}, json(r.now, "No longer returned")))))))
    : h("p", { class: "muted-text" }, (hist.changes || []).length ? "No changes for this scope." : "No reads yet. Read capacities to start the history.");
  const changes = h("section", { class: "card pad" },
    h("div", { class: "row wrap" }, h("h2", {}, "Changes"), h("span", { class: "spacer" }),
      h("label", { class: "row" }, "Show ", h("select", { class: "sh-scope",  onchange: (e) => { settingsHistoryPage.scope = e.target.value; render(); } },
        choices.map(([v, label]) => h("option", { value: v, selected: v === settingsHistoryPage.scope ? true : null }, label))))),
    table,
    h("p", { class: "muted-text small" }, "A change was seen between two reads: exactly when it happened, and who made it, aren't known. A capacity you can't see isn't compared, so it's never shown as changed or deleted."));
  return [withHowItWorks(h("div", { class: "sh-stack" }, reads, setup, gaps, changes), howItWorks("optimize.settings", {
    reads: "The settings history tables in your central lakehouse. Read capacities calls Fabric's GET /v1/capacities (Capacity.Read.All), and with Include capacity overrides ticked also GET /v1/admin/capacities/delegatedTenantSettingOverrides (Tenant.Read.All, Fabric administrators only); Read tenant settings calls GET /v1/admin/tenantsettings, which only a Fabric administrator can.",
    changes: "Nothing in Fabric: no tenant or capacity setting is ever changed. Each read adds rows to FabricDesktop_Central: fdcap_snapshot, fdcap_change and fdcap_read for capacities, fdten_snapshot, fdten_change and fdten_read for the tenant. A snapshot row is added only when a value differs from the last one; a read row is added every time, failed reads included. The first read asks before it creates the tables. Writing to OneLake uses capacity; no Fabric job is started.",
    results: "This tab, for everyone who can read the central lakehouse: once an administrator reads the tenant settings, everyone with read access to it sees them. Nothing reads on a schedule.",
    anchor: "optimize-preview",
  }))];
}

const shBusy = () => (settingsHistoryPage.busy ? { disabled: true, "aria-busy": "true" } : {});

// One read at a time: the buttons stay off until it ends, so pressing again while the lakehouse is
// still being checked can't queue a second read or stack a second dialog. The first time, the engine
// says which tables it would create and this asks once before passing approve. Cancel is remembered
// for this lakehouse (settingsHistorySetup): later presses show "Set up history" inline instead of
// the dialog. opts.approve is that inline button, which already showed what it adds. params adds
// admin: true for capacity overrides.
async function settingsHistoryRead(method, label, params = {}, opts = {}) {
  if (settingsHistoryPage.busy) return;
  settingsHistoryPage.busy = method;
  for (const b of document.querySelectorAll(".settings-history .sh-read")) { b.disabled = true; b.setAttribute("aria-busy", "true"); }
  try {
    await settingsHistoryReadOnce(method, label, params, opts);
  } finally {
    settingsHistoryPage.busy = null;
    render();  // even after a throw, so the buttons never stay off
  }
}

async function settingsHistoryReadOnce(method, label, params, opts) {
  let res;
  if (opts.approve) {
    res = await attempt(() => rpc(method, { ...params, approve: true }), `${label} not read`);
  } else try {
    res = await rpc(method, params);
  } catch (err) {
    const raw = String(err?.message || err);
    if (!/Confirm to continue\.$/.test(raw)) { attempt(() => Promise.reject(err), `${label} not read`); return; }
    const text = friendlyError(err).text.replace(/ Confirm to continue\.$/, "");
    if (settingsHistorySetup()) {
      settingsHistorySetup({ lakehouse: settingsHistoryPage.lakehouse, method, text });
      toast("Nothing was read, because the settings history tables aren't in the central lakehouse yet. Choose Set up history on this tab to create them and read.");
      return;
    }
    if (!(await confirmDialog("Create the settings history tables?", text, "Create and read"))) {
      settingsHistorySetup({ lakehouse: settingsHistoryPage.lakehouse, method, text });
      return;
    }
    res = await attempt(() => rpc(method, { ...params, approve: true }), `${label} not read`);
  }
  if (!res) return;
  settingsHistorySetup(null);  // the tables are there now, whoever set them up
  if (res.outcome !== "read") toast(`${label}: ${res.reason || res.outcome}`, true);
  else {
    // The capacities were read even when the overrides weren't; say which, so a gap isn't read as "nothing changed".
    const overrides = !params.admin || res.overrides === "read" ? ""
      : res.overrides === "unreadable" ? "Overrides weren't read: only a Fabric administrator can read them."
      : "Overrides couldn't be read this time.";
    const base = res.changes.length ? `${label} read: ${res.changes.length} change${res.changes.length === 1 ? "" : "s"}` : `${label} read: nothing changed`;
    toast(overrides ? `${base}. ${overrides}` : base, !!overrides);
  }
}
