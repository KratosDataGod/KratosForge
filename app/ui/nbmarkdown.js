// Markdown toolbar and preview (Preview: mdToolbar). While a Markdown cell is being edited
// (cell.editing), a formatting toolbar sits above its editor and a View switch shows the editor, the
// rendered cell, or both side by side. Every button edits the Markdown source through the cell's
// CodeMirror editor, so Ctrl+Z undoes it, and the cell is saved as Markdown, as it is today. The View
// choice is remembered per notebook on this PC, beside side by side's toggle (sidebyside.js), never in
// the .ipynb. With Preview features hidden, Markdown cells edit exactly as before.

const MD_VIEWS = [["edit", "Edit"], ["split", "Split"], ["preview", "Preview"]];
const MD_HINT = "Saved as Markdown. Press Esc or click outside the cell to finish editing.";

function mdRichOn() {
  return previewShown();
}

// The View choice's key: the notebook's name in the app's own folder, as before; the repository's folder
// and the name for a notebook in a notebooks repository, so two notebooks of one name don't share it.
function mdViewKey(nb) {
  return nb.place?.root ? `fd.mdview.${JSON.stringify([nb.place.root, nb.name])}` : `fd.mdview.${nb.name}`;
}

function mdViewOf(nb) {
  let v = null;
  try {
    v = localStorage.getItem(mdViewKey(nb));
    // A repository's notebook saved before its key held the root: read the name-only key it had.
    if (v == null && nb.place?.root) v = localStorage.getItem(`fd.mdview.${nb.name}`);
  } catch { /* storage off: this session's choice */ }
  return MD_VIEWS.some(([id]) => id === v) ? v : nb.mdView || "split";
}

function setMdView(nb, v) {
  nb.mdView = v;
  try { localStorage.setItem(mdViewKey(nb), v); } catch { /* this session only */ }
  document.querySelectorAll(".md-rich").forEach((el) => mdShowView(el, v));
}

function mdShowView(el, v) {
  const had = el.contains(document.activeElement) ? document.activeElement : null;  // before a narrow cell hides it
  el.dataset.view = v;
  el.querySelectorAll("[data-md-view]").forEach((b) => {
    const on = b.dataset.mdView === v;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", String(on));
  });
  el.querySelectorAll(".md-fmt").forEach((b) => { b.disabled = v === "preview"; });
  const bar = el.querySelector(".md-toolbar");
  if (bar) mdStop(bar, "button", [...bar.querySelectorAll("button")].find((b) => b.tabIndex === 0 && !b.disabled));
  // Split picked on a narrow cell hides the switch it was picked from: focus goes to the tab showing.
  if (had && !had.getClientRects().length) el.querySelector(".md-tabs [aria-selected='true']")?.focus();
}

// ---------- edits, all through the editor ----------

function mdEdit(view, from, to, insert, selFrom, selTo) {
  view.dispatch({ changes: { from, to, insert }, selection: { anchor: selFrom, head: selTo }, userEvent: "input.format", scrollIntoView: true });
  view.focus();
}

// **text**, *text* or `text` around the selection, or around a placeholder that is left selected.
// Spaces at either end of the selection stay outside the marks, since "** text **" isn't bold.
function mdWrap(view, mark, placeholder) {
  const { from, to } = view.state.selection.main;
  const picked = view.state.sliceDoc(from, to);
  const lead = picked.length - picked.trimStart().length;
  const text = picked.trim() || placeholder;
  const start = picked.trim() ? from + lead : from;
  const end = picked.trim() ? to - (picked.length - picked.trimEnd().length) : to;
  mdEdit(view, start, end, mark + text + mark, start + mark.length, start + mark.length + text.length);
}

// The longest run of backticks in text (0 when there are none).
function mdTicks(text, atLineStart = false) {
  const runs = text.match(atLineStart ? /^ {0,3}`+/gm : /`+/g) || [];
  return Math.max(0, ...runs.map((r) => r.trim().length));
}

// A prefix on each selected line ("## ", "- ", or "1. ", "2. " ...), or a new line with a placeholder.
function mdPrefix(view, prefix, placeholder) {
  const st = view.state;
  const { from, to, empty } = st.selection.main;
  const pre = (i) => (typeof prefix === "function" ? prefix(i) : prefix);
  if (empty) {
    const line = st.doc.lineAt(from);
    const lead = from === line.from ? "" : "\n";
    const start = from + lead.length + pre(0).length;
    return mdEdit(view, from, from, lead + pre(0) + placeholder, start, start + placeholder.length);
  }
  const first = st.doc.lineAt(from);
  const last = st.doc.lineAt(to > from && to === st.doc.lineAt(to).from ? to - 1 : to);
  const lines = [];
  for (let n = first.number; n <= last.number; n++) lines.push(st.doc.line(n).text);
  const insert = lines.map((l, i) => pre(i) + l).join("\n");
  mdEdit(view, first.from, last.to, insert, first.from, first.from + insert.length);
}

function mdInsertLink(view) {
  const { from, to } = view.state.selection.main;
  const text = view.state.sliceDoc(from, to);
  if (text) {
    const at = from + text.length + 3;
    return mdEdit(view, from, to, `[${text}](url)`, at, at + 3);
  }
  mdEdit(view, from, to, "[link text](url)", from + 1, from + 10);
}

// `code` on one line; a fenced block when the selection spans lines. Text that holds backticks gets a
// longer run around it (and a space inside when it starts or ends with one), and a fence longer than
// any fence inside it, so the code stays one piece of code.
function mdCode(view) {
  const st = view.state;
  const { from, to } = st.selection.main;
  const text = st.sliceDoc(from, to);
  if (!text.includes("\n")) {
    if (!text.includes("`")) return mdWrap(view, "`", "code");
    const ticks = "`".repeat(mdTicks(text) + 1);
    const pad = text.startsWith("`") || text.endsWith("`") ? " " : "";
    const insert = ticks + pad + text + pad + ticks;
    const at = from + ticks.length + pad.length;
    return mdEdit(view, from, to, insert, at, at + text.length);
  }
  const fence = "`".repeat(Math.max(3, mdTicks(text, true) + 1));
  const lead = from === st.doc.lineAt(from).from ? "" : "\n";
  const tail = to === st.doc.lineAt(to).to ? "" : "\n";
  const body = text.replace(/\n$/, "");
  const start = from + lead.length + fence.length + 1;
  mdEdit(view, from, to, `${lead}${fence}\n${body}\n${fence}${tail}`, start, start + body.length);
}

// A table of two columns and two rows, on lines of its own after a blank line.
function mdTable(view) {
  const st = view.state;
  const { from, to } = st.selection.main;
  const line = st.doc.lineAt(from);
  const before = st.sliceDoc(line.from, from);
  const lead = !before.trim() ? (line.number > 1 && st.doc.line(line.number - 1).text.trim() ? "\n" : "") : "\n\n";
  const table = "| Column 1 | Column 2 |\n| --- | --- |\n| Cell | Cell |\n| Cell | Cell |\n";
  const start = from + lead.length + 2;
  mdEdit(view, from, to, lead + table, start, start + 8);
}

const MD_ACTIONS = {
  bold: { label: "Bold", title: "Bold (Ctrl+B)", keys: "Control+B", text: "B", run: (v) => mdWrap(v, "**", "bold text") },
  italic: { label: "Italic", title: "Italic (Ctrl+I)", keys: "Control+I", text: "I", run: (v) => mdWrap(v, "*", "italic text") },
  heading: { label: "Heading", title: "Heading", text: "H", run: (v) => mdPrefix(v, "## ", "Heading") },
  bullets: { label: "Bulleted list", title: "Bulleted list", text: "•", run: (v) => mdPrefix(v, "- ", "List item") },
  numbers: { label: "Numbered list", title: "Numbered list", text: "1.", run: (v) => mdPrefix(v, (i) => `${i + 1}. `, "List item") },
  link: { label: "Link", title: "Link (Ctrl+K)", keys: "Control+K", text: "Link", run: mdInsertLink },
  code: { label: "Code", title: "Code", text: "Code", run: mdCode },
  table: { label: "Table", title: "Table", text: "Table", run: mdTable },
};

// Ctrl+B, Ctrl+I and Ctrl+K in a Markdown cell's editor, ahead of CodeMirror's own Ctrl+I and the
// command bar's Ctrl+K. With Preview features hidden they do what they did before.
function mdKeys(cell) {
  const keys = { b: "bold", i: "italic", k: "link" };
  return CM.Prec.highest(CM.EditorView.domEventHandlers({
    keydown(e, view) {
      const id = keys[String(e.key).toLowerCase()];
      if (!id || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || cell.type !== "markdown" || !mdRichOn() || view.state.readOnly) return false;
      e.preventDefault();
      e.stopPropagation();
      MD_ACTIONS[id].run(view);
      return true;
    },
  }));
}

// ---------- images pasted or dropped into the cell (N22) ----------

// A picture pasted or dropped into a Markdown cell's editor is kept in the notebook as a Jupyter
// attachment (cell.attachments, {name: {mime: base64}}) and the cell gets ![name](attachment:name),
// as JupyterLab and VS Code do. Only these raster types, never SVG; the engine checks them again on
// save and drops any the source no longer shows (so Ctrl+Z, then save, leaves nothing behind).
// It is drawn only through mdImageData()'s data: URL; nothing is fetched.
const MD_PASTE_TYPES = { "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp" };
const MD_PASTE_TOO_BIG = `This image is too big to add to the notebook. Images can be up to ${Math.floor(MD_IMAGE_MAX * 3 / 4 / 1024 / 1024 * 10) / 10} MB.`;
const MD_PASTE_TYPE_OFF = "Only PNG, JPEG, GIF and WebP images can be added to a Markdown cell.";

function mdPasteFiles(data) {
  const files = [...(data?.files || [])];
  if (!files.length) {
    for (const it of data?.items || []) if (it.kind === "file") { const f = it.getAsFile(); if (f) files.push(f); }
  }
  return files.filter((f) => String(f.type).startsWith("image/"));
}

// A name the cell doesn't use yet: image.png, image-2.png, ...
function mdPasteName(cell, ext, taken) {
  for (let n = 1; ; n++) {
    const name = n === 1 ? `image.${ext}` : `image-${n}.${ext}`;
    const used = (cell.attachments && Object.prototype.hasOwnProperty.call(cell.attachments, name))
      || taken.has(name) || cell.source.includes(`attachment:${name}`);
    if (!used) return name;
  }
}

function mdBase64(buf) {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

async function mdAddImages(cell, view, files, at) {
  const ok = files.filter((f) => MD_PASTE_TYPES[f.type]);
  if (!ok.length) { toast(MD_PASTE_TYPE_OFF); return; }
  if (ok.some((f) => Math.ceil(f.size / 3) * 4 > MD_IMAGE_MAX)) { toast(MD_PASTE_TOO_BIG); return; }
  const added = {};
  const taken = new Set();
  const refs = [];
  for (const f of ok) {
    let b64;
    try { b64 = mdBase64(await f.arrayBuffer()); } catch { toast("The image couldn't be read. Copy it again, then paste."); return; }
    if (!b64 || b64.length > MD_IMAGE_MAX) { toast(MD_PASTE_TOO_BIG); return; }
    const name = mdPasteName(cell, MD_PASTE_TYPES[f.type], taken);
    taken.add(name);
    added[name] = { [f.type]: b64 };
    refs.push(`![${name}](attachment:${name})`);
  }
  if (!state.notebook?.cells.includes(cell) || editors.peek(cell.id) !== view) return;  // the cell went away while reading
  cell.attachments = { ...(cell.attachments || {}), ...added };
  const pos = at ?? view.state.selection.main;
  const from = typeof pos === "number" ? pos : pos.from;
  const to = typeof pos === "number" ? pos : pos.to;
  const text = refs.join("\n");
  view.dispatch({ changes: { from, to, insert: text }, selection: { anchor: from + text.length }, userEvent: "input.paste" });
  view.focus();
}

function mdPasteImages(cell) {
  const take = (e, view, files, at) => {
    if (cell.type !== "markdown" || view.state.readOnly || !files.length) return false;
    e.preventDefault();
    e.stopPropagation();
    mdAddImages(cell, view, files, at);
    return true;
  };
  return CM.Prec.highest(CM.EditorView.domEventHandlers({
    paste(e, view) { return take(e, view, mdPasteFiles(e.clipboardData), null); },
    drop(e, view) {
      const files = mdPasteFiles(e.dataTransfer);
      if (!files.length) return false;
      const at = view.posAtCoords({ x: e.clientX, y: e.clientY }) ?? view.state.selection.main.head;
      return take(e, view, files, at);
    },
  }));
}

// ---------- the cell while it is edited ----------

function mdFinish(cell) {
  if (!cell.editing) return;
  cell.editing = false;
  updateCell(cell);
  refreshOutline();
  enterCommandMode(cell);
}

// Arrow keys move along a toolbar or a tab row, and Tab leaves it: one Tab stop each. Buttons a narrow
// cell hides (the View switch while Split shows tabs) are skipped once the row is on screen.
function mdLive(row, selector) {
  const items = [...row.querySelectorAll(selector)].filter((x) => !x.disabled);
  const shown = items.filter((x) => x.getClientRects().length);
  return shown.length ? shown : items;
}

function mdStop(row, selector, b = null) {
  const items = mdLive(row, selector);
  const on = (items.includes(b) && b) || items.find((x) => x.getAttribute("aria-selected") === "true") || items[0];
  row.querySelectorAll(selector).forEach((x) => { x.tabIndex = x === on ? 0 : -1; });
}

function mdRoving(row, selector) {
  row.addEventListener("focusin", (e) => { if (e.target.matches(selector)) mdStop(row, selector, e.target); });
  row.addEventListener("keydown", (e) => {
    const list = mdLive(row, selector);
    const i = list.indexOf(e.target);
    if (i < 0) return;
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: list.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    list[(to + list.length) % list.length].focus();
  });
}

function mdRichBody(cell) {
  const nb = state.notebook;
  const view = editorFor(cell);
  const v = mdViewOf(nb);
  const tool = (id) => {
    const a = MD_ACTIONS[id];
    return h("button", { class: `tool small md-fmt md-fmt-${id}`, type: "button", title: a.title, "aria-label": a.label,
      "aria-keyshortcuts": a.keys || null, onmousedown: (e) => e.preventDefault(), onclick: () => a.run(view) }, a.text);
  };
  const sep = () => h("span", { class: "sep", role: "separator", "aria-orientation": "vertical" });
  const labelId = `md-view-label-${cell.id}`;
  const toolbar = h("div", { class: "md-toolbar", role: "toolbar", "aria-label": "Markdown formatting" },
    tool("bold"), tool("italic"), tool("heading"), sep(), tool("bullets"), tool("numbers"), sep(),
    tool("link"), tool("code"), tool("table"), h("span", { class: "spacer" }));
  preview("mdToolbar", toolbar);
  toolbar.append(h("span", { class: "md-view-pick" }, h("span", { class: "md-view-label", id: labelId }, "View"),
    h("div", { class: "md-switch", role: "group", "aria-labelledby": labelId }, MD_VIEWS.map(([id, label]) =>
      h("button", { type: "button", "data-md-view": id, onclick: () => setMdView(nb, id) }, label)))));
  mdRoving(toolbar, "button");

  const editId = `md-edit-${cell.id}`;
  const prevId = `md-prev-${cell.id}`;
  const tab = (id, label, controls) => h("button", { class: "tab", role: "tab", type: "button", "data-md-tab": id, "aria-controls": controls,
    "aria-selected": String((cell.mdTab || "edit") === id),
    onclick: () => mdShowTab(rich, id, cell) }, label);
  const tabs = h("div", { class: "md-tabs", role: "tablist", "aria-label": "Markdown cell" },
    tab("edit", "Edit", editId), tab("preview", "Preview", prevId));
  mdRoving(tabs, "[role=tab]");
  const rich = h("div", { class: "md-rich", onkeydown: (e) => {
    // Esc from the toolbar or the preview; in the editor, the cell's keymap has it (cellKeymap).
    if (e.key === "Escape" && !e.target.closest(".cm-editor")) { e.preventDefault(); e.stopPropagation(); mdFinish(cell); }
  } },
  toolbar, tabs,
  h("div", { class: "md-panes" },
    h("div", { class: "md-edit", id: editId }, view.dom),
    h("div", { class: "md-view md-preview", id: prevId }, markdown(cell.source, { attachments: cell.attachments }))),
  h("p", { class: "md-hint" }, MD_HINT));
  mdShowView(rich, v);
  mdShowTab(rich, cell.mdTab || "edit", cell);
  return rich;
}

// On a narrow cell, Split shows the editor or the preview, picked with these tabs. The pick lasts while
// the cell is open (cell.mdTab) and isn't saved.
function mdShowTab(rich, id, cell) {
  rich.dataset.tab = id;
  rich.querySelectorAll("[data-md-tab]").forEach((t) => t.setAttribute("aria-selected", String(t.dataset.mdTab === id)));
  mdStop(rich.querySelector(".md-tabs"), "[role=tab]");
  cell.mdTab = id;
}

// The preview follows the source as you type, a moment after you stop.
const mdTimers = new Map();
function mdSourceChanged(cell) {
  clearTimeout(mdTimers.get(cell.id));
  mdTimers.set(cell.id, setTimeout(() => {
    mdTimers.delete(cell.id);
    document.querySelector(`[data-cell="${cell.id}"] .md-preview`)?.replaceChildren(markdown(cell.source, { attachments: cell.attachments }));
  }, 150));
}

// A click elsewhere among the cells finishes editing a Markdown cell, as the hint says. On click rather
// than mousedown, so the cell drawn smaller doesn't move what is under the pointer before the click lands.
document.addEventListener("click", (e) => {
  if (state.view !== "notebook" || !state.notebook || !mdRichOn() || !e.target.closest?.(".cells")) return;
  const at = e.target.closest(".cell")?.dataset.cell;
  for (const cell of state.notebook.cells) {
    if (cell.type === "markdown" && cell.editing && String(cell.id) !== at && document.querySelector(`[data-cell="${cell.id}"] .md-rich`)) {
      cell.editing = false;
      updateCell(cell);
      refreshOutline();
    }
  }
}, true);
