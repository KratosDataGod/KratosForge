// Settings > Platform parity (Preview, PAR-004): how close KratosForge comes to Microsoft Fabric, Azure
// Databricks and Snowflake, one platform at a time, at five levels judged on their own. Every status is
// parity.matrix() in this build (parity_matrix); nothing here raises one. A cell opens its evidence: the
// note, the test files that back it and the recorded live run, if any. Plan shows each area's family,
// priority, where it runs, next items and owner (PLANS in the same module). Reading it calls no platform.
// Approved mockup: ux/platform-parity/mockup.html, screens 1a to 1e.

const parityView = { platform: "fabric", mode: "levels", sel: null, data: null };
const PARITY_SHOW = { not_assessed: "·", missing: "Missing", partial: "Partial", built: "Built", verified: "Verified" };
const PARITY_TONE = { not_assessed: "na", missing: "neu", partial: "wrn", built: "info", verified: "pass" };
const PARITY_LEGEND = [["not_assessed", "Not assessed yet. Counts as neither missing nor done."], ["missing", "Checked: not done"],
  ["partial", "Some of it"], ["built", "Done, with tests against fakes"], ["verified", "Built, and a recorded live run backs it"]];

function parityCell(status, attrs = {}) {
  const label = status === "not_assessed" ? "Not assessed" : PARITY_SHOW[status];
  return h(attrs.onclick ? "button" : "span", { class: `pill-s parity-cell ${PARITY_TONE[status] || "neu"}`, type: attrs.onclick ? "button" : null,
    "aria-label": attrs["aria-label"] || label, ...attrs }, PARITY_SHOW[status] || status);
}

// retry: the person pressed Try again, whose button the redraw removes, so focus moves to the new first control.
async function renderParityTab(box, retry = false) {
  if (!parityView.data) {
    box.replaceChildren(loading("Reading parity.py…"));
    const data = await attempt(() => rpc("parity_matrix"), "Couldn't read the parity matrix");
    if (!box.isConnected) return;
    if (!data) {
      box.replaceChildren(h("section", { class: "card pad platform-parity", "aria-label": "Platform parity" },
        h("p", { role: "alert" }, "Couldn't read the parity matrix. Reopen Settings, or restart KratosForge if it keeps failing."),
        btn("Try again", "sync", () => renderParityTab(box, true), "tool outline")));
      if (retry) box.querySelector("button")?.focus();
      return;
    }
    parityView.data = data;
  }
  paritySync(box);
  if (retry) box.querySelector("button")?.focus();
}

function paritySync(box) {
  const m = parityView.data;
  const plat = m.platforms[parityView.platform] || m.platforms.fabric;
  const seg = (items, current, pick, label) => h("div", { class: "segs", role: "group", "aria-label": label },
    items.map(([id, text]) => h("button", { type: "button", class: id === current ? "seg on" : "seg", "aria-pressed": String(id === current),
      onclick: () => { pick(id); paritySync(box); } }, text)));
  const head = h("div", { class: "row wrap parity-head" },
    seg(Object.entries(m.platforms).map(([id, p]) => [id, p.label]), parityView.platform, (id) => { parityView.platform = id; parityView.sel = null; }, "Platform"),
    h("span", { class: "grow" }),
    seg([["levels", "Levels"], ["plan", "Plan"]], parityView.mode, (id) => { parityView.mode = id; }, "View"));
  const intro = h("p", { class: "muted-text small parity-intro" },
    `How close KratosForge comes to ${plat.label}, area by area. Each level is judged on its own: a familiar screen isn't workflow parity, `
    + "and a run that works on this PC isn't proof of the same answers in the cloud. Every status comes from the code and its tests in this build. ",
    h("b", {}, "Verified"), " needs a recorded run against the real platform.");
  const body = parityView.mode === "plan" ? parityPlan(m, plat) : parityLevels(m, plat, box);
  const card = h("section", { class: "card pad platform-parity", "aria-label": "Platform parity" }, head, intro, h("div", { class: "parity-body" }, body));
  const evidence = parityView.mode === "levels" && parityView.sel ? parityEvidence(m, plat) : null;
  // Every pick redraws the tab, so the control that was picked by keyboard keeps the focus.
  const had = box.contains(document.activeElement) ? document.activeElement : null;
  const key = had && (had.getAttribute("aria-label") || had.textContent);
  box.replaceChildren(...[card, evidence].filter(Boolean));
  if (key) [...box.querySelectorAll("button")].find((b) => (b.getAttribute("aria-label") || b.textContent) === key)?.focus();
}

function parityLevels(m, plat, box) {
  const levels = Object.entries(m.levels);
  return [h("div", { class: "table-wrap" }, h("table", { class: "list parity-matrix" },
    h("thead", {}, h("tr", {}, h("th", {}, "Area"), levels.map(([, label]) => h("th", {}, label)))),
    h("tbody", {}, plat.areas.map((a) => h("tr", {}, h("td", {}, h("b", {}, a.label)),
      levels.map(([lv, label]) => {
        const on = parityView.sel?.[0] === a.id && parityView.sel?.[1] === lv;
        const status = a.levels[lv].status;
        return h("td", {}, parityCell(status, { class: `pill-s parity-cell ${PARITY_TONE[status]}${on ? " sel" : ""}`, "aria-pressed": String(on),
          "aria-label": `${a.label}, ${label}: ${status === "not_assessed" ? "Not assessed" : PARITY_SHOW[status]}`,
          onclick: () => { parityView.sel = on ? null : [a.id, lv]; paritySync(box); } }));
      })))))),
  h("div", { class: "parity-legend" }, PARITY_LEGEND.map(([s, text]) => h("span", {}, parityCell(s), " ", text)))];
}

// The recorded run as parity.py writes it ("KUDP comparison, 2026-10-29, re-run 2026-11-03 (docs/platforms.md,
// Live runs)"): its name bold, the rest as written, and the docs reference as a Live runs link.
function parityLive(live) {
  const text = live.replace(/\s*\(docs\/platforms\.md, Live runs\)\s*$/, "");
  const cut = text.indexOf(",");
  return h("div", { class: "parity-ev small" }, cut > 0 ? [h("b", {}, text.slice(0, cut)), text.slice(cut)] : text, ". ",
    docLink("platforms.md#live-runs", "Live runs"));
}

function parityEvidence(m, plat) {
  const [areaId, lv] = parityView.sel;
  const area = plat.areas.find((a) => a.id === areaId);
  if (!area) return null;
  const cell = area.levels[lv];
  const note = cell.note || (cell.status === "not_assessed" ? "Not assessed yet. Counts as neither missing nor done." : "");
  return h("section", { class: "card pad parity-evidence", "aria-label": "Evidence" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, `${area.label} · ${m.levels[lv]}`), parityCell(cell.status)),
    note ? h("p", {}, note) : null,
    h("h3", {}, "Tests that back it"),
    cell.tests.length ? h("ul", { class: "small parity-tests" }, cell.tests.map((t) => h("li", { class: "mono" }, t)))
      : h("p", { class: "muted-text small" }, "None."),
    h("h3", {}, "Live runs"),
    cell.live ? parityLive(cell.live) : h("p", { class: "muted-text small" }, "None recorded."),
    h("p", { class: "muted-text small" }, `From parity.py in this build (${state.build || "unknown"}). The same table is in the docs, and a test keeps the two equal.`));
}

function parityPlan(m, plat) {
  return [h("div", { class: "table-wrap" }, h("table", { class: "list parity-plan" },
    h("thead", {}, h("tr", {}, ["Area", "Family", "Priority", "Runs", "Next items", "Owner"].map((t) => h("th", {}, t)))),
    h("tbody", {}, plat.areas.map((a) => h("tr", {}, h("td", {}, h("b", {}, a.label)),
      h("td", {}, `${a.plan.family} ${m.families[a.plan.family] || ""}`), h("td", {}, a.plan.priority), h("td", {}, m.modes[a.plan.mode] || a.plan.mode),
      h("td", { class: "mono" }, a.plan.items.join(", ") || "·"), h("td", {}, a.plan.owner === "unassigned" ? "Not assigned" : a.plan.owner)))))),
  h("p", { class: "muted-text small" }, "A plan says what's next, not what's done, and never raises a status. ", h("b", {}, "Runs"),
    " is where the area's work runs today, never more than its cells show.")];
}

registerFeature({
  id: "platformParity",
  preview: true,
  commands: [
    { label: "Platform parity", icon: "layers", keywords: "parity fabric databricks snowflake levels plan verified",
      run: () => { state.settingsTab = "parity"; go("settings"); } },
  ],
});
