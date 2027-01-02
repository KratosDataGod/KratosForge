// Academy (Preview, ACD-007/008): certification prep that runs on this PC, from the approved mockup
// (docs/academy/). Six tabs: Home, Path, Practice, Assessments, Readiness and Portfolio, and one exercise
// open at a time in its workspace (Run, Check my work, hints, compare, reset). Academy takes Learn's spot
// in the rail; Learn's lessons and labs open from Practice and rank and profile picture stay in Profile.
// Exercises use data generated here; nothing reads or writes OneLake or starts anything in Fabric.

// The chosen certification is kept on this PC, so the next start opens the same one (a pack no longer
// offered falls back to the first in the catalog, academyData).
const ACADEMY_PACK_KEY = "academy.pack";
function academySavedPack() {
  try { return localStorage.getItem(ACADEMY_PACK_KEY); } catch { return null; /* storage blocked: DP-700 */ }
}
const academyPage = { tab: "home", pack: academySavedPack() || "dp-700", open: null, panel: "task", left: false, open2: {},
  run: null, check: null, hint: null, busy: false, planned: null };
const ACADEMY_TABS = [["home", "Home"], ["path", "Path"], ["practice", "Practice"], ["assessments", "Assessments"],
  ["readiness", "Readiness"], ["portfolio", "Portfolio"]];
const ACADEMY_CLASS = { local_verified: "LOCAL VERIFIED", simulated: "SIMULATED", knowledge_only: "KNOWLEDGE ONLY",
  fabric_verified: "FABRIC VERIFIED", databricks_verified: "DATABRICKS VERIFIED" };
const ACADEMY_MODES = { guided: "Guided", challenge: "Challenge", troubleshoot: "Troubleshooting" };
const ACADEMY_STATES = { shown: "✓ Proved", practised: "Practiced", not_started: "Not started" };
const ACADEMY_MEASURES = [["knowledge", "Knowledge"], ["guided", "Guided"], ["independent", "Independent"],
  ["troubleshooting", "Troubleshooting"], ["platform_verified", "Verified on the platform"], ["retention", "Retention"]];
const ACADEMY_LOCAL = "Exercises run on this PC with data generated here. They never read or write OneLake and never start anything in Fabric.";

function academyPill(cls) {
  return h("span", { class: `academy-pill ${cls}` }, ACADEMY_CLASS[cls] || cls);
}

function academyMeta(e) {
  return [ACADEMY_MODES[e.mode] || e.mode, e.minutes ? `about ${e.minutes} min` : null].filter(Boolean).join(" · ");
}

function academyOpen(eid) {
  academyCatalogCache.at = 0;              // a pass in the exercise changes what the cards say is proved
  Object.assign(academyPage, { open: eid, panel: "task", run: null, check: null, hint: null });
  Object.assign(academyPage, { focusKey: "head", back: `ex:${eid}` });   // the exercise opens on its heading
  go("academy");
}

async function academyData() {
  const [cat, ready] = await Promise.all([rpc("academy_catalog"),
    rpc("academy_readiness", { pack_id: academyPage.pack }).catch((err) => ({ failed: err }))]);
  const pack = cat.packs.find((p) => p.pack.id === academyPage.pack);
  if (pack && !ready?.failed) return { cat, ready: academyReady(ready), pack };
  if (pack) throw ready.failed;   // the engine's own message
  if (!cat.packs.length) throw new Error("Couldn't load your readiness for this certification");
  // A saved certification this build no longer offers: open the first one and forget the old choice.
  try { localStorage.removeItem(ACADEMY_PACK_KEY); } catch { /* nothing kept */ }
  academyPage.pack = cat.packs.find((p) => p.pack.id === "dp-700")?.pack.id || cat.packs[0].pack.id;
  return { cat, ready: academyReady(await rpc("academy_readiness", { pack_id: academyPage.pack })),
    pack: cat.packs.find((p) => p.pack.id === academyPage.pack) };
}

// Readiness names its platform's keys platform_* once a pack can be on another platform (#1784); an
// engine from before that says fabric_*. Read either.
function academyReady(r) {
  const pick = (o, a, b) => (a in o ? o[a] : o[b]);
  return { ...r, platform: r.platform || "fabric",
    domains: r.domains.map((d) => ({ ...d, need_platform: pick(d, "need_platform", "need_fabric") })),
    objectives: r.objectives.map((o) => ({ ...o, platform_required: pick(o, "platform_required", "fabric_required"),
      needs_platform: pick(o, "needs_platform", "needs_fabric"),
      measures: { ...o.measures, platform_verified: pick(o.measures, "platform_verified", "fabric_verified") } })) };
}

async function renderAcademy() {
  if (academyPage.open) return renderAcademyExercise(academyPage.open);
  const held = academyHeld();
  if (!ACADEMY_TABS.some(([id]) => id === academyPage.tab)) academyPage.tab = "home";
  const body = h("div", { class: "academy-body" }, h("p", { class: "muted-text" }, "Reading the certification..."));
  const intro = pageIntro("Certification prep you practice on this PC, checked the way each exercise says. ", docLink("academy-guide.md", "Learn more"));
  // Living Experience (home-hero.js, Preview): Chris's header art with the page's name on its sky. An open
  // exercise is a working view and keeps its plain heading.
  const hero = typeof pageHero === "function" ? pageHero("academy", "Academy ", { tag: previewTag() }) : null;
  setView(h("div", { class: hero ? "page academy living-head" : "page academy" },
    hero ? [hero, h("div", { class: "page-head" }, h("div", {}, intro), h("div", { class: "head-actions" }, academyPicker(), academyHeadActions()))]
      : h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Academy ", previewTag()), intro), h("div", { class: "head-actions" }, academyPicker(), academyHeadActions())),
    h("div", { class: "subtabs", role: "tablist", "aria-label": "Academy" }, ACADEMY_TABS.map(([id, label]) =>
      h("button", { class: `tab${academyPage.tab === id ? " active" : ""}`, role: "tab", "aria-selected": academyPage.tab === id ? "true" : "false",
        onclick: () => { academyPage.tab = id; render(); } }, label))),
    withHowItWorks(body, howItWorks("academy", {
      reads: "The certification packs that ship with KratosForge, each exercise's folder on this PC, and your Profile's evidence.",
      changes: "Starting an exercise makes a folder under this PC's KratosForge data (academy/<pack>/<exercise>) with generated data and your answer. Reset deletes that folder and makes it again. A passed exercise is recorded in Profile. Nothing in Fabric or OneLake changes.",
      results: "This page and Profile. Readiness is KratosForge's own estimate, not the vendor's score.",
      more: academyPage.tab === "readiness" ? [
        ["How readiness is worked out", "Knowledge: questions answered right in diagnostics, drills and practice exams. Guided: an exercise passed with its steps. Independent: a challenge passed with at most one hint and the explanation closed. Troubleshooting: a broken-on-purpose exercise fixed. Verified on the platform: passed in your own workspace, where the objective needs it. Retention: passed again a week or more later. An objective is proved when the evidence it needs is there."],
        ["What it isn't", "KratosForge's own estimate. It isn't the vendor's score or an official result, and it doesn't promise a pass. Real exam questions are never used."],
        ["Export report", "Saves this estimate as a new Markdown file in Downloads. Nothing is sent anywhere."]] : [],
    }))));
  // The Assessment Center (academy-assessments.js, its own PR) draws into the tab when it's there.
  if (academyPage.tab === "assessments") return typeof renderAssessments === "function" ? renderAssessments(body, academyPage.pack) : fill(body, academyAssessments());
  // Home > Study plan (academy-plan.js, WR-757) replaces Home's body while it's open.
  if (academyPage.tab === "home" && typeof academyPlanUi !== "undefined" && academyPlanUi.open) return renderAcademyPlan(body);
  const data = await academyData().catch((err) => { if (body.isConnected) fill(body, errorPanel(err, { label: "Couldn't load Academy", retry: () => render() })); return null; });
  if (!data || state.view !== "academy" || !body.isConnected) return;
  const tab = academyPage.tab;
  if (tab === "path") fill(body, academyCatalog(), ...academyPath(data));
  else if (tab === "practice") fill(body, ...academyPractice(data));
  else if (tab === "readiness") fill(body, ...academyReadiness(data));
  else if (tab === "portfolio") {
    fill(body, ...academyPortfolio(data));
    if (typeof renderCertificates === "function") renderCertificates(body, academyPage.pack);   // academy-certificates.js
  }
  else fill(body, ...academyHome(data));
  academyRefocus(held);
}

// render() rebuilds the page, so a control that redraws it (Path's sections, Show only what's left, the
// certification) would leave the keyboard on nothing. academyHeld notes the focused control by its kind and
// name before the redraw, and academyRefocus puts focus back on the one control that matches. Opening or
// closing an exercise names its target in academyPage.focusKey (a data-fkey) instead: the exercise's heading,
// its editor after Start, and on the way back the link that opened it, or the selected tab when that link
// isn't on this tab.
function academyHeld() {
  const el = document.activeElement;
  if (!el?.closest(".page.academy") || !el.matches("button, input, select, a")) return null;
  return { tag: el.tagName, name: academyControlName(el) };
}

function academyControlName(el) {
  return (el.getAttribute("aria-label") || el.closest("label")?.textContent || el.textContent || "").trim();
}

function academyRefocus(held) {
  const key = academyPage.focusKey;
  academyPage.focusKey = null;
  if (key) {
    const el = document.querySelector(`.page.academy [data-fkey="${CSS.escape(key)}"]`)
      || (key.startsWith("ex:") ? document.querySelector(".page.academy .subtabs [role=tab][aria-selected=true]") : null);
    return el?.focus();
  }
  if (!held || document.activeElement?.closest(".page.academy")) return;
  const same = [...document.querySelectorAll(`.page.academy ${held.tag.toLowerCase()}`)].filter((el) => academyControlName(el) === held.name);
  if (same.length === 1) same[0].focus();
}

// The page's actions follow the tab. Readiness: Export report (a new Markdown file in Downloads). Home: Take a
// diagnostic, which opens the diagnostic screen in Assessments (academy-assessments.js, board 6 of the
// mockup); a running exam stays where it is.
// Which certification every tab is about (board 17, WR-761): the packs a learner can open, then the planned
// ones under "Coming soon" as options that can't be chosen (academy_catalog's planned list; the engine refuses
// to open them anyway). Filled once the catalog is read, so the header draws at once.
function academyPicker() {
  const host = h("label", { class: "academy-picker" }, h("span", {}, "Certification"));
  const name = (id, title) => (/^[a-z]{2}-\d{3}$/.test(id) ? `${academyCode(id)}: ${title}` : title);
  rpc("academy_catalog").then((cat) => {
    if (!host.isConnected) return;
    const sel = h("select", { onchange: (e) => {
      if (e.target.selectedOptions[0]?.disabled) { e.target.value = academyPage.pack; return; }   // planned: never opens
      // A switch redraws the page: give focus back to the picker so arrowing through it works (and is heard).
      Object.assign(academyPage, { pack: e.target.value, planned: null, open2: {}, focusPicker: true });
      try { localStorage.setItem("academy.pack", e.target.value); } catch { /* not kept; still switches */ }
      render();
    } },
    cat.packs.map((p) => h("option", { value: p.pack.id }, name(p.pack.id, p.certification.title || p.pack.id))),
    (cat.planned || []).length ? h("optgroup", { label: "Coming soon" },
      cat.planned.map((p) => h("option", { value: p.id, disabled: "" }, `${name(p.id, p.title)} (coming)`))) : null);
    sel.value = academyPage.pack;
    host.append(sel);
    if (academyPage.focusPicker) { academyPage.focusPicker = false; sel.focus(); }
  }).catch(() => { if (host.isConnected) host.remove(); });   // the page's own error panel says what failed
  return host;
}

function academyHeadActions() {
  if (academyPage.tab === "readiness") {
    return btn("Export report", "arrowDownload", async () => {
      const out = await attempt(() => rpc("academy_readiness_export", { pack_id: academyPage.pack }), "Could not export the report");
      if (out) toast(`Saved to ${out.path}`);
    }, "tool outline", { title: "Save this readiness estimate as a new Markdown file in Downloads" });
  }
  if (academyPage.tab !== "home" || typeof assess === "undefined") return null;
  return btn("Take a diagnostic", null, () => {
    if (assess.mode !== "exam") Object.assign(assess, { mode: "home", pick: "diagnostic", fromHome: true });
    academyPage.tab = "assessments";
    render();
  }, "tool outline");
}

// ---------- Home ----------

function academyHome({ pack, ready }) {
  const cert = pack.certification;
  const live = Object.fromEntries(pack.exercises.filter((e) => e.status === "live").map((e) => [e.id, e]));
  const next = ready.next.map((n) => ({ ...n, ...live[n.exercise] })).filter((n) => n.id);
  const first = next[0];
  const nextCard = first ? h("section", { class: "card pad academy-next", "aria-labelledby": "academy-next" },
    h("div", { class: "learn-eyebrow" }, `Your next step · ${cert.id.toUpperCase()}`),
    h("h2", { id: "academy-next" }, `${first.id} ${first.title}`),
    h("div", { class: "row wrap" }, academyPill(first.class), h("span", { class: "academy-chip" }, first.objective), h("span", { class: "academy-chip" }, academyMeta(first))),
    h("div", { class: "row" }, btn("Continue", null, () => academyOpen(first.id), "tool primary"),
      btn("See the path", null, () => { academyPage.tab = "path"; render(); }, "tool outline"),
      typeof academyPlanOpen === "function" ? btn("Open the study plan", null, academyPlanOpen, "tool link", { title: "Make or change a week-by-week study plan" }) : null))
    : Object.keys(live).length
      ? emptyState({ icon: "beaker", title: "Every published exercise is passed", text: "New exercises arrive with app updates. Readiness shows what's still open." })
      // No exercise of this certification is published yet, so nothing has been passed: say so (WR-1107).
      : emptyState({ icon: "beaker", title: "Exercises for this certification are still drafts",
        text: "None has been published yet. Practice questions are ready in Assessments, and exercises arrive with app updates.",
        action: btn("Open Assessments", null, () => { academyPage.tab = "assessments"; render(); }, "tool outline") });
  const domains = h("section", { class: "card pad", "aria-labelledby": "academy-cert" },
    h("h2", { id: "academy-cert", class: "academy-cert-title" }, `${cert.id.toUpperCase()}: ${cert.title || cert.id}`),
    h("p", { class: "muted-text small academy-cert-sub" }, `Study guide of ${cert.version} · ${pack.coverage.objectives} objectives`),
    h("div", { class: "academy-domains" }, ready.domains.map((d) => h("a", { href: "#", class: "academy-domain",
      onclick: (e) => { e.preventDefault(); academyPage.tab = "path"; academyPage.open2[d.id] = true; render(); } },
      h("b", {}, `${d.id} ${d.title} `), h("span", { class: "muted-text small" }, `${d.weight.min}–${d.weight.max}%`),
      h("div", { class: "academy-bar", role: "img", "aria-label": `${d.shown} of ${d.objectives} proved` },
        h("div", { style: `width:${d.objectives ? Math.round((100 * d.shown) / d.objectives) : 0}%` })),
      h("span", { class: "muted-text small" }, `${d.shown} of ${d.objectives} objectives proved · ${d.need_platform} need ${academyPlatform(ready)}`)))));
  const moved = h("section", { class: "card pad academy-moved", "aria-labelledby": "academy-moved" },
    h("h2", { id: "academy-moved" }, "Your Learn lessons and rank moved here"),
    h("p", {}, "Every Learn lesson and lab is in Practice, with your progress kept. Your rank, achievements and profile picture are in Profile. Nothing was reset."),
    h("div", { class: "row" }, btn("Open lessons", null, () => { academyPage.tab = "practice"; render(); }, "tool link"),
      btn("Your rank", null, () => go("profile"), "tool link")));
  const rec = h("section", { class: "card pad", "aria-labelledby": "academy-rec" }, h("h2", { id: "academy-rec" }, "Recommended for you"),
    next.length > 1 ? h("ul", { class: "academy-list" }, next.slice(1).map((n) => h("li", {},
      h("a", { href: "#", onclick: (e) => { e.preventDefault(); academyOpen(n.id); } }, `${n.id} ${n.title}`),
      h("span", { class: "muted-text small" }, ` ${n.objective} · ${academyMeta(n)} `), academyPill(n.class))))
      : h("p", { class: "muted-text" }, "Nothing else to suggest yet."));
  return [nextCard, domains, moved, rec, academyLegend(), h("p", { class: "muted-text small" }, ACADEMY_LOCAL)];
}

function academyPlatform(ready) {
  return ready.platform === "databricks" ? "Databricks" : "Fabric";
}

function academyLegend() {
  const row = (cls, text) => h("li", {}, academyPill(cls), " ", text);
  return h("section", { class: "card pad", "aria-labelledby": "academy-legend" }, h("h2", { id: "academy-legend" }, "How work is checked"),
    h("ul", { class: "academy-list" }, row("local_verified", "Your work ran on this PC and passed its checks."),
      row("simulated", "Checked against a model of the service, not the service itself."),
      row("fabric_verified", "Ran in your own Fabric workspace. Not available yet."),
      row("knowledge_only", "Questions; nothing ran.")));
}

// ---------- Path ----------

// Choose a certification (board 11 of docs/academy/program mockups, ACP-07): one card per pack. A pack with
// exercises opens as your path; a planned one shows its objectives and the skills it shares, and can't be
// started. Reads only (academy_certifications, academy_certification).
const ACADEMY_RENEWAL = { yearly_assessment: "Renew yearly, free online", none: "Doesn't expire" };

function academyCode(pid) {
  return /^[a-z]{2}-\d{3}$/.test(pid) ? pid.toUpperCase() : pid === "dbx-de-associate" ? "Databricks DE Associate" : pid;
}

function academyDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  if (!m) return iso || "";
  return `${Number(m[3])} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(m[2]) - 1]} ${m[1]}`;
}

// What the engine said, kept for a minute so redrawing Path (a click on See objectives, Show more) neither
// flickers nor reads every pack's readiness again.
const academyCatalogCache = { list: null, at: 0, detail: {} };
const ACADEMY_CATALOG_TTL = 60000;

function academyCached(key, call) {
  const c = academyCatalogCache, now = Date.now();
  if (now - c.at > ACADEMY_CATALOG_TTL) Object.assign(c, { list: null, detail: {}, at: now });
  const slot = key === "list" ? c.list : c.detail[key];
  if (slot) return slot;
  const p = call().catch((err) => { if (key === "list") c.list = null; else delete c.detail[key]; throw err; });
  if (key === "list") c.list = p; else c.detail[key] = p;
  return p;
}

function academyCatalog() {
  const host = h("section", { class: "academy-catalog", "aria-labelledby": "academy-choose" },
    h("h2", { id: "academy-choose" }, "Choose a certification"), h("p", { class: "muted-text" }, "Reading the certifications…"));
  academyCached("list", () => rpc("academy_certifications")).then(({ certifications }) => {
    if (!host.isConnected) return;
    const checked = certifications.map((c) => c.verified_on).filter(Boolean).sort().pop();
    fill(host, h("div", { class: "row wrap academy-catalog-head" }, h("h2", { id: "academy-choose" }, "Choose a certification"),
      h("span", { class: "spacer" }), checked ? h("span", { class: "muted-text small" }, `Checked against Microsoft Learn on ${academyDate(checked)}`) : null),
    h("ul", { class: "academy-cards" }, certifications.map(academyCertCard)),
    academyPage.planned ? academyPlannedPanel(academyPage.planned) : null);
    const cert = academyPage.focusCert;
    if (cert) { academyPage.focusCert = null; host.querySelector(`h3[data-cert="${CSS.escape(cert)}"]`)?.focus(); }
  }).catch((err) => { if (host.isConnected) fill(host, errorPanel(err, { label: "Couldn't load the certifications", retry: () => render() })); });
  return host;
}

function academyCertCard(c) {
  const mine = c.id === academyPage.pack;
  const chip = mine ? "Your path" : c.state === "planned" ? "Planned" : c.state === "draft" ? "Draft" : null;
  const credential = [c.credential ? c.credential.replace(/^Microsoft Certified: /, "") : null,
    c.lifecycle === "active" ? "Active" : null, ACADEMY_RENEWAL[c.renewal] || null].filter(Boolean).join(" · ");
  // The skills it shares with your path come first; otherwise the pack it shares most with.
  const shared = c.shared_with[academyPage.pack] ? [academyPage.pack, c.shared_with[academyPage.pack]]
    : Object.entries(c.shared_with).sort((a, b) => b[1] - a[1])[0];
  const head = h("div", { class: "row academy-card-head" }, h("h3", { tabindex: "-1", "data-cert": c.id }, academyCode(c.id)), h("span", { class: "spacer" }),
    chip ? h("span", { class: `academy-chip${mine ? " mine" : ""}` }, chip) : null);
  if (c.state === "planned") {
    const open = academyPage.planned === c.id;
    return h("li", { class: `card pad academy-cert-card planned${open ? " sel" : ""}` }, head, h("p", {}, c.title),
      credential ? h("p", { class: "muted-text small" }, credential) : null,
      h("p", { class: "small" }, `${c.objectives} objectives listed. No exercises yet.` +
        (shared ? ` ${shared[1]} objectives share skills with ${academyCode(shared[0])}.` : "")),
      h("div", { class: "row" }, btn(open ? "Hide objectives" : "See objectives", null, () => {
        // Opening redraws Path: focus goes to the panel's heading once it's filled, so it's announced.
        academyPage.planned = open ? null : c.id; academyPage.focusPlanned = !open; render(); }, "tool outline", { "aria-expanded": open ? "true" : "false" })));
  }
  const pct = c.objectives ? Math.round((100 * c.proved) / c.objectives) : 0;
  const counts = [`${c.proved} of ${c.objectives} objectives proved`, c.exercises ? `${c.exercises} exercises` : "Exercises are still being written",
    c.questions ? `${c.questions} questions` : null].filter(Boolean).join(" · ");
  return h("li", { class: `card pad academy-cert-card${mine ? " sel" : ""}` }, head, h("p", {}, c.title),
    credential ? h("p", { class: "muted-text small" }, credential) : null,
    h("div", { class: "academy-bar", role: "img", "aria-label": `${c.proved} of ${c.objectives} proved` }, h("div", { style: `width:${pct}%` })),
    h("p", { class: "muted-text small" }, counts),
    mine ? null : h("div", { class: "row" }, btn("Open", null, () => {
      // Open goes with the redraw (this card is now the chosen one): focus moves to its heading (WR-1168).
      Object.assign(academyPage, { pack: c.id, planned: null, open2: {}, focusCert: c.id });
      try { localStorage.setItem(ACADEMY_PACK_KEY, c.id); } catch { /* this session only */ }
      render(); }, "tool primary", { "aria-label": `Open ${academyCode(c.id)}` })));
}

function academyPlannedPanel(pid) {
  const host = h("section", { class: "card pad academy-planned", "aria-labelledby": "academy-planned-title" },
    h("p", { class: "muted-text" }, "Reading the objectives…"));
  academyCached(pid, () => rpc("academy_certification", { pack_id: pid })).then((d) => {
    if (!host.isConnected) return;
    const code = academyCode(d.id);
    const links = d.domains.flatMap((dm) => dm.objectives.flatMap((o) => o.shared.map((s) => ({ ...s, mine: o }))));
    const byPack = {};
    for (const l of links) (byPack[l.pack] = byPack[l.pack] || []).push(l);
    const showAll = academyPage.open2[`planned-all-${pid}`];
    fill(host, h("div", { class: "row academy-card-head" },
      h("div", {}, h("div", { class: "learn-eyebrow" }, "Planned path"), h("h2", { id: "academy-planned-title", tabindex: "-1" }, `${code}: ${d.title}`)),
      h("span", { class: "spacer" }), btn("Close", null, () => { academyPage.planned = null; render(); }, "tool outline")),
    h("p", { class: "academy-note" }, "This path is planned. Its objectives are listed so you can see what's coming, but there's nothing to practice yet." +
      (byPack[academyPage.pack] ? ` Skills it shares with ${academyCode(academyPage.pack)} already count when you practice them there.` : "")),
    h("div", { class: "academy-planned-grid" },
      h("div", {}, h("table", { class: "list academy-table" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, `Skills measured (study guide as of ${academyDate(d.version)})`),
          h("th", { scope: "col", class: "num" }, "Weight"), h("th", { scope: "col", class: "num" }, "Objectives"))),
        h("tbody", {}, d.domains.map((dm) => h("tr", {}, h("th", { scope: "row" }, `${dm.id} ${dm.title}`),
          h("td", { class: "num" }, dm.weight ? `${dm.weight.min}–${dm.weight.max}%` : ""), h("td", { class: "num" }, String(dm.objectives.length)))))),
      h("button", { type: "button", class: "academy-link", "aria-expanded": showAll ? "true" : "false",
        onclick: () => { academyPage.open2[`planned-all-${pid}`] = !showAll; render(); } },
      showAll ? "Hide the objectives" : `See all ${d.objectives} objectives word for word`)),
      h("div", { class: "academy-planned-side" },
        Object.entries(byPack).sort((a, b) => b[1].length - a[1].length).map(([p, ls]) => {
          const more = academyPage.open2[`planned-shared-${pid}-${p}`];
          return h("div", { class: "card pad" }, h("h3", {}, `Shared with ${academyCode(p)}`),
            (more ? ls : ls.slice(0, 2)).map((l) => h("p", { class: "small" }, `${l.mine.id} ${l.mine.text} ↔ ${academyCode(p)} ${l.objective}`,
              l.proved ? h("span", { class: "academy-ok" }, " · you've proved it there") : null)),
            ls.length > 2 ? h("button", { type: "button", class: "academy-link small", "aria-expanded": more ? "true" : "false",
              onclick: () => { academyPage.open2[`planned-shared-${pid}-${p}`] = !more; render(); } }, more ? "Show fewer" : `See all ${ls.length}`) : null);
        }),
        d.hours_estimate ? h("div", { class: "card pad" }, h("h3", {}, `About ${d.hours_estimate.low} to ${d.hours_estimate.high} hours`),
          h("p", { class: "muted-text small" }, "KratosForge's own estimate for someone with the prerequisites. Microsoft publishes no study hours.")) : null)),
    showAll ? d.domains.map((dm) => h("table", { class: "list academy-table" }, h("caption", {}, `${dm.id} ${dm.title}`),
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Id"), h("th", { scope: "col" }, "Objective"), h("th", { scope: "col" }, "Shared with"))),
      h("tbody", {}, dm.objectives.map((o) => h("tr", {}, h("td", {}, o.id), h("th", { scope: "row" }, o.text),
        h("td", { class: "small" }, o.shared.length ? o.shared.map((s) => `${academyCode(s.pack)} ${s.objective}`).join(", ") : "")))))) : null);
    if (academyPage.focusPlanned) { academyPage.focusPlanned = false; host.querySelector("#academy-planned-title")?.focus(); }
  }).catch((err) => { if (host.isConnected) fill(host, errorPanel(err, { label: "Couldn't load the objectives", retry: () => render() })); });
  return host;
}


function academyPath({ cat, pack, ready }) {
  const lessons = cat.lessons || {};
  const leftBox = h("input", { type: "checkbox", onchange: (e) => { academyPage.left = e.target.checked; render(); } });
  leftBox.checked = academyPage.left;
  const plat = academyPlatform(ready);
  const live = new Set(pack.exercises.filter((e) => e.status === "live").map((e) => e.id));
  const byId = Object.fromEntries(ready.objectives.map((o) => [o.id, o]));
  const objText = Object.fromEntries((pack.certification.domains || []).flatMap((d) => (d.skills || [{ id: d.id, objectives: d.objectives }])
    .flatMap((s) => (s.objectives || []).map((o) => [o.id, o]))));
  const gapText = Object.fromEntries((pack.certification.gaps || []).map((g) => [g.id, g]));
  const sections = (pack.certification.domains || []).map((d, i) => {
    const mine = ready.objectives.filter((o) => o.domain === d.id);
    const dr = ready.domains.find((x) => x.id === d.id) || {};
    const open = academyPage.open2[d.id] ?? i === 0;
    const toggle = h("button", { type: "button", class: "academy-acc", "aria-expanded": open ? "true" : "false",
      onclick: () => { academyPage.open2[d.id] = !open; render(); } },
      h("span", { class: "academy-acc-title" }, `${d.id} ${d.title}`),
      h("span", { class: "muted-text small" }, ` ${d.weight.min}–${d.weight.max}% · ${dr.shown || 0} of ${mine.length} proved · ${dr.need_platform || 0} need ${plat}`));
    const groups = d.skills || [{ id: d.id, title: "", objectives: d.objectives }];
    return h("section", { class: "card academy-domain-card" }, h("h2", { class: "academy-acc-head" }, toggle),
      open ? groups.map((s) => {
        const rows = (s.objectives || []).map((o) => byId[o.id]).filter((o) => o && (!academyPage.left || o.state !== "shown"));
        if (!rows.length) return null;
        return h("table", { class: "list academy-table" },
          s.title ? h("caption", {}, `${s.id} ${s.title}`) : null,
          h("thead", {}, h("tr", {}, ["ID", "Objective", "Best evidence", "Status", "Lessons", "Exercises"].map((c) => h("th", { scope: "col" }, c)))),
          h("tbody", {}, rows.map((o) => {
            const exs = (objText[o.id]?.exercises || []).filter((e) => live.has(e));
            return h("tr", {}, h("td", {}, o.id),
              h("th", { scope: "row" }, o.text, o.platform_required ? h("span", { class: "academy-needs" }, ` Needs ${plat}`) : null,
                ...o.gaps.map((g) => h("div", { class: "muted-text small" }, `Gap ${g}: ${gapText[g]?.what || gapText[g]?.reason || ""}`))),
              h("td", {}, o.best_class ? academyPill(o.best_class) : h("span", { class: "muted-text" }, "Not yet")),
              h("td", { class: `academy-state ${o.state}` }, o.state === "practised" && o.needs_platform ? `Practiced · needs ${plat}` : ACADEMY_STATES[o.state]),
              h("td", {}, academyLessonLinks((objText[o.id]?.lessons || []).filter((m) => lessons[m]), lessons,
                { pack: pack.pack.id, objective: o.id })),
              h("td", {}, exs.length ? exs.map((e, k) => [k ? ", " : "", h("a", { href: "#", "data-fkey": `ex:${e}`, onclick: (ev) => { ev.preventDefault(); academyOpen(e); } }, e)])
                : h("span", { class: "muted-text small" }, "Coming")));
          })));
      }) : null);
  });
  return [h("div", { class: "row wrap academy-path-head" }, h("h2", { class: "academy-path-title" }, `${academyCode(pack.pack.id)} objectives`),
    h("span", { class: "spacer" }), h("label", { class: "row small" }, leftBox, "Show only what's left")),
  h("p", { class: "muted-text small" }, `Objectives are the vendor's, word for word, from the study guide of ${ready.version}. An objective that needs ${plat} stays incomplete until you pass a ${plat.toUpperCase()} VERIFIED exercise in your own workspace; local work still counts as practice. Exercises in ${plat} aren't available yet: when they are, each asks first and shows its risk check, because their OneLake reads and writes use your capacity.`),
  ...sections,
  h("p", { class: "muted-text small" }, "Lessons teach the skill. They're practice, so finishing one doesn't count as evidence for the objective. Passing an exercise does.")];
}

function academyReadFirst(ex, pack) {
  const list = ex.read_first || [];
  if (!list.length) return null;
  const lessons = Object.fromEntries(list.map((l) => [l.id, l]));
  const ids = list.map((l) => l.id);
  return h("div", { class: "academy-note academy-read-first" }, h("b", {}, "New to this? Read first"),
    ids.map((m) => h("div", {}, academyLessonLink(m, ids, lessons, { pack, exercise: ex.id }),
      academyLessonMeta(lessons[m]) ? ` · ${academyLessonMeta(lessons[m])}` : "")));
}

// Learn lessons for an objective or an exercise (board 16, WR-762): each opens in Learn, which shows where it
// was opened from and a way back (learnPage.from). "Done" is Learn's own record on this PC, not evidence.
function academyLessonMeta(l) {
  return [l.kind === "lab" ? "Lab" : null, l.minutes ? `${l.minutes} min` : null, l.done ? "Done" : null].filter(Boolean).join(" · ");
}

// A lesson's link. Coming back from the lesson (its Back button or crumb) gives focus to the link it was
// opened from, once the page has drawn it again (academyPage.refocus holds the link's key).
function academyLessonLink(m, ids, lessons, from) {
  const key = `${from.objective || from.exercise}/${m}`;
  const a = h("a", { href: "#", "data-lesson": key, onclick: (ev) => { ev.preventDefault(); academyLesson(m, ids, lessons, { ...from, key }); } },
    `${m} ${lessons[m].title}`);
  if (academyPage.refocus === key) setTimeout(() => { if (a.isConnected) { academyPage.refocus = null; a.focus(); } }, 0);
  return a;
}

function academyLessonLinks(ids, lessons, from) {
  if (!ids.length) return h("span", { class: "muted-text small" }, "None yet");
  return h("div", { class: "academy-lessons" }, ids.map((m) => h("span", {},
    academyLessonLink(m, ids, lessons, from), " ", h("span", { class: "muted-text small" }, academyLessonMeta(lessons[m])))));
}

function academyLesson(id, ids, lessons, from) {
  learnOpen(id, { ...from, ids, titles: Object.fromEntries(ids.map((m) => [m, lessons[m].title])) });
}

// ---------- Practice, Assessments, Portfolio ----------

function academyPractice({ pack }) {
  const live = pack.exercises.filter((e) => e.status === "live");
  return [h("h2", { class: "learn-section" }, "Exercises"),
    live.length ? h("div", { class: "learn-grid" }, live.map((e) =>
      h("button", { class: "card pad learn-card", "data-fkey": `ex:${e.id}`, onclick: () => academyOpen(e.id), "aria-label": `Open ${e.id}, ${e.title}` },
        h("div", { class: "row" }, h("b", {}, `${e.id} ${e.title}`)),
        h("div", { class: "row wrap" }, academyPill(e.class), h("span", { class: "muted-text small" }, `${e.objectives.join(", ")} · ${academyMeta(e)}`)))))
      : h("p", { class: "muted-text" }, "No exercises yet."),
    h("section", { class: "card pad", "aria-labelledby": "academy-lessons" }, h("h2", { id: "academy-lessons" }, "Lessons and labs"),
      h("p", {}, "The Learn lessons, practice labs and best-practice rules, with your progress kept."),
      h("div", { class: "row" }, btn("Open lessons and labs", "beaker", () => { learnPage.open = null; learnPage.tab = "home"; go("learn"); }, "tool outline"))),
    h("p", { class: "muted-text small" }, ACADEMY_LOCAL)];
}

function academyAssessments() {
  return h("section", { class: "card pad" }, h("h2", {}, "Diagnostics and practice exams"),
    h("p", {}, "Timed practice exams and short diagnostics by domain arrive with the Assessment Center. They use KratosForge's own questions, never real exam questions, and their results count as Knowledge in Readiness."));
}

function academyPortfolio({ pack, ready }) {
  const passed = new Map();
  for (const o of ready.objectives) for (const [key, label] of ACADEMY_MEASURES.slice(1)) for (const ref of o.measures[key]) {
    const id = ref.split("/").pop();
    if (!passed.has(id)) passed.set(id, new Set());
    passed.get(id).add(label);
  }
  const byId = Object.fromEntries(pack.exercises.map((e) => [e.id, e]));
  return [h("section", { class: "card pad", "aria-labelledby": "academy-done" }, h("h2", { id: "academy-done" }, "Exercises you've passed"),
    passed.size ? h("table", { class: "list" }, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Exercise"), h("th", { scope: "col" }, "Checked as"), h("th", { scope: "col" }, "Counts for"))),
      h("tbody", {}, [...passed].map(([id, kinds]) => h("tr", {}, h("th", { scope: "row" }, `${id} ${byId[id]?.title || ""}`),
        h("td", {}, byId[id] ? academyPill(byId[id].class) : null), h("td", {}, [...kinds].join(", "))))))
      : h("p", { class: "muted-text" }, "Nothing yet. A passed exercise appears here and in Profile.")),
  h("section", { class: "card pad", "aria-labelledby": "academy-rank" }, h("h2", { id: "academy-rank" }, "Rank, achievements and profile picture"),
    h("p", {}, "They stay in Profile, with everything you've earned."), btn("Open Profile", null, () => go("profile"), "tool outline"))];
}

// ---------- Readiness ----------

// The Readiness dashboard (ACD-015, board 7 of the mockup): totals and the next exercise, each domain's
// measures (how many objectives meet each one, by the engine's fixed rules in readiness.dashboard), the
// chosen domain's objectives, strengths, weaknesses and what's left. Export report is in the page's actions.
function academyReadiness({ pack, ready }) {
  const plat = academyPlatform(ready);
  const dash = ready.dashboard;
  const name = (key, label) => (key === "platform_verified" ? `${plat} verified` : label);
  if (!ready.domains.some((d) => d.id === academyPage.rdomain)) academyPage.rdomain = ready.domains[0]?.id;
  const count = (s) => ready.objectives.filter((o) => o.state === s).length;
  const tile = (label, n, of) => h("div", { class: "card pad academy-tile" }, h("span", { class: "muted-text small" }, label),
    h("b", {}, String(n), of ? h("span", { class: "muted-text small" }, ` of ${of}`) : null));
  const live = Object.fromEntries(pack.exercises.filter((e) => e.status === "live").map((e) => [e.id, e]));
  const next = ready.next.map((n) => ({ ...n, ...live[n.exercise] })).find((n) => n.id);
  const nextTile = h("div", { class: "card pad academy-tile academy-tile-next" }, h("span", { class: "muted-text small" }, "Next exercise"),
    next ? [h("a", { href: "#", onclick: (e) => { e.preventDefault(); academyOpen(next.id); } }, `${next.id} ${next.title}`),
      h("span", { class: "muted-text small" }, `${next.objective} · ${academyMeta(next)}`)]
      : h("span", { class: "muted-text" }, Object.keys(live).length ? "You've passed every published exercise."
        : "No published exercises yet. They're still drafts."));
  const cell = (o, key) => {
    if (key === "knowledge") {
      const k = o.measures.knowledge;
      return k.answered ? `${k.correct} of ${k.answered}` : h("span", { class: "muted-text" }, "Not yet");
    }
    if (key === "platform_verified" && !o.platform_required) return h("span", { class: "muted-text" }, "Not needed");
    const ids = o.measures[key];
    return ids.length ? h("span", { class: "academy-ok" }, `✓ ${ids.map((r) => r.split("/").pop()).join(", ")}`)
      : h("span", { class: key === "platform_verified" ? "academy-needs" : "muted-text" }, key === "platform_verified" ? "Needed" : "Not yet");
  };
  const share = (x) => {
    if (!x.of) return h("span", { class: "muted-text" }, "Not needed");
    const pct = Math.round((100 * x.met) / x.of);
    return [h("div", { class: "small" }, `${x.met} of ${x.of}`),
      h("div", { class: "academy-bar", "aria-hidden": "true" }, h("div", { style: `width:${pct}%` }))];
  };
  const byDomain = h("section", { class: "card academy-domain-card", "aria-labelledby": "academy-r-domains" },
    h("h2", { id: "academy-r-domains", class: "academy-acc-head" }, "By domain"),
    h("p", { class: "muted-text small academy-r-sub" }, "How many of each domain's objectives meet each measure. Choose a domain to see its objectives."),
    h("div", { class: "academy-scroll", tabindex: "0", role: "region", "aria-label": "Readiness by domain" }, h("table", { class: "list academy-dtable" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Domain"), ACADEMY_MEASURES.map(([key, label]) => h("th", { scope: "col" }, name(key, label))))),
      h("tbody", {}, ready.domains.map((d) => {
        const m = dash.domains.find((x) => x.id === d.id)?.measures || {};
        const on = academyPage.rdomain === d.id;
        return h("tr", { class: on ? "selected" : null },
          h("th", { scope: "row" }, h("button", { type: "button", class: "academy-link", "aria-pressed": on ? "true" : "false",
            onclick: () => { academyPage.rdomain = d.id; render(); } }, `${d.id} ${d.title}`),
          h("div", { class: "muted-text small" }, `${d.shown} of ${d.objectives} objectives proved`)),
          ACADEMY_MEASURES.map(([key]) => h("td", {}, m[key] ? share(m[key]) : null)));
      })))));
  const d = ready.domains.find((x) => x.id === academyPage.rdomain);
  const byObjective = d ? h("section", { class: "card academy-domain-card", "aria-labelledby": `academy-r-${d.id}` },
    h("h2", { id: `academy-r-${d.id}`, class: "academy-acc-head" }, `${d.id} ${d.title} · by objective`),
    h("div", { class: "academy-scroll", tabindex: "0", role: "region", "aria-label": `${d.id} ${d.title}, by objective` }, h("table", { class: "list academy-table" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Objective"), ACADEMY_MEASURES.map(([key, label]) => h("th", { scope: "col" }, name(key, label))))),
      h("tbody", {}, ready.objectives.filter((o) => o.domain === d.id).map((o) => h("tr", {},
        h("th", { scope: "row" }, `${o.id} ${o.text}`), ACADEMY_MEASURES.map(([key]) => h("td", {}, cell(o, key))))))))) : null;
  const list = (id, title, items, empty) => h("section", { class: "card pad academy-r-list", "aria-labelledby": id }, h("h2", { id }, title),
    items.length ? h("ul", { class: "academy-list" }, items.map((x) => h("li", {}, h("b", {}, x.id), ` ${x.text}: ${x.why}`))) : h("p", { class: "muted-text" }, empty));
  const todo = dash.todo;
  const todoBits = ready.domains.filter((x) => todo.by_domain[x.id]).map((x) => `${todo.by_domain[x.id]} in domain ${x.id}`);
  const todoList = todoBits.length > 1 ? `${todoBits.slice(0, -1).join(", ")} and ${todoBits[todoBits.length - 1]}` : todoBits.join("");
  const left = h("section", { class: "card pad academy-r-list", "aria-labelledby": "academy-r-todo" }, h("h2", { id: "academy-r-todo" }, "Still to do"),
    h("p", {}, todo.objectives ? `${todo.objectives} objective${todo.objectives === 1 ? "" : "s"} not started${todoList ? ` (${todoList})` : ""}.${todo.need_platform ? ` ${todo.need_platform} of them ${todo.need_platform === 1 ? "needs" : "need"} your own ${plat} workspace to be verified.` : ""}` : "Every objective is started."),
    h("div", { class: "row wrap" }, btn("See them on the path", null, () => { academyPage.tab = "path"; academyPage.left = true; render(); }, "tool link"),
      typeof assess !== "undefined" ? btn("Take a diagnostic", null, () => { if (assess.mode !== "exam") Object.assign(assess, { mode: "home", pick: "diagnostic", fromHome: false }); academyPage.tab = "assessments"; render(); }, "tool link") : null));
  return [h("div", { role: "note", class: "academy-note" }, `${ready.note} Results stay tied to the study guide of ${ready.version}.`,
    ready.earlier_version_rows ? ` ${ready.earlier_version_rows} earlier results belong to an older study guide and are kept as they were.` : ""),
  h("div", { class: "academy-tiles" }, tile("Objectives proved", count("shown"), ready.objectives.length),
    tile("Started, not proved yet", count("practised")), tile("Still to do", count("not_started")), nextTile),
  byDomain, byObjective,
  h("div", { class: "academy-r-lists" }, list("academy-r-strong", "Strengths", dash.strengths, "Nothing yet. A proved objective, or one that meets two measures, shows here."),
    list("academy-r-weak", "Weaknesses", dash.weaknesses, "Nothing stands out yet."), left),
  h("p", { class: "muted-text small" }, `Knowledge counts as met with at least ${dash.knowledge_rule.min_answered} questions answered and ${Math.round(dash.knowledge_rule.share * 100)}% of the points right. Independent means a challenge passed with at most one hint and the explanation closed. Retention means the same exercise passed again a week or more later. ${plat} verified counts only objectives that need it.`)];
}

// ---------- Exercise workspace ----------

async function renderAcademyExercise(eid) {
  setView(h("div", { class: "page academy" }, h("p", { class: "muted-text" }, "Opening the exercise...")));
  const pack = academyPage.pack;
  const ex = await rpc("academy_exercise", { pack_id: pack, exercise_id: eid }).catch((err) => { toast(friendlyError(err).text, true); return null; });
  if (!ex) { academyPage.open = null; return render(); }
  if (state.view !== "academy" || academyPage.open !== eid) return;
  const ws = ex.workspace;
  const leave = () => { academyPage.open = null; academyPage.focusKey = academyPage.back; render(); };
  const head = h("div", { class: "page-head" }, h("div", {},
    h("div", { class: "small academy-crumb" }, h("a", { href: "#", onclick: (e) => { e.preventDefault(); leave(); } }, "Academy"),
      ` / ${pack.toUpperCase()} · ${ex.objectives.join(", ")}`),
    h("h1", { tabindex: "-1", "data-fkey": "head" }, `${ex.id} ${ex.title} `, previewTag()),
    h("p", { class: "sub row wrap" }, academyPill(ex.class), ` ${academyMeta(ex)} · ${ex.verification.engine}`),
    academyReadFirst(ex, pack)));
  const work = h("div", { class: "academy-work" });
  const aside = h("aside", { class: "card academy-panel", "aria-label": "Exercise panel" });
  setView(h("div", { class: "page academy academy-exercise" }, head,
    withHowItWorks(h("div", { class: "learn-split" }, work, aside), academyExerciseHow(ex))));
  if (!ws?.started) {
    fill(work, h("p", {}, ex.scenario), h("div", { class: "row" },
      btn("Start the exercise", "play", async () => {
        fill(work, h("p", { class: "muted-text", role: "status" }, "Making the exercise's data on this PC..."));
        await attempt(() => rpc("academy_start", { pack_id: pack, exercise_id: eid }), "Could not start the exercise");
        academyPage.focusKey = "editor";
        render();
      }, "tool primary"), h("span", { class: "muted-text small" }, "Makes this exercise's data on this PC. Nothing is downloaded.")));
    academyPanel(aside, ex, ws);
    return academyRefocus();
  }
  const editor = h("textarea", { class: "learn-editor", spellcheck: "false", "aria-label": `${ACADEMY_SQL_ADAPTERS.includes(ex.adapter) ? "Your SQL" : "Your answer"} for ${ex.id}`, rows: 14, "data-fkey": "editor" });
  editor.value = ws.answer || "";
  const saved = h("span", { class: "muted-text small", role: "status" }, "Saved on this PC");
  let saveTimer = null;
  const save = () => rpc("academy_save", { pack_id: pack, exercise_id: eid, text: editor.value })
    .then(() => { saved.textContent = `Saved on this PC ${timeText(new Date())}`; })
    .catch(() => { saved.textContent = "Not saved yet"; });
  const out = h("div", { class: "learn-result" }, academyRunResult(academyPage.run));
  editor.addEventListener("input", () => {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 1500);
    saved.textContent = "Saving...";
    if (academyPage.run) { academyPage.run = null; fill(out); }
  });
  const runIt = async () => {
    if (academyPage.busy) return;
    academyPage.busy = true;
    fill(out, h("p", { class: "muted-text" }, "Running on this PC..."));
    clearTimeout(saveTimer);
    save();
    try { academyPage.run = await rpc("academy_run", { pack_id: pack, exercise_id: eid, sql: boxChosenText(editor) }); }
    catch (err) { academyPage.run = { error: friendlyError(err).text }; }
    finally { academyPage.busy = false; }
    if (out.isConnected) { fill(out, academyRunResult(academyPage.run)); academyAnnounceRun(out); }
  };
  const checkIt = async () => {
    if (academyPage.busy) return;
    academyPage.busy = true;
    clearTimeout(saveTimer);
    await save();
    academyPage.check = { running: true };
    academyPage.panel = "check";
    academyPanel(aside, ex, ws);
    try { academyPage.check = await rpc("academy_validate", { pack_id: pack, exercise_id: eid, answer: editor.value }); }
    catch (err) { academyPage.check = { error: friendlyError(err).text }; }
    finally { academyPage.busy = false; }
    if (aside.isConnected) {
      academyPanel(aside, ex, ws);
      const said = aside.querySelector(".academy-status")?.textContent;
      if (said) announce(said);   // an error is a role=alert, which is read as it appears
    }
  };
  const more = btn("…", null, () => showMenu(more, [
    { label: "Compare with the expected result", action: () => academyCompare(ex) },
    { label: "Reset the exercise…", icon: "restart", action: () => academyReset(ex) },
  ]), "tool outline", { "aria-label": "More actions", "aria-haspopup": "menu", "aria-expanded": "false" });
  editor.addEventListener("keydown", (e) => { if (isRunKey(e)) { e.preventDefault(); runIt(); } });
  fill(work, h("div", { role: "toolbar", "aria-label": "Exercise", class: "row wrap" },
    btn("Run", "play", runIt, "tool primary", RUN_BOX_TIP), btn("Check my work", "ok", checkIt, "tool outline"), forgeLessonButton(ex, pack), more,
    h("span", { class: "spacer" }), saved),
  editor, h("p", { class: "muted-text small" }, "F5 or Ctrl+Enter runs (just the selected text, when you select some). Changes are undone after each run, so the exercise's data stays as it was."), out);
  academyPanel(aside, ex, ws);
  academyRefocus();
}

// A result drawn with its text already in it isn't read, so Run says its line aloud: the rows line for SQL
// ("12 rows in 30 ms on this PC."), or a script's status. An error is a role=alert, which is read as it appears.
function academyAnnounceRun(out) {
  if (out.querySelector("[role=alert]")) return;
  const line = out.querySelector("[role=status]") || out.querySelector(".learn-table-wrap + p") || out.querySelector("p");
  if (line?.textContent) announce(line.textContent);
}

// What Run gave: rows for SQL and the other table-shaped results (learnResult), or for a script (Python,
// Delta, PySpark) its status in words and what it printed. A script's result has no columns.
const ACADEMY_RUN_STATUS = {
  ok: "Your script ran to the end.",
  error: "Your script stopped with an error. Its output is below.",
  time_limit: "Your script ran past its time limit and was stopped.",
  memory_limit: "Your script used more memory than the exercise allows and was stopped.",
  refused: "Your script wasn't run. The app couldn't start it inside its limits. Run it again, and if it's refused again, restart KratosForge.",
};

function academyRunResult(r) {
  if (!r || r.error || Array.isArray(r.columns)) return learnResult(r);
  const said = ACADEMY_RUN_STATUS[r.status] || "Your script finished.";
  const ms = typeof r.ms === "number" ? ` It took ${(r.ms / 1000).toFixed(1)} s on this PC.` : "";
  const block = (label, text) => text ? h("div", {}, h("div", { class: "learn-eyebrow" }, label), h("pre", { class: "academy-output", tabindex: "0", "aria-label": label }, text)) : null;
  return h("div", {},
    h("p", { class: r.status === "ok" ? "muted-text" : "learn-error", role: r.status === "ok" ? "status" : "alert" }, `${said}${ms}`),
    block("Output", r.stdout), block("Errors", r.stderr),
    !r.stdout && !r.stderr ? h("p", { class: "muted-text small" }, "It printed nothing.") : null);
}

// The exercise's How this works panel (board 5 of the Academy mockup): opens from the title bar's ⓘ, or
// beside the page when explanations are shown beside it. What Run and Check do, and what the answer can
// reach, depend on the exercise's adapter; the wording for Python is the grading sandbox's own
// (docs/academy/grading-sandbox.md): "runs as you ... without your sign-in", never "sandboxed".
const ACADEMY_SQL_ADAPTERS = ["duckdb_lab", "dbsql_lab"];
const ACADEMY_PY_ADAPTERS = ["python_lab", "delta_lab"];
const ACADEMY_CLASS_MEANS = {
  local_verified: "Your work runs on this PC and has to pass this exercise's checks.",
  simulated: "Your work is checked against a model of the service, not the service itself.",
  knowledge_only: "Questions only, and nothing you write runs.",
  fabric_verified: "Your work runs in your own Fabric workspace, signed in as you.",
  databricks_verified: "Your work runs in your own Databricks workspace, signed in as you.",
};

function academyExerciseHow(ex) {
  const a = ex.adapter;
  const sql = ACADEMY_SQL_ADAPTERS.includes(a), py = ACADEMY_PY_ADAPTERS.includes(a);
  const doing = sql ? "Run tries your SQL on this exercise's own data and shows the first rows. Nothing is graded, and every change is undone after the run. Check my work runs the exercise's checks on a fresh copy of its data."
    : py ? "Run tries your script in a copy of the exercise's folder and shows what it prints. Nothing is graded. Check my work builds the folder fresh, runs your script there and checks what it leaves, so nothing an earlier run left can make it pass."
    : a === "config_model" ? "Nothing runs. Run lists the settings your document holds, and Check my work reads it against the exercise's rules."
    : a === "git_lab" ? "Run and Check my work each replay your Git commands with real Git, in a fresh repository made from the exercise's history."
    : a === "sqlproj_lab" ? "Run and Check my work apply your change set to the exercise's database project as text and build it in memory. Nothing is deployed."
    : a === "model_lab" ? "Run and Check my work apply your change set to the exercise's semantic model files and read them the way KratosForge's semantic model tools do. They check the definition, not query results."
    : a === "quiz" ? "Check my work marks your answers. The answer key stays with KratosForge, not in the exercise's folder."
    : "Run tries your answer and shows what it gives. Nothing is graded. Check my work runs the exercise's checks on it.";
  const reach = sql ? "Your SQL runs with no file or network access, a memory limit, locked settings and a time limit."
    : a === "python_lab" ? "Your script runs as you on this PC, without your sign-in, with time and memory limits. On Windows it runs in an AppContainer by default instead, with no network and no access to your own files. Settings > Advanced > Exercise sandbox says whether that's on."
    : py || a === "pyspark_lab" ? "Your code runs as you on this PC, without your sign-in, with time and memory limits."
    : a === "git_lab" ? "Only Git runs, in a repository made for that run, never in one of your own."
    : ["config_model", "sqlproj_lab", "model_lab", "quiz"].includes(a) ? "Nothing you write runs as code."
    : null;
  return howItWorks("academy.exercise", {
    reads: "This exercise's folder on this PC (academy/<certification>/<exercise>), which holds its data and your answer, and its checks, which ship with KratosForge.",
    changes: `${doing} Reset deletes the exercise's folder, your answer included, and makes it again.`,
    results: "A pass is recorded in Profile for the exercise's objectives, with how many hints you used, and Readiness counts it.",
    more: [["What its label means", ACADEMY_CLASS_MEANS[ex.class] ? `${ACADEMY_CLASS[ex.class]}: ${ACADEMY_CLASS_MEANS[ex.class]}` : null],
      ["What your answer can reach", reach],
      ["What's recorded", "The hints you open and whether you opened the explanation are kept on this PC. A challenge passed with more than one hint, or after opening the explanation, counts as practice, not independent work."]],
  });
}

function academyPanel(aside, ex, ws) {
  const tabs = [["task", "Task"], ["hints", ex.hints ? `Hints (${Math.max(academyPage.hint?.level || 0, ws?.hints_used || 0)} of ${ex.hints} used)` : "Hints"], ["check", "Check"]];
  const body = h("div", { class: "academy-panel-body", role: "tabpanel" });
  fill(aside, h("div", { class: "subtabs", role: "tablist", "aria-label": "Exercise panel" }, tabs.map(([id, label]) =>
    h("button", { class: `tab${academyPage.panel === id ? " active" : ""}`, role: "tab", "aria-selected": academyPage.panel === id ? "true" : "false",
      onclick: () => { academyPage.panel = id; academyPanel(aside, ex, ws); } }, label))), body);
  if (academyPage.panel === "hints") return fill(body, ...academyHints(aside, ex, ws));
  if (academyPage.panel === "check") return fill(body, ...academyCheck(aside, ex, ws));
  fill(body, h("h2", {}, "Scenario"), h("p", {}, ex.scenario),
    h("h2", {}, "Requirements"), h("p", {}, ex.objective_text),
    ex.expected?.description ? h("p", { class: "muted-text small" }, `Expected: ${ex.expected.description}`) : null,
    h("h2", {}, "How it's checked"), h("ul", { class: "academy-list" }, ex.verification.verifies.map((t) => h("li", {}, t))),
    h("p", { class: "muted-text small" }, "It doesn't prove: ", ex.verification.does_not_verify.join(" ")),
    ex.lesson ? h("details", {}, h("summary", {}, "Lesson"), learnLesson(ex.lesson)) : null,
    ex.remediation.length ? h("p", { class: "small" }, `If you're stuck, revisit ${ex.remediation.join(" and ")} in Practice.`) : null);
}

function academyHints(aside, ex, ws) {
  if (!ex.hints) return [h("p", { class: "muted-text" }, "This exercise has no hints.")];
  const hint = academyPage.hint;
  return [h("p", { class: "muted-text small" }, "Hints go from a nudge to nearly the answer. A challenge passed with more than one hint doesn't count as independent."),
    hint ? h("div", { class: "learn-hint", role: "note", tabindex: "-1" }, h("b", {}, `Hint ${hint.level} of ${hint.of}`), h("p", {}, hint.text)) : null,
    !hint || hint.level < hint.of ? btn(hint ? "Show the next hint" : "Show a hint", null, async () => {
      try { academyPage.hint = await rpc("academy_hint", { pack_id: academyPage.pack, exercise_id: ex.id, level: (hint?.level || 0) + 1 }); }
      catch (err) { toast(friendlyError(err).text, true); return; }
      if (!aside.isConnected) return;
      academyPanel(aside, ex, ws);
      // The panel is drawn afresh: focus goes to the hint just shown, which a screen reader reads, not the page.
      aside.querySelector(".learn-hint")?.focus();
    }, "tool outline") : null];
}

// Check names in plain words. Learn's names cover its SQL checks; the Academy's other graders (Python,
// configuration, Git, database projects, pipelines, quizzes) name theirs here, so no raw id is shown.
const ACADEMY_CHECKS = { idempotent: "Same result when run again", config_matches: "Settings match", repo_matches: "Repository matches",
  quiz_score: "Score high enough", project_builds: "Project builds", objects_present: "Objects exist", deploy_safe: "Safe to deploy",
  pipeline_outcome: "Pipeline did what it should", dag_matches: "Steps in the right order", notebook_ran: "Notebook ran",
  artifact_present: "Output exists", schema_matches: "Schema matches", data_quality: "Data passes quality checks", delta_table: "Saved as a Delta table" };
function academyCheckName(kind) {
  return LEARN_CHECKS[kind] || ACADEMY_CHECKS[kind] || kind;
}

function academyCheck(aside, ex, ws) {
  const c = academyPage.check;
  if (!c) {
    return [h("p", { class: "muted-text" }, "Check my work runs these checks on this PC:"),
      h("ul", { class: "learn-checks" }, ex.checks.map((k) => h("li", {}, h("span", { class: "learn-mark", "aria-hidden": "true" }, "○"), h("b", {}, academyCheckName(k))))),
      ws?.last ? h("p", { class: "muted-text small" }, `Last time: ${ws.last.passed ? "passed" : "not yet"}.`) : null];
  }
  if (c.running) return [h("p", { class: "muted-text", role: "status" }, "Checking on this PC...")];
  if (c.error) return [h("p", { class: "learn-error", role: "alert" }, c.error)];
  const passed = c.results.filter((r) => r.passed).length;
  const v = c.verification;
  return [h("div", { role: "status", class: `academy-status${c.passed ? " ok" : ""}` },
    h("span", {}, c.passed ? `✓ Passed: ${passed} of ${c.results.length} checks` : `Not yet: ${passed} of ${c.results.length} checks pass`)),
  h("ul", { class: "learn-checks" }, c.results.map((r) => h("li", { class: r.passed ? "ok" : "no" },
    h("span", { class: "learn-mark", "aria-hidden": "true" }, r.passed ? "✓" : "✗"),
    h("div", {}, h("b", {}, `${academyCheckName(r.kind)}${r.passed ? "" : " (not yet)"}`), h("div", { class: "muted-text small" }, r.message || r.detail))))),
  h("div", {}, h("div", { class: "learn-eyebrow" }, "What this proves"), v.verifies.join(" ")),
  h("div", {}, h("div", { class: "learn-eyebrow" }, "What it doesn't"), v.does_not_verify.join(" ")),
  c.passed ? h("div", {}, h("div", { class: "learn-eyebrow" }, "Explanation"), btn("Read why this works", null, async () => {
    const e = await rpc("academy_explanation", { pack_id: academyPage.pack, exercise_id: ex.id }).catch((err) => { toast(friendlyError(err).text, true); return null; });
    if (e && aside.isConnected) { aside.querySelector(".academy-explain")?.replaceChildren(h("p", {}, e.text)); announce(e.text); }
  }, "tool link"), h("div", { class: "academy-explain" })) : null,
  c.passed ? h("div", { class: "academy-recorded" }, h("b", {}, "Progress"),
    c.recorded ? ` · Recorded for ${ex.objectives.join(", ")} as ${(ACADEMY_MODES[ex.mode] || ex.mode).toLowerCase()} practice${c.hints_used ? `, ${c.hints_used} hint${c.hints_used > 1 ? "s" : ""} used` : ""}. `
      : " · Not recorded: Profile is off or this pass was already recorded today. ",
    h("a", { href: "#", onclick: (e) => { e.preventDefault(); academyPage.open = null; academyPage.tab = "readiness"; render(); } }, "See readiness")) : null,
  c.passed ? academyNextButton(ex) : null];
}

function academyNextButton(ex) {
  const slot = h("div", { class: "row" });
  rpc("academy_readiness", { pack_id: academyPage.pack }).then((r) => {
    const n = (r.next || []).find((x) => x.exercise !== ex.id);
    if (n && slot.isConnected) slot.replaceChildren(btn(`Next: ${n.exercise}`, null, () => academyOpen(n.exercise), "tool primary"));
  }).catch(() => {});
  return slot;
}

async function academyCompare(ex) {
  const yours = academyPage.run;
  await confirmDialog("Compare with the expected result",
    `Expected: ${ex.expected?.description || "see the requirements"}${yours?.columns ? ` Your last run returned ${yours.rows.length}${yours.more ? "+" : ""} rows with columns ${yours.columns.join(", ")}.` : " Run your SQL first to compare."}`,
    "Close", { cancelLabel: "Back" });
}

async function academyReset(ex) {
  const yes = await confirmDialog("Reset this exercise?", `This deletes ${ex.id}'s folder on this PC, your answer included, and makes it again from the start.`,
    "Reset exercise", { danger: true });
  if (!yes) return;
  Object.assign(academyPage, { run: null, check: null, hint: null, panel: "task" });
  await attempt(() => rpc("academy_reset", { pack_id: academyPage.pack, exercise_id: ex.id }), "Could not reset the exercise");
  render();
}

registerFeature({
  id: "academy",
  preview: true,
  rail: { label: "Academy", icon: "beaker", order: 80, bottom: true, also: ["learn"] },
  views: { academy: renderAcademy },
  commands: [
    { label: "Open Academy", icon: "beaker", keywords: "academy certification exam dp-700 study practice readiness", run: () => { academyPage.open = null; go("academy"); } },
    { label: "Academy readiness", icon: "beaker", keywords: "academy readiness exam objectives", run: () => { academyPage.open = null; academyPage.tab = "readiness"; go("academy"); } },
  ],
});
