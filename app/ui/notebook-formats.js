// Notebook export and import in the formats Fabric, Databricks and Jupyter use
// (notebook_formats.py). Export saves a new file in Downloads and never replaces one; the notebook
// isn't saved or changed. Import reads a file the person picks, shows what it would create, then
// writes each notebook in it as a new notebook under a free name: no notebook is replaced and the
// picked file is only read.

const NBF_EXPORTS = [
  { format: "ipynb", label: "Jupyter notebook (.ipynb)" },
  { format: "ipynb_outputs", label: "Jupyter notebook with outputs (.ipynb)" },
  { format: "fabric_ipynb", label: "Fabric notebook, Spark only (.ipynb)" },
  { format: "fabric_py", label: "Fabric source (.py)" },
  { format: "databricks_py", label: "Databricks source (.py)" },
  { format: "html", label: "Web page (.html)" },
  { format: "pdf", label: "PDF (print to PDF)" },
];

// A cell's language by the first line the engine reports (its Fabric cell magic, or python).
const NBF_LANGUAGES = { python: "Python", "%%sql": "SQL", "%%spark": "Scala", "%%sparkr": "R", "%%sh": "Shell", "%%html": "HTML" };

const NBF_ACCEPT = ".ipynb,.py,.sql,.scala,.dbc";
const NBF_MAX_BYTES = 64 * 1024 * 1024;

// What the export sends: the cells as on screen, with each code cell's outputs and run count.
function nbfExportPayload(nb, format) {
  return { name: nb.name, format, lakehouse_ref: nb.lakehouse || null,
    cells: nb.cells.map((c) => ({ type: c.type, source: c.source, meta: c.meta, cell_id: c.cell_id,
      outputs: c.type === "code" ? c.outputs || [] : [], count: typeof c.count === "number" ? c.count : null })) };
}

function nbfExportMenu() {
  return [{ info: "Saves a new file in your Downloads folder. A file already there is never replaced, and the notebook isn't saved or changed. PDF opens the print window, where you pick where it goes." },
    ...NBF_EXPORTS.map((x) => ({ label: x.label, icon: "arrowDownload", action: () => nbfExport(x.format) }))];
}

// anchor: where the formats menu opens when the button itself sits in a menu (the ribbon's Share).
function nbfExportButton(anchor = null) {
  return previewMarked("nbFormats", btn("Export", "arrowDownload", (e) => showMenu(anchor || e.currentTarget, nbfExportMenu()), "tool",
    { title: "Save this notebook as .ipynb, Fabric or Databricks source, a web page or a PDF" }));
}

async function nbfExport(format) {
  const nb = state.notebook;
  if (!nb) return;
  if (format === "pdf") return nbfPrintPdf(nb);
  const out = await attempt(() => rpc("notebook_export", nbfExportPayload(nb, format)), "Could not export the notebook");
  if (!out) return;
  toast(`Saved ${nb.name} to ${out.path}`);
  if ((out.notes || []).length) {
    showDialog("What Databricks source doesn't hold", h("div", { class: "scroll" },
      h("p", { class: "text" }, `The file is saved. ${nbfPlural(out.notes.length, "thing")} in this notebook didn't carry over as it is:`),
      nbfNotesTable(out.notes)), [btn("OK", null, closeDialog, "tool primary")]);
  }
}

// PDF: the web page export (the same page as Export > Web page), printed with the system's print
// dialog, where "Save as PDF" or "Microsoft Print to PDF" makes the file. The page's text is all
// escaped by the engine and it has no script; it is parsed inert (not run) and only its
// body's elements are kept, without anything that could load or run something, then shown alone
// for printing (styles.css, @media print) and removed after.
function nbfPrintNodes(html) {
  const doc = new DOMParser().parseFromString(String(html || ""), "text/html");
  doc.body.querySelectorAll("script, style, link, meta, iframe, frame, object, embed, base, form, svg, math, template").forEach((el) => el.remove());
  doc.body.querySelectorAll("*").forEach((el) => {
    for (const a of [...el.attributes]) {
      const keep = a.name === "class" || a.name === "alt" || (a.name === "src" && el.tagName === "IMG" && /^data:image\/(png|jpeg|gif|svg\+xml);base64,/.test(a.value));
      if (!keep) el.removeAttribute(a.name);
    }
    // The page's classes (cell, label, out...) get their own prefix, so the app's rules for its own
    // classes of the same names don't apply.
    if (el.className) el.className = el.className.split(/\s+/).filter(Boolean).map((c) => `nbfp-${c}`).join(" ");
  });
  return [...doc.body.childNodes];
}

function nbfPrintDone() {
  document.getElementById("nbf-print")?.remove();
  document.body.classList.remove("nbf-printing");
}

async function nbfPrintPdf(nb) {
  const out = await attempt(() => rpc("notebook_print_page", { name: nb.name, cells: nbfExportPayload(nb, "html").cells }),
    "Could not make the notebook's page to print");
  if (out) nbfPrintHtml(out.html);
}

// Prints one of the engine's notebook pages (the export, or the report) on its own.
function nbfPrintHtml(html) {
  nbfPrintDone();
  const root = h("div", { id: "nbf-print", class: "nbf-print", "aria-hidden": "true" });
  root.append(...nbfPrintNodes(html));
  document.body.append(root);
  document.body.classList.add("nbf-printing");
  window.addEventListener("afterprint", nbfPrintDone, { once: true });
  toast("In the print window, pick Save as PDF or Microsoft Print to PDF as the printer.");
  // After the toast has drawn: print() can hold the page until the dialog closes.
  // The page stays until the dialog closes (afterprint); it shows only when printing (styles.css).
  setTimeout(() => window.print(), 50);
}

// An ArrayBuffer as base64, a chunk at a time so a large archive doesn't overflow the call stack.
function nbfBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(text);
}

function nbfPlural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

// What a Databricks conversion dropped, changed, or carried over as written but won't run the same
// (notebook_formats.py): one row per note, with its cell number ("Whole notebook" when it has none).
const NBF_NOTE_KINDS = { dropped: "Not carried over", changed: "Changed", check: "Check before running", fabric: "Before running in Fabric" };

function nbfNotesTable(notes) {
  return h("table", { class: "list nbf-notes" }, h("thead", {}, h("tr", {}, h("th", {}, "Cell"), h("th", {}, ""), h("th", {}, "What"))),
    h("tbody", {}, notes.map((n) => h("tr", {},
      h("td", {}, n.cell == null ? "Whole notebook" : String(n.cell)),
      h("td", { class: "muted-text" }, NBF_NOTE_KINDS[n.kind] || n.kind),
      h("td", {}, n.what)))));
}

// The import preview's notes, one section per new notebook that has any.
function nbfCheckNotes(check) {
  return check.notebooks.filter((n) => (n.notes || []).length).map((n) => h("div", { class: "nbf-notes-block" },
    h("p", { class: "text" }, `${n.name}: ${nbfPlural(n.notes.length, "thing")} to know about the conversion`),
    nbfNotesTable(n.notes)));
}

// One line per notebook the import would create.
function nbfCheckRows(check) {
  return check.notebooks.map((n) => h("tr", {},
    h("td", {}, n.name, n.name !== n.source_name ? h("div", { class: "muted-text" }, `${n.source_name} is taken, so it gets the next free name.`) : null),
    h("td", { class: "muted-text" }, n.folder || ""),
    h("td", {}, `${nbfPlural(n.cells, "cell")}${n.markdown ? `, ${n.markdown} markdown` : ""}`),
    h("td", { class: "muted-text" }, (n.languages || []).map((l) => NBF_LANGUAGES[l] || l).join(", "))));
}

function nbfImportDialog() {
  const picked = { name: "", content: "", encoding: "text" };
  const out = h("div", { class: "nbf-preview" });
  const input = h("input", { type: "file", accept: NBF_ACCEPT, "aria-label": "Notebook file" });
  const go = btn("Import", "arrowUpload", async () => {
    go.disabled = true;
    const res = await attempt(() => rpc("notebook_formats_import", { file_name: picked.name, content: picked.content, encoding: picked.encoding }), "Not imported");
    if (!res) { go.disabled = false; return; }
    closeDialog();
    toast(res.created.length === 1 ? `Imported ${res.created[0]}` : `Imported ${res.created.length} notebooks: ${res.created.join(", ")}`);
    if (res.created.length) openNotebook(res.created[0]);
  }, "tool primary");
  go.disabled = true;
  input.onchange = async () => {
    go.disabled = true;
    const f = input.files[0];
    if (!f) return;
    if (f.size > NBF_MAX_BYTES) { fill(out, h("p", { class: "error-text" }, "The file is larger than 64 MB, so it can't be imported.")); return; }
    const dbc = /\.dbc$/i.test(f.name);
    Object.assign(picked, { name: f.name, encoding: dbc ? "base64" : "text", content: dbc ? nbfBase64(await f.arrayBuffer()) : await f.text() });
    fill(out, h("p", { class: "muted-text" }, "Reading the file..."));
    const check = await attempt(() => rpc("notebook_formats_import_check", { file_name: picked.name, content: picked.content, encoding: picked.encoding }), "Not read");
    if (!check) { fill(out); return; }
    fill(out, h("p", { class: "text" }, `${check.format}: ${nbfPlural(check.notebooks.length, "new notebook")} will be created.`),
      h("table", { class: "list" }, h("thead", {}, h("tr", {}, h("th", {}, "New notebook"), h("th", {}, "Folder in the file"),
        h("th", {}, "Cells"), h("th", {}, "Languages"))), h("tbody", {}, nbfCheckRows(check))), ...nbfCheckNotes(check));
    go.disabled = !check.notebooks.length;
  };
  const overlay = showDialog("Import Fabric or Databricks notebooks", h("div", { class: "scroll" },
    h("p", { class: "text" }, "Fabric or Databricks notebook source (.py, .sql, .scala), a Databricks archive (.dbc) with any number of notebooks, a percent-format script (# %%), or a Jupyter notebook (.ipynb)."),
    h("label", { class: "field" }, "File", input),
    out,
    howItWorks("nbFormatsImport", {
      reads: "The file you pick, on this PC. It is only read, never changed.",
      changes: "Writes one new notebook file (.ipynb) for each notebook in the file, in the app's notebooks folder. A notebook that already has the name keeps it; the new one gets the next free name, such as Sales (2). Nothing is sent to Fabric.",
      results: "The first new notebook opens. All of them are listed under Recent notebooks.",
      anchor: "fabric-and-databricks-notebook-formats-preview" })),
  [btn("Cancel", null, closeDialog, "tool outline"), go]);
  const head = overlay.querySelector(".dialog-head");
  head.insertBefore(previewTag(), head.lastChild);
  return overlay;
}

registerFeature({
  id: "nbFormats",
  commands: [
    { label: "Import Fabric or Databricks source, or a .dbc archive", icon: "arrowUpload", keywords: "import ipynb jupyter fabric databricks dbc py source percent open file", run: nbfImportDialog },
    ...NBF_EXPORTS.map((x) => ({ label: `Export notebook as ${x.label}`, icon: "arrowDownload", keywords: "export save download ipynb fabric databricks html pdf print",
      when: () => !!state.notebook && state.view === "notebook", run: () => nbfExport(x.format) })),
  ],
});
