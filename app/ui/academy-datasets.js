// Academy > Practice > Datasets (Preview, ACP-07 WR-759): board 12 of the program mockups. Made-up business data
// for ten industries with the problems real data has, planted on purpose (academy/datagen.py), made on this PC
// from a seed into one practice DuckDB file (academy_datasets, academy_dataset_make). "Show where they are"
// starts hidden so a learner can hunt for the problems first. Nothing is downloaded or sent anywhere.

const academyDataUi = { open: false, industry: "retail", scale: "S", custom: 500000, seed: 7, show: false, busy: false, last: null };
const ACADEMY_DATA_SIZES = [["S", "Small"], ["M", "Medium"], ["L", "Large"], ["custom", "Custom"]];

function academyDatasetsOpen() {
  Object.assign(academyDataUi, { open: true, show: false });
  academyPage.tab = "practice";
  academyPage.open = null;
  go("academy");
}

async function renderAcademyDatasets(body) {
  const d = await rpc("academy_datasets").catch((err) => {
    if (body.isConnected) fill(body, errorPanel(err, { label: "Couldn't load the practice datasets", retry: () => render() }));
    return null;
  });
  if (!d || !body.isConnected) return;
  const crumb = h("nav", { class: "row academy-data-crumb", "aria-label": "Breadcrumb" },
    h("button", { type: "button", class: "academy-link", onclick: () => { academyDataUi.open = false; render(); } }, "Practice"),
    h("span", { class: "muted-text", "aria-hidden": "true" }, "›"), h("span", { "aria-current": "page" }, "Datasets"));
  const shown = d.made.find((m) => m.industry === academyDataUi.last) || d.made.find((m) => m.industry === academyDataUi.industry) || d.made[0];
  fill(body, crumb, h("div", { class: "academy-data-top" }, academyDataForm(d), shown ? academyDataManifest(d, shown)
    : h("section", { class: "card pad", "aria-labelledby": "academy-data-none" }, h("h2", { id: "academy-data-none" }, "No dataset yet"),
      h("p", { class: "muted-text" }, "Make one on the left. It goes into a practice database on this PC that you can open from a notebook or the SQL editor."))),
  h("p", { class: "muted-text small" }, "Exercises keep their own data; a practice dataset never changes an exercise."));
}

function academyDataNum(n) {
  return Number(n).toLocaleString("en-US");
}

function academyDataForm(d) {
  const ui = academyDataUi;
  const ind = d.industries.find((i) => i.id === ui.industry) || d.industries[0];
  const err = h("p", { class: "academy-data-err", role: "alert" });
  const sizes = h("div", { class: "academy-data-seg", role: "group", "aria-labelledby": "academy-data-size" }, ACADEMY_DATA_SIZES.map(([id, label]) =>
    h("button", { type: "button", "aria-pressed": ui.scale === id ? "true" : "false", onclick: () => { ui.scale = id; render(); } },
      id === "custom" ? label : `${label} · ${academyDataNum(d.scales[id])}${id === "S" ? ` ${ind.plural.transaction}` : ""}`)));
  const custom = h("input", { type: "number", id: "academy-data-custom", min: "100", max: String(d.max_custom), step: "100", value: String(ui.custom),
    oninput: (e) => { ui.custom = e.target.value; } });
  const seed = h("input", { type: "number", id: "academy-data-seed", min: "0", step: "1", value: String(ui.seed),
    "aria-describedby": "academy-data-seed-note", oninput: (e) => { ui.seed = e.target.value; } });
  const make = async () => {
    const sd = Number(ui.seed);
    if (!Number.isInteger(sd) || sd < 0 || sd > 2147483647) { err.textContent = "The seed is a whole number from 0 to 2,147,483,647."; seed.focus(); return; }
    let scale = ui.scale;
    if (scale === "custom") {
      scale = Number(ui.custom);
      if (!Number.isInteger(scale) || scale < 100 || scale > d.max_custom) {
        err.textContent = `A custom size is a whole number from 100 to ${academyDataNum(d.max_custom)}.`; custom.focus(); return;
      }
    }
    err.textContent = "";
    ui.busy = true;
    render();
    const out = await attempt(() => rpc("academy_dataset_make", { industry: ui.industry, scale, seed: sd }), "Could not make the dataset");
    ui.busy = false;
    if (out) { Object.assign(ui, { last: out.manifest.industry, show: false }); toast("Practice dataset made on this PC"); }
    render();
  };
  return h("section", { class: "card pad academy-data-form", "aria-labelledby": "academy-data-make" },
    h("h2", { id: "academy-data-make" }, "Make a practice dataset"),
    h("p", { class: "muted-text small" }, "Made-up business data with the problems real data has, planted on purpose. It's made on this PC from a seed. Nothing is downloaded, and no real people are in it."),
    h("label", { class: "academy-data-field", for: "academy-data-industry" }, h("span", { class: "academy-data-label" }, "Industry"),
      h("select", { id: "academy-data-industry", onchange: (e) => { ui.industry = e.target.value; render(); } }, d.industries.map((i) =>
        h("option", { value: i.id, selected: i.id === ui.industry ? "" : null },
          `${i.name}: ${i.plural.party}, ${i.plural.item}, ${i.plural.transaction}`)))),
    h("div", { class: "academy-data-field" }, h("span", { class: "academy-data-label", id: "academy-data-size" }, "Size"), sizes,
      ui.scale === "custom" ? h("label", { class: "academy-data-field", for: "academy-data-custom" },
        h("span", { class: "small" }, `Number of ${ind.plural.transaction}`), custom) : null,
      h("small", { class: "muted-text" }, ui.scale === "L" || ui.scale === "custom" ? "Large takes about 10 seconds and 150 MB. A custom size takes longer the bigger it is." : "Small and Medium take a second or two.")),
    h("label", { class: "academy-data-field", for: "academy-data-seed" }, h("span", { class: "academy-data-label" }, "Seed"), seed,
      h("small", { class: "muted-text", id: "academy-data-seed-note" }, "The same seed always makes the same data, so a class can share it.")),
    h("div", { class: "academy-data-field" }, h("span", { class: "academy-data-label" }, "Put it in"),
      h("span", {}, "The practice database on this PC, in its own schema named ", h("code", {}, ui.industry), ". Making it again replaces that schema.")),
    err,
    h("div", { class: "row" }, btn(ui.busy ? "Making the dataset..." : "Make the dataset", null, make, "tool primary", ui.busy ? { disabled: "" } : {})));
}

function academyDataProblem(p, ind) {
  const P = ind.plural, cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  return {
    duplicates: `Duplicated ${P.transaction}`,
    invalid_keys: `${cap(ind.party)} keys in the wrong format`,
    orphans: `${cap(P.transaction)} for ${P.party} who don't exist`,
    late_arriving: `${cap(P.transaction)} loaded weeks late`,
    missing_values: "Missing regions and amounts",
    time_zones: "Local times with no time zone",
    schema_drift: "Channel column added part way through the year",
    inconsistent_sources: `${cap(P.party)} in two systems, keyed differently`,
    scd_history: `${cap(ind.party)} history (older versions)`,
    currencies: "Currencies, with daily rates",
  }[p.kind];
}

function academyDataManifest(d, m) {
  const ui = academyDataUi;
  const ind = d.industries.find((i) => i.id === m.industry);
  const size = typeof m.scale === "number" ? `${academyDataNum(m.scale)} ${ind.plural.transaction}` : { S: "small", M: "medium", L: "large" }[m.scale];
  const rows = [["transactions", `transactions (${ind.plural.transaction})`], ["parties", `parties (${ind.plural.party}, with history)`],
    ["items", `items (${ind.plural.item})`], ["fx_rates", "fx_rates"]];
  const problems = m.problems.filter((p) => p.kind !== "sensitive_fields");
  return h("section", { class: "card pad academy-data-made", "aria-labelledby": "academy-data-title" },
    h("div", { class: "row academy-data-head" }, h("h2", { id: "academy-data-title" }, `${m.industry.replace(/_/g, " ")} · ${size} · seed ${m.seed}`),
      h("span", { class: "spacer" }), h("span", { class: "academy-pill local_verified" }, "MADE ON THIS PC")),
    d.made.length > 1 ? h("label", { class: "row small" }, "Show ", h("select", { "aria-label": "Dataset to show", onchange: (e) => { ui.last = e.target.value; render(); } },
      d.made.map((x) => h("option", { value: x.industry, selected: x.industry === m.industry ? "" : null }, x.industry.replace(/_/g, " "))))) : null,
    h("table", { class: "list academy-table" }, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Table"), h("th", { scope: "col", class: "num" }, "Rows"))),
      h("tbody", {}, rows.map(([t, label]) => h("tr", {}, h("th", { scope: "row" }, h("code", {}, `${m.industry}.`), label),
        h("td", { class: "num" }, academyDataNum(m.tables[t])))))),
    h("h3", {}, "Problems planted in it"),
    h("div", { class: "row small" }, h("span", { class: "muted-text", id: "academy-data-show" }, "Show where they are:"),
      h("div", { class: "academy-data-seg", role: "group", "aria-labelledby": "academy-data-show" }, [[false, "Hidden"], [true, "Shown"]].map(([v, label]) =>
        h("button", { type: "button", "aria-pressed": ui.show === v ? "true" : "false", onclick: () => { ui.show = v; render(); } }, label)))),
    h("table", { class: "list academy-table" }, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Problem"),
      ui.show ? h("th", { scope: "col" }, "Where and how to find it") : null, h("th", { scope: "col", class: "num" }, "Rows"))),
    h("tbody", {}, problems.map((p) => h("tr", {}, h("th", { scope: "row" }, academyDataProblem(p, ind)),
      ui.show ? h("td", { class: "small" }, h("code", {}, p.table), ` · ${p.how_to_find}`) : null,
      h("td", { class: "num" }, academyDataNum(p.rows)))))),
    h("p", { class: "muted-text small" }, "Emails and tax IDs look personal but are made up (example.com, SYN-). Treat them as sensitive anyway."),
    h("div", { class: "academy-data-where" }, h("span", { class: "small" }, "Practice database: "), h("code", { class: "small" }, d.database),
      btn("Copy path", null, () => { navigator.clipboard?.writeText(d.database).then(() => toast("Path copied"), () => {}); }, "tool link")));
}
