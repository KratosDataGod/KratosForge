// Settings > Editions (Preview, WR-906/907): My KratosForge, View as, and Compare editions.
// Engine: commercial_service.py. Everything here only reads. View as is a preview of what an edition or
// plan includes: it never grants or removes anything (Chris, 2026-12-11: "always a way to toggle between
// the different licensing types and see the features"). While KratosForge is in Community Preview every
// capability that exists stays available, whatever the edition.

const editionsView = { target: null, from: "community", to: "professional" };

// Only Experimental is marked in View as: the whole tab is already Preview.
const READINESS_TEXT = {
  concept: "Planned", experimental: "Experimental", community_preview: "Community Preview",
  public_preview: "Public Preview", commercially_ready: "Ready", enterprise_ready: "Enterprise ready",
};

const LICENSE_STATE_TEXT = { active: "Active", trial: "Trial", grace: "Grace period", expired: "Expired", revoked: "Revoked" };

const FAMILY_TEXT = {
  platform: "Platform", academy: "Academy", professional: "Professional", enterprise: "Enterprise",
  marketplace: "Marketplace", partner: "Partner Program",
};

async function renderEditionsTab(box) {
  if (!box.childElementCount) box.replaceChildren(loading());
  const status = await rpc("commercial_status").catch((err) => ({ error: friendlyError(err).text }));
  if (!box.isConnected) return;
  if (status.error) {
    box.replaceChildren(h("p", { class: "muted-text" }, `Editions load once the local engine is running. ${status.error}`));
    return;
  }
  const targets = status.view_targets || [];
  const names = Object.fromEntries(targets.map((t) => [t.id, t.name]));
  if (!editionsView.target || !names[editionsView.target]) editionsView.target = status.licence.edition;
  const refresh = () => renderEditionsTab(box);
  const cards = [editionsMineCard(status, names), await editionsViewAsCard(targets, refresh),
    await editionsCompareCard(targets.filter((t) => t.kind === "edition"), refresh)];
  if (status.mode === "development") cards.push(await editionsMatrixCard());
  if (box.isConnected) box.replaceChildren(...cards.filter(Boolean));
}

function editionsMineCard(status, names) {
  const preview = status.mode !== "commercial";
  const cell = (label, value, help) => h("div", { class: "edition-cell" },
    h("div", { class: "muted-text small" }, label), h("div", { class: "edition-value" }, value),
    help ? h("p", { class: "muted-text small" }, help) : null);
  const lic = status.licence || {};
  return h("section", { class: "card pad" },
    h("div", { class: "row" }, h("h2", {}, "My KratosForge"), previewTag()),
    h("p", { class: "muted-text small" }, preview
      ? "Everything that exists today stays available while editions are being shaped. Prices aren't set yet."
      : "Your edition and license."),
    h("div", { class: "edition-grid" },
      cell("Edition", [names[lic.edition] || lic.edition, " ", preview ? h("span", { class: "pill-s neu" }, "Community Preview") : null]),
      cell("License", lic.state === "none" ? "No license needed" : LICENSE_STATE_TEXT[lic.state] || lic.state,
        "KratosForge works offline. A license never changes your Fabric, Databricks or Snowflake permissions."),
      cell("Organization", lic.organization || "Not part of an organization",
        "Team and Enterprise seats are assigned by your organization's admin."),
      cell("Membership", (lic.attributes || []).includes("founding_forger") ? "Founding Forger" : "None",
        "Founding Forger shows on your profile beside your rank. It never replaces an earned rank.")),
    h("p", { class: "muted-text small" }, `${status.features.included} capabilities are in your edition. `
      + `${status.features.preview_access} more are open to you during Community Preview.`));
}

async function editionsViewAsCard(targets, refresh) {
  const option = (t) => h("option", { value: t.id, selected: t.id === editionsView.target ? true : null }, t.name);
  const pick = h("select", { id: "editions-view-as", onchange: (e) => { editionsView.target = e.target.value; refresh(); } },
    h("optgroup", { label: "Editions" }, targets.filter((t) => t.kind === "edition").map(option)),
    h("optgroup", { label: "Plans and license types" }, targets.filter((t) => t.kind !== "edition").map(option)));
  const head = h("div", { class: "row wrap" }, h("h2", { class: "grow" }, "View as"),
    h("label", { for: "editions-view-as", class: "muted-text small" }, "Edition or plan"), pick);
  const view = await rpc("commercial_view_as", { target: editionsView.target }).catch((err) => ({ error: friendlyError(err).text }));
  if (view.error) return h("section", { class: "card pad" }, head, h("p", { class: "fail-text small" }, view.error));
  const built = view.features.filter((f) => f.status !== "planned");
  const byFamily = {};
  for (const f of built) (byFamily[f.family] = byFamily[f.family] || []).push(f);
  const who = view.plan ? view.plan.name : view.edition.name;
  return h("section", { class: "card pad" }, head,
    h("p", { class: "muted-text small" }, `${view.note} ${view.counts.included} of ${built.length} capabilities are in ${who}.`
      + (view.attributes.includes("founding_forger") ? " Includes Founding Forger membership." : "")),
    Object.entries(byFamily).map(([family, items]) => h("details", { class: "edition-family", open: family === "professional" ? true : null },
      h("summary", {}, `${FAMILY_TEXT[family] || family} (${items.filter((f) => f.included).length} of ${items.length})`),
      h("ul", { class: "plain edition-list" }, items.map((f) => h("li", { class: f.included ? "in" : "out" },
        h("span", { class: "edition-mark", "aria-hidden": "true" }, f.included ? "✓" : "–"),
        h("span", { class: "sr-only" }, f.included ? "Included: " : "Not included: "),
        h("b", {}, f.name), " ", h("span", { class: "muted-text small" }, f.value),
        f.readiness === "experimental" ? h("span", { class: "pill-s neu" }, READINESS_TEXT.experimental) : null))))));
}

function editionPrice(e) {
  const p = (e && e.price) || {};
  if (p.amount_usd === 0) return "Free";
  if (p.amount_usd == null) return "Price not set";
  return `$${p.amount_usd.toLocaleString()}${p.amount_usd_max ? "+" : ""} a year, proposed`;
}

async function editionsCompareCard(editions, refresh) {
  const select = (key) => h("select", { id: `editions-${key}`,
    onchange: (e) => { editionsView[key] = e.target.value; refresh(); } },
  editions.map((t) => h("option", { value: t.id, selected: t.id === editionsView[key] ? true : null }, t.name)));
  const out = await rpc("commercial_compare", { current: editionsView.from, other: editionsView.to }).catch((err) => ({ error: friendlyError(err).text }));
  let body;
  if (out.error) body = h("p", { class: "fail-text small" }, out.error);
  else if (Object.keys(out.adds).length === 0) body = h("p", { class: "muted-text small" }, `${out.other.name} adds nothing over ${out.current.name}.`);
  else {
    body = Object.entries(out.adds).map(([family, items]) => [h("h3", {}, FAMILY_TEXT[family] || family),
      h("ul", { class: "plain edition-list" }, items.map((f) => h("li", {}, h("b", {}, f.name), " ",
        f.status === "planned" ? h("span", { class: "pill-s neu" }, "Planned") : null,
        h("div", { class: "muted-text small" }, f.value))))]);
  }
  return h("section", { class: "card pad" },
    h("h2", {}, "Compare editions"),
    h("div", { class: "row wrap" }, h("label", { for: "editions-from", class: "muted-text small" }, "From"), select("from"),
      h("label", { for: "editions-to", class: "muted-text small" }, "to"), select("to")),
    out.error ? null : h("p", { class: "muted-text small" },
      `${out.current.name}: ${editionPrice(out.current)}. ${out.other.name}: ${editionPrice(out.other)}. Learning is free in every edition.`),
    body);
}

// The product owner's matrix: only when the engine runs in Development Mode (an environment variable,
// FABRIC_DESKTOP_COMMERCIAL_DEV). It holds nothing secret: the same catalog ships in every build.
async function editionsMatrixCard() {
  const m = await rpc("commercial_matrix").catch(() => null);
  if (!m) return null;
  return h("section", { class: "card pad" },
    h("div", { class: "row" }, h("h2", {}, "Edition matrix"), h("span", { class: "pill-s neu" }, "Development build")),
    h("p", { class: "muted-text small" }, `Catalog ${m.catalog_version}. Change it in commercial/catalog.json through a reviewed pull request.`),
    h("div", { class: "table-scroll" }, h("table", { class: "edition-matrix" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Capability"), m.editions.map((e) => h("th", { scope: "col" }, e)))),
      h("tbody", {}, m.rows.map((r) => h("tr", {}, h("th", { scope: "row" }, r.name),
        m.editions.map((e) => h("td", {}, r.included[e]
          ? [h("span", { "aria-hidden": "true" }, "✓"), h("span", { class: "sr-only" }, "Included")]
          : h("span", { class: "sr-only" }, "Not included")))))),
      h("tfoot", {}, h("tr", {}, h("th", { scope: "row" }, "Included"), m.editions.map((e) => h("td", {}, String(m.totals[e]))))))));
}
