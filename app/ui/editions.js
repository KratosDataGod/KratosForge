// Settings > Editions (Preview, WR-906/907): My KratosForge, View as, and Compare editions.
// Engine: commercial_service.py. Everything here only reads. View as is a preview of what an edition or
// plan includes: it never grants or removes anything (Chris, 2026-12-11: "always a way to toggle between
// the different licensing types and see the features"). While KratosForge is in Community Preview every
// capability that exists stays available, whatever the edition.

const editionsView = { target: null, from: "community", to: "professional", licenseResult: null };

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

// after: what to do once the tab is drawn again, so keyboard and screen reader users keep their place:
// { focus: element id, say: id of an element whose text is announced }.
async function renderEditionsTab(box, after = null) {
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
  const refresh = (next) => renderEditionsTab(box, next);
  const cards = [editionsMineCard(status, names), editionsLicenseCard(status, names, refresh), await editionsViewAsCard(targets, refresh),
    await editionsCompareCard(targets.filter((t) => t.kind === "edition"), refresh)];
  if (status.mode === "development") cards.push(await editionsMatrixCard());
  if (!box.isConnected) return;
  box.replaceChildren(...cards.filter(Boolean));
  if (after && after.focus) { const el = document.getElementById(after.focus); if (el) el.focus(); }
  // A bad result is a fresh role=alert, which is read as it appears; announce only the others.
  if (after && after.say) { const el = document.getElementById(after.say); if (el && el.getAttribute("role") !== "alert") announce(el.textContent); }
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

// Settings > Editions > License (WR-913, mockup approved by Chris 2026-12-27). A license file is read
// here and checked on this PC by the engine; it is kept only when it checks out. Order numbers need the
// license service, which isn't set up yet, and the engine says so without going online.
const LICENSE_RESULT = {
  ok: ["ok", "License added", (s, names) => `${names[s.licence.edition] || s.licence.edition} is active${s.licence.ends ? ` until ${dateText(s.licence.ends)}` : ""}.`],
  checked: ["ok", "License checked", (s, names) => `${names[s.licence.edition] || s.licence.edition} is active${s.licence.ends ? ` until ${dateText(s.licence.ends)}` : ""}.`],
  untrusted_key: ["bad", "This license wasn't issued by KratosForge", () => "Open the license file from your KratosForge receipt email, or use your order number instead."],
  bad_signature: ["bad", "This license file has been changed and can't be used", () => "Open the original file from your email, or use your order number instead."],
  malformed: ["bad", "This isn't a KratosForge license file", () => "Open the license file from your purchase email. It is a small .json file."],
  unknown_format: ["bad", "This isn't a KratosForge license file", () => "Open the license file from your purchase email. It is a small .json file."],
  bad_payload: ["bad", "This license file can't be used", () => "It was issued for something this version of KratosForge doesn't know. Update KratosForge, then try again."],
  clock_rollback: ["bad", "Your PC's date and time look wrong", () => "Your PC's date is earlier than your license's last check. Turn on Set time automatically in Windows Settings > Time & language, then try again."],
  bad_order: ["bad", "That isn't an order number", () => "Order numbers start with txn_ and are on your receipt email."],
  order_not_found: ["bad", "That order number wasn't found", () => "Check it against your receipt email. A new order can take a minute to appear, so try again shortly."],
  service_unavailable: ["warn", "Order numbers don't work yet", () => "KratosForge's license service isn't set up yet. Open the license file from your email instead."],
  removed: ["ok", "License removed", () => "KratosForge is back to Community. Your notebooks, projects and data aren't touched."],
};

function editionsLicenseMessage(status, names) {
  const lic = status.licence || {};
  const last = editionsView.licenseResult;
  let kind, title, text;
  if (last && LICENSE_RESULT[last.result]) {
    const [k, t, f] = LICENSE_RESULT[last.result];
    [kind, title, text] = [k, t, f({ licence: last.licence || lic }, names)];
  } else if (lic.state === "grace") {
    [kind, title, text] = lic.reconnect
      ? ["warn", "Connect to the internet to renew your license check", `Everything keeps working until ${dateText(lic.grace_ends)}. KratosForge renews the check by itself the next time this PC is online.`]
      : ["warn", "Your license has ended", `Everything keeps working until ${dateText(lic.grace_ends)}. To keep ${names[lic.edition] || lic.edition}, renew from your receipt email.`];
  } else if (lic.state === "expired" && status.licence_kept) {
    [kind, title, text] = ["warn", "Your license has ended", `KratosForge is back to Community. Your work is all still here. To get ${names[lic.edition] || "your edition"} back, renew from your receipt email.`];
  } else if (lic.state === "revoked") {
    [kind, title, text] = ["warn", "This license was refunded", "KratosForge is back to Community. If that's a mistake, contact support with your order number."];
  } else return null;
  return h("div", { class: `license-msg ${kind}`, id: "license-msg", role: kind === "bad" ? "alert" : "status" }, h("b", {}, title), " ", text);
}

function editionsLicenseCard(status, names, refresh) {
  const lic = status.licence || {};
  const kept = status.licence_kept && status.licence_result === "ok";
  // After a result, focus goes where the person carries on: the License heading when the license
  // changed, the order number when it was the order that failed, otherwise back to Open license file.
  const act = async (method, params) => {
    const res = await attempt(() => rpc(method, params), "License not checked");
    if (!res) return;
    editionsView.licenseResult = method === "commercial_licence_check" && res.result === "ok" ? { ...res, result: "checked" } : res;
    const changed = ["ok", "removed"].includes(res.result) || method === "commercial_licence_check";
    const focus = changed ? "license-heading" : method === "commercial_licence_order" ? "license-order" : "license-open";
    refresh({ focus, say: "license-msg" });
  };
  const file = h("input", { type: "file", id: "license-file", accept: ".json,application/json", hidden: true, "aria-label": "License file",
    onchange: async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 64 * 1024) { editionsView.licenseResult = { result: "malformed" }; refresh({ focus: "license-open", say: "license-msg" }); return; }
      act("commercial_licence_add", { content: await f.text() });
    } });
  const badOrder = ["bad_order", "order_not_found"].includes((editionsView.licenseResult || {}).result);
  const order = h("input", { id: "license-order", autocomplete: "off", spellcheck: false, placeholder: "txn_01h...",
    "aria-invalid": badOrder ? "true" : null, "aria-describedby": badOrder ? "license-msg" : null });
  const add = h("div", { class: "license-ways" },
    h("div", { class: "license-way" }, h("b", {}, "Open a license file"),
      h("p", { class: "muted-text small" }, "Works without an internet connection, for offline and locked-down PCs."),
      file, btn("Open license file…", null, () => file.click(), "tool primary", { id: "license-open" })),
    h("div", { class: "license-way" }, h("b", {}, "Use my order number"),
      h("p", { class: "muted-text small" }, "Gets your license from KratosForge's license service."),
      h("label", { for: "license-order", class: "muted-text small" }, "Order number"),
      h("div", { class: "row wrap" }, order, btn("Get license", null, () => act("commercial_licence_order", { order_ref: order.value.trim() })))));
  const details = kept ? h("dl", { class: "license-details" },
    [["Edition", names[lic.edition] || lic.edition], ["Type", `${lic.kind === "organization" ? "Organization" : "Individual"}, ${lic.seats} seat${lic.seats === 1 ? "" : "s"}`],
      ["Order number", status.licence_order_ref || "Not applicable"], ["Ends", lic.perpetual ? "Doesn't end" : dateText(lic.ends)],
      ["Works offline until", lic.grace_ends ? `${dateText(lic.grace_ends)}, with reminders` : lic.offline_until ? dateText(lic.offline_until) : "Not applicable"],
      ["Last checked", status.licence_checked ? dateTimeText(status.licence_checked) : "Not applicable"]]
      .flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])) : null;
  return h("section", { class: "card pad", id: "license-card" },
    h("div", { class: "row" }, h("h2", { id: "license-heading", tabindex: "-1" }, "License"), previewTag()),
    editionsLicenseMessage(status, names),
    kept ? [details, h("div", { class: "row wrap" },
      btn("Check now", null, () => act("commercial_licence_check", {})),
      btn("Remove license", null, async () => {
        if (await confirmDialog("Remove this license?", "KratosForge goes back to Community. Your work isn't touched.", "Remove", { danger: true })) act("commercial_licence_remove", {});
      })),
    h("p", { class: "muted-text small" }, "Removing a license returns you to Community. Your notebooks, projects and data aren't touched.")]
      : [h("p", { class: "muted-text small" }, "After you buy, you get a license file by email and an order number. Either one works. A license never changes your Fabric, Databricks or Snowflake permissions."), add],
    h("p", { class: "muted-text small" }, "KratosForge checks the license on this PC. Offline, a license keeps working for 30 days from the last check, then 30 more days with a reminder. A license check never stops a notebook, pipeline or job that is running, and if a license ends nothing you made is deleted or locked."));
}

async function editionsViewAsCard(targets, refresh) {
  const option = (t) => h("option", { value: t.id, selected: t.id === editionsView.target ? true : null }, t.name);
  const pick = h("select", { id: "editions-view-as", onchange: (e) => { editionsView.target = e.target.value; refresh({ focus: "editions-view-as", say: "editions-view-as-count" }); } },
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
    h("p", { class: "muted-text small", id: "editions-view-as-count" }, `${view.note} ${view.counts.included} of ${built.length} capabilities are in ${who}.`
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
    onchange: (e) => { editionsView[key] = e.target.value; refresh({ focus: `editions-${key}` }); } },
  editions.map((t) => h("option", { value: t.id, selected: t.id === editionsView[key] ? true : null }, t.name)));
  const out = await rpc("commercial_compare", { current: editionsView.from, other: editionsView.to }).catch((err) => ({ error: friendlyError(err).text }));
  let body;
  if (out.error) body = h("p", { class: "fail-text small" }, out.error);
  else if (Object.keys(out.adds).length === 0) {
    // An edition whose own capabilities are all still concepts (Academy Plus today) shows as planned.
    body = out.planned.length
      ? h("p", { class: "muted-text small" }, h("span", { class: "pill-s neu" }, "Planned"), ` ${out.other.name} has nothing built of its own yet.`)
      : h("p", { class: "muted-text small" }, `${out.other.name} adds nothing over ${out.current.name}.`);
  }
  else {
    body = Object.entries(out.adds).map(([family, items]) => [h("h3", {}, FAMILY_TEXT[family] || family),
      h("ul", { class: "plain edition-list" }, items.map((f) => h("li", {}, h("b", {}, f.name), " ",
        f.status === "planned" ? h("span", { class: "pill-s neu" }, "Planned")
          : f.readiness === "experimental" ? h("span", { class: "pill-s neu" }, READINESS_TEXT.experimental) : null,
        h("div", { class: "muted-text small" }, f.value))))]);
  }
  return h("section", { class: "card pad" },
    h("h2", {}, "Compare editions"),
    h("div", { class: "row wrap" }, h("label", { for: "editions-from", class: "muted-text small" }, "From"), select("from"),
      h("label", { for: "editions-to", class: "muted-text small" }, "to"), select("to")),
    out.error ? null : h("p", { class: "muted-text small" },
      `${out.current.name}: ${editionPrice(out.current)}. ${out.other.name}: ${editionPrice(out.other)}. Learning is free in every edition.`),
    body,
    // Concepts are never part of an edition (PF-23): they show apart, so nobody reads them as on offer.
    out.error || !(out.planned || []).length ? null : h("p", { class: "muted-text small", id: "editions-planned" },
      `Planned for ${out.other.name} once built, and not part of any edition yet: ${out.planned.map((f) => f.name).join(", ")}.`));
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
