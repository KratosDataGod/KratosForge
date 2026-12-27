// Notebook find and replace: one bar over the cells that searches every cell, as Fabric's and
// Databricks' notebook find does. Match case, whole word and regular expressions; the matches are
// marked in every cell's editor; Replace and Replace all change cells the way typing would (each
// editor keeps its own undo), skip frozen cells, and Replace all can be undone from the bar.
// The one-cell search (CodeMirror's own panel) stays on the cell's "..." menu.
// With Outputs ticked it also searches the text of cell outputs (printed text, errors and tracebacks,
// Markdown output, table rows), as JupyterLab and VS Code do. Output matches are marked with the
// CSS Custom Highlight API, so the rendered output is never changed, and Replace leaves them alone.

const nbFind = { open: false, replace: false, q: "", with: "", matchCase: false, word: false, regex: false,
  markdown: true, outputs: false, current: -1, matches: [], error: "", undo: null, bar: null };

const findRefresh = CM.StateEffect.define();

// Every match in the cells, in notebook order: [{ cell, from, to }]. The query's flags are the bar's.
// Returns { matches, error } and never throws on a bad regular expression.
// As in the cell's own search (CodeMirror): ^ and $ match at each line, and a whole word ends where a
// letter, digit or _ of any script meets something else (\b only knows A-Z, so it missed "café").
const FIND_EDGE = "(?:(?<![\\p{Alphabetic}\\p{Number}_])|(?![\\p{Alphabetic}\\p{Number}_]))";
function findRegex(q, opts = {}, flags = "g") {
  const body = opts.regex ? q : q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(opts.word ? `${FIND_EDGE}(?:${body})${FIND_EDGE}` : body, `${flags}mu${opts.matchCase ? "" : "i"}`);
}

// The searchable text of one output, or "" for outputs that aren't text (images, charts, HTML, widgets).
function findOutputText(o) {
  if (!o) return "";
  if (o.type === "stream" || o.type === "text" || o.type === "markdown" || o.type === "translation") return String(o.text ?? "");
  if (o.type === "error") return `${o.ename}: ${o.evalue}` + (o.traceback ? `\n${o.traceback}` : "");
  if (o.type === "table" && Array.isArray(o.columns) && Array.isArray(o.rows)) {
    return [o.columns.join("\t"), ...o.rows.map((r) => (Array.isArray(r) ? r : []).map((v) => (v === null ? "" : String(v))).join("\t"))].join("\n");
  }
  return "";
}

function findMatches(cells, q, opts = {}) {
  if (!q) return { matches: [], error: "" };
  const cap = opts.limit ?? 5000;  // the bar counts up to 5,000; Replace all asks for every match
  let re;
  try {
    re = findRegex(q, opts);
  } catch (err) {
    return { matches: [], error: "That isn't a valid regular expression." };
  }
  const matches = [];
  for (const cell of cells) {
    if (cell.type === "markdown" && opts.markdown === false) continue;
    re.lastIndex = 0;
    for (const m of cell.source.matchAll(re)) {
      if (!m[0].length) continue;  // an empty match (a^, x*) would loop on every position
      matches.push({ cell, from: m.index, to: m.index + m[0].length, text: m[0] });
      if (matches.length >= cap) return { matches, error: "", capped: true };
    }
    if (!opts.outputs || cell.type !== "code" || !Array.isArray(cell.outputs)) continue;
    cell.outputs.forEach((o, oi) => {
      const text = findOutputText(o);
      if (!text || matches.length >= cap) return;
      re.lastIndex = 0;
      for (const m of text.matchAll(re)) {
        if (!m[0].length) continue;
        matches.push({ cell, output: oi, from: m.index, to: m.index + m[0].length, text: m[0] });
        if (matches.length >= cap) break;
      }
    });
    if (matches.length >= cap) return { matches, error: "", capped: true };
  }
  return { matches, error: "" };
}

// The replacement for one match: with a regular expression, $1 and $<name> refer to its groups.
// The pattern runs again at the match's place in the whole cell text (a sticky regex), so
// lookarounds and anchors see the same context they matched in.
function findReplacement(match, q, withText, opts = {}) {
  if (!opts.regex) return withText;
  const source = match.cell.source;
  const re = findRegex(q, opts, "y");
  re.lastIndex = match.from;
  const out = source.replace(re, withText);
  return out.slice(match.from, out.length - (source.length - match.to));
}

// Applies replacements to a cell's text from the end, so earlier positions stay right.
function findApply(source, edits) {
  let out = source;
  for (const e of [...edits].sort((a, b) => b.from - a.from)) out = out.slice(0, e.from) + e.insert + out.slice(e.to);
  return out;
}

function findOpts() {
  return { matchCase: nbFind.matchCase, word: nbFind.word, regex: nbFind.regex, markdown: nbFind.markdown, outputs: nbFind.outputs };
}

// keepCell: the current match stays the one at or after where it was (``at``, or the current match)
// in notebook order, so it moves on to the next cell when its own has no more.
function findRecompute(keepCell = true, at = null) {
  const before = at || nbFind.matches[nbFind.current];
  const cells = state.notebook?.cells || [];
  const out = findMatches(cells, nbFind.q, findOpts());
  nbFind.matches = out.matches;
  nbFind.capped = !!out.capped;
  nbFind.error = out.error;
  if (!nbFind.matches.length) nbFind.current = -1;
  else if (keepCell && before) {
    const ci = cells.indexOf(before.cell);
    const order = new Map(cells.map((c, i) => [c, i]));
    const i = ci < 0 ? -1 : nbFind.matches.findIndex((m) =>
      (order.get(m.cell) - ci || (m.output ?? -1) - (before.output ?? -1) || m.from - before.from) >= 0);
    // Its cell was deleted: the match after it took its place in the list.
    nbFind.current = i >= 0 ? i : ci < 0 ? Math.min(Math.max(nbFind.current, 0), nbFind.matches.length - 1) : 0;
  } else if (nbFind.current < 0 || nbFind.current >= nbFind.matches.length) nbFind.current = 0;
  editors.forEach((v) => v.dispatch({ effects: findRefresh.of(null) }));
  findCount();
  findOutputMarks();
}

// Marks the output matches in the rendered outputs (CSS Custom Highlight API: no change to the
// page's elements). Each text piece of a cell's outputs is searched with the bar's query; the
// cell's n-th output match is its n-th marked range. Text split across elements isn't marked,
// but it is still counted and stepped to.
function findOutputMarks() {
  if (typeof CSS === "undefined" || !CSS.highlights || typeof Highlight !== "function") return null;
  const all = new Highlight();
  const current = new Highlight();
  let currentRange = null;
  CSS.highlights.set("nb-find-out", all);
  CSS.highlights.set("nb-find-out-current", current);
  if (!nbFind.open || !nbFind.q || !nbFind.outputs || nbFind.error) return null;
  const cur = nbFind.matches[nbFind.current];
  const cells = new Map();
  nbFind.matches.forEach((m) => {
    if (m.output == null) return;
    if (!cells.has(m.cell)) cells.set(m.cell, []);
    cells.get(m.cell).push(m);
  });
  let re;
  try { re = findRegex(nbFind.q, findOpts()); } catch { return null; }
  cells.forEach((list, cell) => {
    const el = document.querySelector(`[data-cell="${cell.id}"] .cell-results`);
    if (!el) return;
    const ranges = [];
    el.querySelectorAll(".output").forEach((out) => {
      const walk = document.createTreeWalker(out, NodeFilter.SHOW_TEXT);
      for (let node = walk.nextNode(); node; node = walk.nextNode()) {
        re.lastIndex = 0;
        for (const m of node.data.matchAll(re)) {
          if (!m[0].length) continue;
          const r = document.createRange();
          r.setStart(node, m.index);
          r.setEnd(node, m.index + m[0].length);
          ranges.push(r);
        }
      }
    });
    const at = cur && cur.cell === cell ? list.indexOf(cur) : -1;
    ranges.forEach((r, i) => {
      if (i === at) { current.add(r); currentRange = r; } else all.add(r);
    });
  });
  return currentRange;
}

// Called when a cell's outputs were redrawn (a run, Clear output): the output matches follow.
function findOutputsChanged() {
  if (!nbFind.open || !nbFind.q || !nbFind.outputs) return;
  clearTimeout(findOutputsChanged.t);
  findOutputsChanged.t = setTimeout(() => findRecompute(), 150);
}

// Marks the bar's matches in one cell's editor; the current match gets its own color.
function findHighlighter(cell) {
  const mark = CM.Decoration.mark({ class: "nb-find-match" });
  const current = CM.Decoration.mark({ class: "nb-find-match current" });
  const build = () => {
    const b = new CM.RangeSetBuilder();
    if (nbFind.open && nbFind.q) {
      const cur = nbFind.matches[nbFind.current];
      for (const m of nbFind.matches) {
        if (m.cell === cell && m.output == null && m.to <= cell.source.length) b.add(m.from, m.to, m === cur ? current : mark);
      }
    }
    return b.finish();
  };
  return CM.ViewPlugin.fromClass(class {
    constructor() { this.decorations = build(); }
    update(u) {
      if (u.docChanged || u.transactions.some((t) => t.effects.some((e) => e.is(findRefresh)))) this.decorations = build();
    }
  }, { decorations: (v) => v.decorations });
}

// Called when a cell's text changes by typing: the matches move with it, and Undo replace all goes
// away once a cell it would put back has been edited since.
function findCellChanged() {
  if (!nbFind.open) return;
  clearTimeout(findCellChanged.t);
  findCellChanged.t = setTimeout(() => {
    if (nbFind.undo?.some((u) => u.cell.source !== u.after)) nbFind.undo = null;
    if (nbFind.q) findRecompute();
    else findCount();
  }, 120);
}

function findCount() {
  const el = nbFind.bar?.querySelector(".nb-find-count");
  if (!el) return;
  el.classList.toggle("bad", !!nbFind.error || (!!nbFind.q && !nbFind.matches.length));
  el.textContent = nbFind.error || (!nbFind.q ? "" : !nbFind.matches.length ? "No results"
    : `${nbFind.current + 1} of ${nbFind.matches.length}${nbFind.capped ? "+" : ""}`);
  nbFind.bar.querySelectorAll("[data-needs-match]").forEach((b) => { b.disabled = !nbFind.matches.length; });
  const undo = nbFind.bar.querySelector(".nb-find-undo");
  if (undo) undo.hidden = !nbFind.undo;
}

function openFind(replace = false) {
  if (!state.notebook) return;
  nbFind.open = true;
  nbFind.nb = state.notebook;
  if (replace) nbFind.replace = true;
  // The selected text in the editor becomes the query, as in Fabric.
  const view = editors.get(state.selected);
  if (view?.hasFocus) {
    const sel = view.state.selection.main;
    const text = view.state.sliceDoc(sel.from, sel.to);
    if (text && !text.includes("\n")) nbFind.q = text;
  }
  const scroller = document.querySelector(".cells");
  const top = scroller?.scrollTop;
  renderNotebook();
  if (top != null) document.querySelector(".cells").scrollTop = top;
  findRecompute(false);
  // The bar is kept from the last time it was open: show this query and the replace row if asked for.
  nbFind.bar.classList.toggle("with-replace", nbFind.replace);
  nbFind.bar.querySelector('[aria-label="Show replace"]')?.setAttribute("aria-expanded", String(nbFind.replace));
  const input = nbFind.bar.querySelector(".nb-find-q");
  input.value = nbFind.q;
  input.focus();
  input.select();
}

function closeFind() {
  nbFind.open = false;
  nbFind.undo = null;
  editors.forEach((v) => v.dispatch({ effects: findRefresh.of(null) }));
  nbFind.bar?.remove();
  findOutputMarks();
  const cell = nbFind.matches[nbFind.current]?.cell || selectedCell();
  if (cell) enterCommandMode(cell);
}

// Shows a match: selects its cell, opens hidden code or a rendered Markdown cell, and selects the
// text in the cell's editor without taking focus from the bar.
function findShow(i) {
  const m = nbFind.matches[i];
  if (!m) return;
  nbFind.current = i;
  const cell = m.cell;
  revealCell(cell);  // nbcells.js: open a folded section that hides the match
  selectCell(cell);
  if (m.output != null) {
    if (cell.meta?.outputs_hidden) setMeta(cell, "outputs_hidden", false);
    editors.forEach((v) => v.dispatch({ effects: findRefresh.of(null) }));
    const range = findOutputMarks();
    if (range) {
      for (let p = range.startContainer.parentElement; p; p = p.parentElement) {
        if (p.tagName === "DETAILS" && !p.open) p.open = true;  // a traceback, a folded JSON node
      }
      range.startContainer.parentElement?.scrollIntoView({ block: "center" });
    } else {
      document.querySelector(`[data-cell="${cell.id}"] .cell-results`)?.scrollIntoView({ block: "center" });
    }
    findCount();
    return;
  }
  if (cell.meta?.source_hidden) setMeta(cell, "source_hidden", false);
  if (cell.type === "markdown" && !cell.editing && !cell.meta?.frozen) { cell.editing = true; updateCell(cell); }
  const view = editors.get(cell.id);
  editors.forEach((v) => v.dispatch({ effects: findRefresh.of(null) }));
  if (view && m.to <= view.state.doc.length) {
    view.dispatch({ selection: { anchor: m.from, head: m.to }, effects: CM.EditorView.scrollIntoView(m.from, { y: "center" }) });
  } else {
    document.querySelector(`[data-cell="${cell.id}"]`)?.scrollIntoView({ block: "center" });
  }
  findCount();
  findOutputMarks();
}

function findStep(delta) {
  if (!nbFind.matches.length) return;
  const n = nbFind.matches.length;
  findShow(((nbFind.current < 0 ? (delta > 0 ? -1 : 0) : nbFind.current) + delta + n) % n);
}

// Changes a cell's text through its editor when it has one, so Ctrl+Z in the cell undoes it.
function findWrite(cell, edits) {
  const view = editors.peek(cell.id);  // one out of the page (notebook.js EAGER_EDITORS) stays out
  if (view && view.state.doc.toString() === cell.source) {
    view.dispatch({ changes: edits.map((e) => ({ from: e.from, to: e.to, insert: e.insert })) });
  } else {
    cell.source = findApply(cell.source, edits);
    plainTextChanged(cell);  // notebook.js: its plain text, while its editor is out of the page
  }
}

function replaceOne() {
  const m = nbFind.matches[nbFind.current];
  if (!m) return;
  if (m.output != null) { toast("That match is in a cell's output, which can't be changed. Run the cell again to change it."); findStep(1); return; }
  if (m.cell.meta?.frozen) { toast("That match is in a frozen cell, so it wasn't changed. Unfreeze the cell to change it."); findStep(1); return; }
  const insert = findReplacement(m, nbFind.q, nbFind.with, findOpts());
  findWrite(m.cell, [{ from: m.from, to: m.to, insert }]);
  nbFind.undo = null;
  markDirty();
  findAfterEdit(m.cell);
  findRecompute(true, { cell: m.cell, from: m.from + insert.length });  // the next match after the new text
  if (nbFind.matches.length) findShow(Math.min(nbFind.current, nbFind.matches.length - 1));
}

function replaceAll() {
  const byCell = new Map();
  let frozen = 0;
  let outputs = 0;
  // Every match, not only the 5,000 the bar counts, found again in the cells' text as it is now.
  for (const m of findMatches(state.notebook.cells, nbFind.q, { ...findOpts(), limit: Infinity }).matches) {
    if (m.output != null) { outputs += 1; continue; }
    if (m.cell.meta?.frozen) { frozen += 1; continue; }
    if (!byCell.has(m.cell)) byCell.set(m.cell, []);
    byCell.get(m.cell).push({ from: m.from, to: m.to, insert: findReplacement(m, nbFind.q, nbFind.with, findOpts()) });
  }
  if (!byCell.size) {
    if (frozen || outputs) {
      const all = frozen + outputs;
      const where = !frozen ? "in outputs" : !outputs ? "in frozen cells" : `in frozen cells (${frozen}) or outputs (${outputs})`;
      toast(`${all === 1 ? "The 1 match is" : `All ${all} matches are`} ${where}, which Replace leaves as ${all === 1 ? "it is" : "they are"}, so nothing was changed.`);
    }
    return;
  }
  // Undo puts back each cell's text from before, but only while the cell still has the replaced text.
  nbFind.undo = [...byCell.entries()].map(([cell, edits]) => ({ cell, before: cell.source, after: findApply(cell.source, edits) }));
  let count = 0;
  byCell.forEach((edits, cell) => { findWrite(cell, edits); count += edits.length; findAfterEdit(cell); });
  markDirty();
  findRecompute(false);
  toast(`Replaced ${count} match${count === 1 ? "" : "es"} in ${byCell.size} cell${byCell.size === 1 ? "" : "s"}` +
    (frozen ? `. ${frozen} in frozen cells ${frozen === 1 ? "was" : "were"} left as they are.` : ".") +
    (outputs ? ` ${outputs} in outputs ${outputs === 1 ? "was" : "were"} left as ${outputs === 1 ? "it is" : "they are"}.` : ""));
}

function undoReplaceAll() {
  const undo = nbFind.undo;
  if (!undo) return;
  nbFind.undo = null;
  let kept = 0;
  for (const { cell, before, after } of undo) {
    if (!state.notebook.cells.includes(cell) || cell.source !== after) { kept += 1; continue; }  // changed since
    findWrite(cell, [{ from: 0, to: cell.source.length, insert: before }]);  // a far cell's editor isn't built for it
    findAfterEdit(cell);
  }
  markDirty();
  findRecompute(false);
  toast(kept ? `Replace all was undone, except in ${kept} cell${kept === 1 ? "" : "s"} changed since, which ${kept === 1 ? "was" : "were"} left as ${kept === 1 ? "it is" : "they are"}.`
    : "Replace all was undone.");
}

// What typing in the cell would have refreshed: a rendered Markdown cell, the outline, dependencies.
function findAfterEdit(cell) {
  if (cell.type === "markdown") {
    if (!cell.editing) updateCell(cell);
    refreshOutline();
  } else {
    depsChanged();
  }
}

// The bar is one element kept between redraws of the notebook, so typing in it isn't interrupted.
function nbFindBar() {
  if (!nbFind.open) return null;
  if (nbFind.nb !== state.notebook) {  // another notebook was opened: its cells, not the last one's
    nbFind.nb = state.notebook;
    nbFind.undo = null;
    queueMicrotask(() => findRecompute(false));
  }
  if (!nbFind.bar) {
    const toggle = (key, label, text) => h("button", { class: `tool small nb-find-opt${nbFind[key] ? " toggled" : ""}`, title: label,
      "aria-label": label, "aria-pressed": String(nbFind[key]), onclick: (e) => {
        nbFind[key] = !nbFind[key];
        e.currentTarget.classList.toggle("toggled", nbFind[key]);
        e.currentTarget.setAttribute("aria-pressed", String(nbFind[key]));
        findRecompute(false);
      } }, text);
    const q = h("input", { type: "text", class: "nb-find-q", placeholder: "Find in notebook", "aria-label": "Find in notebook",
      value: nbFind.q, spellcheck: "false" });
    q.addEventListener("input", () => { nbFind.q = q.value; nbFind.undo = null; findRecompute(false); if (nbFind.matches.length) findShow(0); });
    const w = h("input", { type: "text", class: "nb-find-with", placeholder: "Replace with", "aria-label": "Replace with",
      value: nbFind.with, spellcheck: "false" });
    w.addEventListener("input", () => { nbFind.with = w.value; });
    const expand = h("button", { class: "tool small", title: "Show replace", "aria-label": "Show replace",
      "aria-expanded": String(nbFind.replace), onclick: () => {
        nbFind.replace = !nbFind.replace;
        bar.classList.toggle("with-replace", nbFind.replace);
        expand.setAttribute("aria-expanded", String(nbFind.replace));
        if (nbFind.replace) w.focus();
      } }, icon("chevronRight", 14));
    const bar = h("div", { class: `nb-find${nbFind.replace ? " with-replace" : ""}`, role: "search", "aria-label": "Find and replace in notebook",
      onkeydown: (e) => {
        if (e.key === "Escape") { e.preventDefault(); closeFind(); }
        else if (e.key === "Enter" && e.target === q) { e.preventDefault(); findStep(e.shiftKey ? -1 : 1); }
        else if (e.key === "Enter" && e.target === w) { e.preventDefault(); if (e.ctrlKey || e.metaKey) replaceAll(); else replaceOne(); }
        else if ((e.key === "h" || e.key === "H") && (e.ctrlKey || e.metaKey)) { e.preventDefault(); expand.click(); }
      } },
    expand,
    h("div", { class: "nb-find-rows" },
      h("div", { class: "nb-find-row" }, q,
        toggle("matchCase", "Match case", "Aa"), toggle("word", "Match whole word", "ab"), toggle("regex", "Use regular expression", ".*"),
        h("span", { class: "nb-find-count", "aria-live": "polite" }),
        h("button", { class: "tool small", title: "Previous match (Shift+Enter)", "aria-label": "Previous match", "data-needs-match": true, onclick: () => findStep(-1) }, icon("up", 14)),
        h("button", { class: "tool small", title: "Next match (Enter)", "aria-label": "Next match", "data-needs-match": true, onclick: () => findStep(1) }, icon("down", 14)),
        h("label", { class: "nb-find-md", title: "Search Markdown cells too" },
          h("input", { type: "checkbox", checked: nbFind.markdown || null, onchange: (e) => { nbFind.markdown = e.target.checked; findRecompute(false); } }),
          "Markdown"),
        h("label", { class: "nb-find-out", title: "Search cell outputs too: printed text, errors, tables" },
          h("input", { type: "checkbox", checked: nbFind.outputs || null, onchange: (e) => { nbFind.outputs = e.target.checked; findRecompute(false); } }),
          "Outputs"),
        h("button", { class: "tool small", title: "Close (Esc)", "aria-label": "Close find", onclick: closeFind }, icon("dismiss", 14))),
      h("div", { class: "nb-find-row nb-find-replace" }, w,
        btn("Replace", null, replaceOne, "tool outline small", { "data-needs-match": true, title: "Replace this match (Enter)" }),
        btn("Replace all", null, replaceAll, "tool outline small", { "data-needs-match": true, title: "Replace every match (Ctrl+Enter)" }),
        btn("Undo replace all", "undo", undoReplaceAll, "tool small nb-find-undo", { hidden: true }))));
    nbFind.bar = bar;
  }
  // The bar is kept after it closes: Ctrl+H reopening a bar closed without its replace row shows the row.
  nbFind.bar.classList.toggle("with-replace", nbFind.replace);
  nbFind.bar.querySelector("[aria-expanded]")?.setAttribute("aria-expanded", String(nbFind.replace));
  if (nbFind.bar.contains(document.activeElement)) {
    const el = document.activeElement;
    queueMicrotask(() => el.focus({ preventScroll: true }));
  }
  // The notebook was redrawn: cells may have been deleted, added or moved, and outputs drawn anew.
  queueMicrotask(() => {
    if (nbFind.open && nbFind.q && nbFind.nb === state.notebook) findRecompute();
    else { findCount(); findOutputMarks(); }
  });
  return nbFind.bar;
}

// Ctrl+F in command mode and Ctrl+H anywhere in the notebook open the bar; Ctrl+F while editing a
// cell keeps the cell's own search, as in Fabric.
document.addEventListener("keydown", (e) => {
  if (state.view !== "notebook" || !state.notebook || document.getElementById("dialog-root").childElementCount) return;
  if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
  const key = e.key.toLowerCase();
  const inEditor = !!e.target.closest?.(".cm-editor");
  if (e.target.closest?.(".nb-find")) return;
  if (key === "h" || (key === "f" && e.shiftKey) || (key === "f" && !inEditor && !["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName))) {
    e.preventDefault();
    e.stopPropagation();
    openFind(key === "h");
  }
}, true);

// Listed in the Keyboard shortcuts dialog while a notebook is open (handled above and in nbFindBar).
{
  const inNotebook = () => state.view === "notebook";
  registerShortcuts("Notebook: find and replace", [
    { keys: ["Ctrl+H", "Ctrl+Shift+F"], label: "Find and replace across every cell", when: inNotebook },
    { keys: ["Ctrl+F"], label: "In command mode: find across every cell (while editing: find in the cell)", when: inNotebook },
    { keys: ["Enter", "Shift+Enter"], label: "In the find box: go to the next or previous match", when: inNotebook },
    { keys: ["Ctrl+Enter"], label: "In the replace box: replace every match (Enter replaces one)", when: inNotebook },
    { keys: ["Esc"], label: "Close the find bar", when: inNotebook },
  ]);
}
