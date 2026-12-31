// Forge Blocks (WR-852, WR-853; Preview): the notebook's Blocks tab and configure pane, and the
// Library page. A block is a form that writes plain Polars, DuckDB or PySpark code
// (sidecar/fabric_desktop/forge_blocks); Insert adds a Markdown and a code cell below the selected
// cell, and nothing runs until the person runs them. Saved blocks and cells live in a library folder:
// "My library" on this PC, or a repository's forge-library folder (forge_blocks_service.py).
// Approved mockup: https://claude.ai/artifact/TdjHjmsj1ghxqF1s4HSuCa (Chris, 2026-12-09).

const fbs = {
  catalog: null,      // forge_blocks_catalog's answer
  query: "",
  category: "",
  open: false,        // the configure pane
  block: null,        // forge_block_describe's answer for the block being configured
  config: {},
  engine: "polars",
  result: null,       // forge_block_generate's answer for config + engine
  more: false,        // "More settings" shows the variable names
  lib: { place: "mine", query: "", favorites: false, data: null, standard: false },
};

function forgeBlocksShown() {
  return previewShown();  // features.js: Forge Blocks are Preview, so they hide with the other previews
}

async function fbCatalog() {
  if (!fbs.catalog) fbs.catalog = await rpc("forge_blocks_catalog");
  return fbs.catalog;
}

// Where a block has really been run, as three chips: this PC, Fabric and Databricks. Verified only
// where a recorded run passed (forge_blocks.compatibility); everything else says not run yet.
function fbPlaces(compat, engine) {
  const rows = compat?.[engine] || {};
  const pick = (ids) => {
    const found = ids.map((id) => rows[id]).filter(Boolean);
    if (!found.length) return { status: "unsupported", note: "No version for this engine." };
    return found.find((r) => r.status === "verified") || found.find((r) => r.status === "partial") || found[0];
  };
  const word = { verified: "verified", partial: "partly works", unverified: "not run yet", unsupported: "not available" };
  const cls = { verified: "pass", partial: "wrn", unverified: "neu", unsupported: "fail" };
  return [["This PC", ["local_polars", "local_duckdb", "local_spark"]], ["Fabric", ["fabric_python", "fabric_spark"]],
    ["Databricks", ["databricks_spark"]]].map(([label, ids]) => {
    const r = pick(ids);
    return h("span", { class: `pill-s ${cls[r.status] || "neu"}`, title: r.note || null }, `${label}: ${word[r.status] || r.status}`);
  });
}

// ---------- the Blocks tab in the notebook's Explorer ----------

function fbExplorer() {
  const box = h("div", { class: "fb-explorer" }, h("p", { class: "muted-text" }, "Loading blocks…"));
  fbCatalog().then(() => fbDrawExplorer(box), (err) => box.replaceChildren(h("p", { class: "error-text" }, `Couldn't read the blocks: ${friendlyError(err).text}`)));
  return box;
}

function fbDrawExplorer(box) {
  const cat = fbs.catalog;
  const words = fbs.query.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = cat.blocks.filter((b) => (!fbs.category || b.category === fbs.category)
    && words.every((w) => [b.id, b.name, b.description, b.category_label, ...(b.tags || [])].join(" ").toLowerCase().includes(w)));
  const list = h("div", { class: "fb-list" });
  const drawList = () => list.replaceChildren(...(shown.length ? shown.map((b) => h("button", {
    class: `fb-item${fbs.block?.id === b.id && fbs.open ? " active" : ""}`, "data-block": b.id, onclick: () => fbOpen(b.id),
  }, h("div", { class: "t" }, b.name), h("div", { class: "d" }, b.description),
    h("div", { class: "e" }, b.engines.map((e) => cat.engines[e] || e).join(" · "))))
    : [h("p", { class: "muted-text" }, "No block matches. Try fewer words.")]));
  drawList();
  const cats = [...new Set(cat.blocks.map((b) => b.category))];
  box.replaceChildren(
    h("label", { class: "field" }, "Search blocks", h("input", { type: "search", value: fbs.query, placeholder: "required, dedupe, hash…",
      onfocus: () => { fbs.inSearch = true; },
      oninput: (e) => { fbs.query = e.target.value; fbDrawExplorer(box); box.querySelector("input")?.focus(); } })),
    h("div", { class: "fb-cats", role: "group", "aria-label": "Category" }, cats.map((c) => h("button", {
      class: `fb-cat${fbs.category === c ? " on" : ""}`, "aria-pressed": String(fbs.category === c),
      onclick: () => { fbs.category = fbs.category === c ? "" : c; fbs.inSearch = false; fbDrawExplorer(box);
        box.querySelectorAll(".fb-cat")[cats.indexOf(c)]?.focus(); },
    }, cat.categories[c] || c))),
    list,
    h("p", { class: "muted-text" }, `${cat.blocks.length} blocks. `, h("button", { class: "link-btn", onclick: () => go("forgeLibrary") }, "My library")));
  const input = box.querySelector("input");
  // a redraw puts focus back in Search only when it was there, so it never pulls focus out of the pane
  if (input && document.activeElement !== input && fbs.query && fbs.inSearch) { input.focus(); input.setSelectionRange(fbs.query.length, fbs.query.length); }
  fbFocusClosedBlock();
}

// After Close the block, focus goes back to that block in the list (the list may draw a moment later).
function fbFocusClosedBlock() {
  if (!fbs.focusBlock) return;
  const item = [...document.querySelectorAll(".fb-explorer .fb-item")].find((el) => el.dataset.block === fbs.focusBlock);
  if (item) { item.focus(); fbs.focusBlock = null; }
}

// ---------- the configure pane ----------

async function fbOpen(blockId, config = null, engine = null) {
  const desc = await attempt(() => rpc("forge_block_describe", { block: blockId }), "Couldn't open the block");
  if (!desc) return;
  fbs.block = desc;
  fbs.config = {};
  for (const p of desc.parameters) if (p.default !== undefined) fbs.config[p.name] = p.default;
  if (config) Object.assign(fbs.config, config);
  const engines = Object.keys(desc.implementations);
  fbs.engine = engine && engines.includes(engine) ? engine : engines.includes(fbs.engine) ? fbs.engine : engines[0];
  fbs.open = true;
  fbs.inSearch = false;
  fbs.result = null;
  renderNotebook();
  document.querySelector(".fbpane select")?.focus();  // keyboard users land in the pane they opened
  fbRegenerate();
}

function fbClose() {
  fbs.open = false;
  fbs.focusBlock = fbs.block?.id || null;
  renderNotebook();
  fbFocusClosedBlock();
}

let fbTimer = null;
function fbRegenerate() {
  clearTimeout(fbTimer);
  fbTimer = setTimeout(async () => {
    const b = fbs.block;
    if (!b) return;
    const config = {};
    for (const p of b.parameters) {
      const v = fbs.config[p.name];
      if (v === undefined || v === "" || (Array.isArray(v) && !v.length)) continue;
      config[p.name] = v;
    }
    try {
      fbs.result = await rpc("forge_block_generate", { block: b.id, config, engine: fbs.engine });
    } catch (err) {
      fbs.result = { ok: false, errors: { "": [friendlyError(err).text] } };
    }
    fbDrawPreview();
  }, 200);
}

function forgeBlockPanel(nb) {
  if (!fbs.open || !fbs.block || !forgeBlocksShown()) return null;
  if (nb.comments?.open || nb.prove?.open) return null;  // the one opened last shows
  const b = fbs.block;
  const engines = Object.keys(b.implementations);
  const field = (p) => fbField(p);
  const main = b.parameters.filter((p) => p.type !== "variable");
  const names = b.parameters.filter((p) => p.type === "variable");
  if (fbs.result) setTimeout(fbDrawPreview, 0);  // a redraw of the notebook keeps the code already written
  return h("aside", { class: "commentspane fbpane", "aria-label": "Configure block" },
    h("div", { class: "explorer-head" }, b.name, " ", previewTag(),
      h("button", { class: "tool small", "aria-label": "Close the block", onclick: fbClose }, icon("dismiss", 14))),
    h("div", { class: "fb-pane-body" },
      h("p", { class: "muted-text" }, b.description),
      h("div", { class: "fb-chips" }, fbPlaces(b.compatibility, fbs.engine)),
      h("div", { class: "fb-form" },
        h("label", { class: "field" }, "Engine", h("select", { onchange: (e) => { fbs.engine = e.target.value; renderNotebook(); document.querySelector(".fbpane select")?.focus(); fbRegenerate(); } },
          engines.map((e) => h("option", { value: e, selected: e === fbs.engine }, fbs.catalog?.engines?.[e] || e)))),
        ...main.map(field),
        names.length ? h("button", { class: "link-btn fb-more", "aria-expanded": String(fbs.more), onclick: () => { fbs.more = !fbs.more; renderNotebook(); document.querySelector(".fbpane .fb-more")?.focus(); } },
          fbs.more ? "Fewer settings" : "More settings (variable names)") : null,
        ...(fbs.more ? names.map(field) : [])),
      h("div", { class: "fb-errors", "aria-live": "polite" }),
      h("pre", { class: "fb-code", tabindex: "0", "aria-label": "The code Insert adds" }, "Writing the code…"),
      h("p", { class: "muted-text" }, "The code above is exactly what is inserted. Edit it after.")),
    h("div", { class: "fb-actions" },
      btn("Save to my library", "save", fbSaveDialog, "tool outline", { "data-fb-save": true, disabled: true }),
      btn("Insert cells", "add", fbInsert, "tool primary", { "data-fb-insert": true, disabled: true })));
}

function fbField(p) {
  const v = fbs.config[p.name];
  const set = (value) => { fbs.config[p.name] = value; fbRegenerate(); };
  const label = p.label || p.name;
  const help = p.help ? h("span", { class: "fb-help" }, p.help) : null;
  if (p.type === "bool") {
    return h("label", { class: "fb-check" }, h("input", { type: "checkbox", checked: !!v, onchange: (e) => set(e.target.checked) }), label, help);
  }
  if (p.type === "option") {
    return h("label", { class: "field" }, label, h("select", { onchange: (e) => set(e.target.value) },
      p.options.map((o) => h("option", { value: o, selected: o === v }, o))), help);
  }
  if (p.type === "columns" || p.type === "texts") {
    return h("label", { class: "field" }, label, h("input", { value: Array.isArray(v) ? v.join(", ") : "", placeholder: "Separate with commas",
      oninput: (e) => set(e.target.value.split(",").map((s) => s.trim()).filter(Boolean)) }), help);
  }
  if (p.type === "int" || p.type === "number") {
    return h("label", { class: "field" }, label, h("input", { type: "number", value: v ?? "", min: p.min ?? null, max: p.max ?? null,
      step: p.type === "int" ? "1" : "any", oninput: (e) => set(e.target.value === "" ? "" : Number(e.target.value)) }), help);
  }
  return h("label", { class: "field" }, label, h("input", { value: v ?? "", spellcheck: "false", oninput: (e) => set(e.target.value) }), help);
}

function fbDrawPreview() {
  const pane = document.querySelector(".fbpane");
  if (!pane) return;
  const r = fbs.result;
  const code = pane.querySelector(".fb-code");
  const errs = pane.querySelector(".fb-errors");
  const ok = !!r?.ok;
  pane.querySelector("[data-fb-insert]").disabled = !ok || !state.notebook;
  pane.querySelector("[data-fb-save]").disabled = !ok;
  if (ok) {
    code.textContent = r.code;
    errs.replaceChildren();
    return;
  }
  code.textContent = "Fix the settings above to see the code.";
  const labels = Object.fromEntries((fbs.block?.parameters || []).map((p) => [p.name, p.label || p.name]));
  errs.replaceChildren(...Object.entries(r?.errors || {}).map(([k, v]) =>
    h("p", { class: "error-text" }, k ? `${labels[k] || k}: ${v.join(" ")}` : v.join(" "))));
}

// Adds cells below the selected cell (or at the end), the Markdown first.
function fbAddCells(cells) {
  const nb = state.notebook;
  if (!nb) return false;
  const at = nb.cells.indexOf(selectedCell());
  const made = cells.map((c) => cellFrom({ type: c.type, source: c.source, meta: c.meta && Object.keys(c.meta).length ? { ...c.meta } : {} }));
  nb.cells.splice(at < 0 ? nb.cells.length : at + 1, 0, ...made);
  made.forEach((c) => { c.editing = false; });
  state.selected = made[made.length - 1].id;
  markDirty();
  renderNotebook();
  const el = document.querySelector(`[data-cell="${state.selected}"]`);
  el?.focus({ preventScroll: true });  // keyboard users land on the cell that was added
  el?.scrollIntoView({ block: "nearest" });
  return true;
}

function fbInsert() {
  const r = fbs.result;
  if (!r?.ok) return;
  if (fbAddCells(r.cells)) toast(`Added ${fbs.block.name}. Nothing runs until you run it.`);
}

function fbSaveDialog() {
  const r = fbs.result;
  if (!r?.ok) return;
  fbSaveBlock({ block: fbs.block.id, config: r.config, engine: fbs.engine, name: fbs.block.name });
}

// Saves a configured block to a library: the engine writes the code again from the same settings.
async function fbSaveBlock({ block, config, engine, name, lesson = "" }) {
  const places = (await attempt(() => rpc("forge_library_list", { place: "mine" }), "Couldn't read your library"))?.places;
  if (!places) return null;
  const nameIn = h("input", { value: name, maxlength: 100 });
  const placeIn = h("select", {}, places.map((p) => h("option", { value: p.id }, p.personal ? `${p.label} (this PC)` : `${p.label} (project library)`)));
  return new Promise((resolve) => {
    const cancel = btn("Cancel", null, () => { closeDialog(); resolve(null); }, "tool outline");
    const save = btn("Save", null, async () => {
      const saved = await attempt(() => rpc("forge_library_save_block", { place: placeIn.value, block, config, engine, name: nameIn.value, lesson }), "Couldn't save");
      if (!saved) return;
      resolve(saved);
      closeDialog();
      fbs.lib.data = null;
      toast(`Saved ${saved.name} to ${places.find((p) => p.id === placeIn.value)?.label}.`, false,
        { action: { label: "Open library", run: () => { fbs.lib.place = placeIn.value; go("forgeLibrary"); } } });
    }, "tool primary");
    showDialog("Save to a library", h("div", {},
      h("label", { class: "field" }, "Name", nameIn),
      h("label", { class: "field" }, "Save to", placeIn),
      h("p", { class: "muted-text" }, "Saving never replaces another asset. A project library is shared when you commit it in Source control.")),
    [cancel, save], () => resolve(null));
    nameIn.focus();
  });
}

// ---------- the Library page ----------

function fbStatusPills(a) {
  const out = [];
  if (a.damaged) return [h("span", { class: "pill-s fail" }, "Can't be read")];
  if (a.trusted === false) out.push(h("span", { class: "pill-s wrn", title: "From a file or a shared folder. Read the code before you run it." },
    a.origin === "imported" ? "Imported: read before running" : "Shared: read before running"));
  if (a.upgrade_available) out.push(h("span", { class: "pill-s info", title: "Your copy doesn't change. Open it to see what the new version writes." }, `Update available (${a.latest_version})`));
  if (a.customized) out.push(h("span", { class: "pill-s cus", title: "Your code differs from what the block writes for the same settings." }, "Customized"));
  if (a.block && !a.upgrade_available && !a.customized && a.customized !== null) out.push(h("span", { class: "pill-s pass" }, "Up to date"));
  return out;
}

async function renderForgeLibrary() {
  const lib = fbs.lib;
  const slot = h("div", {}, h("p", { class: "muted-text" }, "Reading the library…"));
  setView(h("div", { class: "page fb-library" },
    h("div", { class: "page-head" },
      h("div", {}, h("h1", {}, "Library ", previewTag()),
        h("p", { class: "sub" }, "Blocks and cells you saved. My library stays on this PC and works offline. A project library lives in its Git repository. ",
          learnMore("forge-blocks-and-the-library-preview"))),
      h("div", { class: "head-actions" }, lib.standard ? null : btn("Import file", "arrowUpload", fbImport, "tool outline"))),
    slot));
  if (lib.standard) return fbDrawStandard(slot);
  const data = await attempt(() => rpc("forge_library_list", { place: lib.place, query: lib.query, favorites: lib.favorites }), "Couldn't read the library");
  if (!data) {
    if (lib.place !== "mine") { lib.place = "mine"; return renderForgeLibrary(); }
    return;
  }
  lib.data = data;
  fbDrawLibrary(slot);
}

function fbLibTabs() {
  const lib = fbs.lib;
  const places = lib.data?.places || [{ id: "mine", label: "My library", personal: true }];
  const tab = (on, label, onclick) => h("button", { class: `tab${on ? " active" : ""}`, role: "tab", "aria-selected": String(on), onclick }, label);
  return h("div", { class: "tabs fb-tabs", role: "tablist", "aria-label": "Library" },
    ...places.map((p) => tab(!lib.standard && lib.place === p.id, p.personal ? p.label : `${p.label} repo`,
      () => { lib.standard = false; lib.place = p.id; renderForgeLibrary(); })),
    tab(lib.standard, "Standard blocks", () => { lib.standard = true; renderForgeLibrary(); }));
}

function fbDrawLibrary(slot) {
  const lib = fbs.lib;
  const data = lib.data;
  const otherPlaces = data.places.filter((p) => p.id !== data.place);
  const rows = data.assets.map((a) => h("tr", {},
    h("td", {}, h("button", { class: "fb-star", "data-fkey": `star:${a.id}`, "aria-pressed": String(!!a.favorite), "aria-label": a.favorite ? `Unfavorite ${a.name}` : `Favorite ${a.name}`,
      disabled: !!a.damaged, onclick: () => { lib.focus = `star:${a.id}`; fbFavorite(a); } }, a.favorite ? "★" : "☆")),
    h("td", {}, h("div", { class: "fb-name" }, a.name), a.description ? h("div", { class: "muted-text" }, a.description) : null),
    h("td", {}, a.block ? `${a.block}` : a.damaged ? "" : `${a.kind === "block" ? "Block" : "Cells"}`),
    h("td", {}, a.damaged ? "" : `v${a.version}`),
    h("td", {}, fbStatusPills(a)),
    h("td", { class: "fb-row-actions" }, a.damaged ? null : [
      btn("View code", null, () => fbView(a), "tool small outline"),
      otherPlaces.length ? btn("Copy to…", null, (e) => showMenu(e.currentTarget, otherPlaces.map((p) =>
        btn(p.label, null, () => fbCopy(a, p), "tool"))), "tool small outline") : null,
      btn("Insert", null, () => fbInsertAsset(a), "tool small primary", { disabled: !state.notebook, title: state.notebook ? null : "Open a notebook first" })])));
  slot.replaceChildren(fbLibTabs(),
    h("div", { class: "fb-filter" },
      h("input", { type: "search", placeholder: "Search", "aria-label": "Search the library", value: lib.query, "data-fkey": "search",
        onchange: (e) => { lib.query = e.target.value; lib.focus = "search"; renderForgeLibrary(); } }),
      h("label", { class: "fb-check" }, h("input", { type: "checkbox", checked: lib.favorites, "data-fkey": "favorites",
        onchange: (e) => { lib.favorites = e.target.checked; lib.focus = "favorites"; renderForgeLibrary(); } }), "Favorites only")),
    rows.length ? h("table", { class: "list" }, h("thead", {}, h("tr", {}, ["", "Name", "From", "Version", "Status", ""].map((t) => h("th", {}, t)))), h("tbody", {}, rows))
      : livingEmpty({ spot: "land", fallbackIcon: "boxToolbox", title: lib.query || lib.favorites ? "Nothing matches" : "Nothing saved yet",
        text: "Configure a block in a notebook's Blocks tab and choose Save to my library." }),
    h("div", { class: "fb-notes" },
      h("div", { class: "card pad" }, h("b", {}, "Update available never changes your copy"),
        h("p", { class: "muted-text" }, "When a standard block gets a new version, your saved copy stays as it is. Open it in a notebook to see what the new version writes.")),
      h("div", { class: "card pad" }, h("b", {}, "Saving is safe"),
        h("p", { class: "muted-text" }, "Saving never replaces another asset. If someone changed it since you opened it, you're asked to open it again. The last 20 versions are kept."))));
  // the page is rebuilt after a change, so put focus back on the control that made it
  const again = lib.focus && [...slot.querySelectorAll("[data-fkey]")].find((el) => el.dataset.fkey === lib.focus);
  lib.focus = null;
  again?.focus();
}

async function fbDrawStandard(slot) {
  const cat = await attempt(fbCatalog, "Couldn't read the blocks");
  if (!cat) return;
  slot.replaceChildren(fbLibTabs(),
    h("table", { class: "list" }, h("thead", {}, h("tr", {}, ["Name", "Category", "Version", "Where it has run", ""].map((t) => h("th", {}, t)))),
      h("tbody", {}, cat.blocks.map((b) => h("tr", {},
        h("td", {}, h("div", { class: "fb-name" }, b.name), h("div", { class: "muted-text" }, b.description)),
        h("td", {}, b.category_label), h("td", {}, `v${b.version}`),
        h("td", {}, fbPlaces(b.compatibility, b.engines[0])),
        h("td", {}, btn("Configure", null, () => fbConfigureFromLibrary(b.id), "tool small primary", { disabled: !state.notebook, title: state.notebook ? null : "Open a notebook first" })))))));
}

function fbConfigureFromLibrary(blockId, config = null, engine = null) {
  if (!state.notebook) return;
  go("notebook");
  state.showExplorer = true;
  state.explorerTab = "blocks";
  fbOpen(blockId, config, engine);
}

async function fbFavorite(a) {
  const done = await attempt(() => rpc("forge_library_favorite", { place: fbs.lib.place, asset_id: a.id, favorite: !a.favorite }), "Couldn't change the favorite");
  if (done) renderForgeLibrary();
}

async function fbCopy(a, to) {
  const copy = await attempt(() => rpc("forge_library_copy", { place: fbs.lib.place, asset_id: a.id, to_place: to.id }), "Couldn't copy");
  if (copy) toast(`Copied ${a.name} to ${to.label}.${to.personal ? "" : " Commit it in Source control to share it."}`);
}

async function fbGet(a) {
  return attempt(() => rpc("forge_library_get", { place: fbs.lib.place, asset_id: a.id }), "Couldn't open it");
}

function fbCodeBlock(asset) {
  return h("div", { class: "fb-view" }, asset.cells.map((c, i) => h("pre", { class: `fb-code${c.type === "markdown" ? " md" : ""}`, tabindex: "0",
    "aria-label": `Cell ${i + 1}, ${c.type === "markdown" ? "Markdown" : "code"}` }, c.source)));
}

async function fbView(a) {
  const asset = await fbGet(a);
  if (!asset) return;
  showDialog(asset.name, h("div", {}, asset.trusted ? null : h("p", { class: "warn-text" }, "Read this code before you run it. It came from a file or a shared folder."),
    fbCodeBlock(asset)), [btn("Close", null, closeDialog, "tool outline")]);
}

// Insert from the library. Anything not trusted (imported, or from a project library) shows its code
// first, and the cells go in only after Insert is chosen there; they still don't run on their own.
async function fbInsertAsset(a) {
  if (!state.notebook) return;
  const asset = await fbGet(a);
  if (!asset) return;
  if (!asset.trusted) {
    const ok = await new Promise((resolve) => {
      showDialog(`Read before inserting: ${asset.name}`, h("div", {},
        h("p", { class: "text" }, "This came from a file or a shared folder, so KratosForge can't vouch for it. Read the code. Inserting adds the cells, and nothing runs until you run it."),
        fbCodeBlock(asset)),
      [btn("Cancel", null, () => { resolve(false); closeDialog(); }, "tool outline"), btn("Insert", null, () => { resolve(true); closeDialog(); }, "tool primary")],
      () => resolve(false));
    });
    if (!ok) return;
  }
  go("notebook");
  if (fbAddCells(asset.cells)) toast(`Added ${asset.name}. Nothing runs until you run it.`);
}

function fbImport() {
  const input = h("input", { type: "file", accept: ".json,application/json", style: "display:none" });
  input.onchange = async () => {
    const file = input.files?.[0];
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) { toast("Pick a file of up to 2 MB.", true); return; }
    const saved = await attempt(async () => rpc("forge_library_import", { place: fbs.lib.place, text: await file.text() }), "Couldn't import");
    if (saved) { toast(`Imported ${saved.name}. Read its code before you run it.`); renderForgeLibrary(); }
  };
  document.body.append(input);
  input.click();
  input.remove();
}

registerFeature({ id: "forgeBlocks", preview: true, views: { forgeLibrary: renderForgeLibrary }, commands: [
  { label: "Forge Blocks library", icon: "boxToolbox", keywords: "forge blocks library saved assets reusable components", run: () => go("forgeLibrary") },
  { label: "Insert a Forge Block", icon: "add", keywords: "forge block insert component data quality dedupe hash watermark",
    run: () => { if (!state.notebook) { toast("Open a notebook first."); return; } go("notebook"); state.showExplorer = true; state.explorerTab = "blocks"; renderNotebook(); } },
] });
