// Editor parity S35 (WR-1371, Preview): edit rows of a Fabric warehouse result in the SQL page's grid.
//
// Edit rows turns on when the query read one table of a Data warehouse with plain columns and Allow
// changes is checked (the engine says which results qualify: sql_grid_edit_check). The page keeps what
// changed by each row's position in the result (sql_page's row_ids) and sends only that: the engine
// writes the statements from the run's own query and values (sql_grid_edit.py), Review changes shows
// them, and Save goes through the page's change confirm (sqlchanges.js:whChangeConfirm), one
// transaction in which each statement must change exactly one row, or nothing is kept.

const SQL_EDIT_MAX = 200;  // changed rows in one save, as the engine's MAX_CHANGES
const SQL_EDIT_KEYS = "kf.sql.gridkeys.";  // + sqlRefKey + "." + table: the key columns picked, on this PC

function sqlEditState(tab) {
  const ex = tab.exec;
  if (!tab.edit || tab.edit.run !== ex?.id) {
    tab.edit = { run: ex?.id || null, check: null, checking: false, on: false, keys: null, rows: new Map(), adds: [],
      focus: null, editing: null, result: null, saving: false };
  }
  return tab.edit;
}

function sqlEditKeysRead(ref, table) {
  try { return JSON.parse(localStorage.getItem(`${SQL_EDIT_KEYS}${sqlRefKey(ref)}.${table}`) || "null"); } catch { return null; }
}
function sqlEditKeysSave(ref, table, keys) {
  try { localStorage.setItem(`${SQL_EDIT_KEYS}${sqlRefKey(ref)}.${table}`, JSON.stringify(keys)); } catch { /* not kept */ }
}

// How many rows a save would change, and the bar's words for it.
function sqlEditCounts(e) {
  let cells = 0, dels = 0, rows = 0;
  for (const c of e.rows.values()) {
    if (c.delete) dels++;
    else if (Object.keys(c.set || {}).length) { cells += Object.keys(c.set).length; rows++; }
  }
  const adds = e.adds.length;
  return { cells, dels, adds, total: rows + dels + adds };
}
function sqlEditSummary(e) {
  const { cells, dels, adds, total } = sqlEditCounts(e);
  if (!total) return "No changes yet";
  const parts = [cells ? `${cells} cell${cells === 1 ? "" : "s"}` : null, dels ? `${dels} row${dels === 1 ? "" : "s"} to delete` : null,
    adds ? `${adds} new row${adds === 1 ? "" : "s"}` : null].filter(Boolean);
  return `${total} change${total === 1 ? "" : "s"}: ${parts.join(", ")}`;
}

// The engine's answer on whether this result can be edited, asked once per run.
function sqlEditCheck(tab, redraw) {
  const e = sqlEditState(tab);
  if (e.check || e.checking || !e.run) return;
  e.checking = true;
  rpc("sql_grid_edit_check", { execution: e.run })
    .then((c) => { e.check = c; })
    .catch((err) => { e.check = { editable: false, reason: String(err).replace(/^Error: /, "") }; })
    .finally(() => { e.checking = false; redraw(); });
}

// Edit rows in the results toolbar. Off, it stays focusable and says why (aria-disabled, its reason as
// its description), so a keyboard can reach the reason too.
function sqlEditButton(tab, ref, on) {
  const e = sqlEditState(tab);
  const why = !isWarehouseRef(ref) ? (isPlatformRef(ref) ? `Queries on ${SQL_PLATFORMS[ref.kind].name} warehouses only read here.`
      : "A lakehouse table can't be edited from the SQL page. Use a notebook to change it.")
    : ref.kind === "endpoint" ? "A SQL analytics endpoint is read-only."
    : !whChangesTicked(ref) ? "Check Allow changes to edit rows."
    : e.stale && !e.on ? STALE
    : e.checking || !e.check ? "Checking whether this result can be edited..."
    : e.check.editable ? "" : e.check.reason;
  if (isWarehouseRef(ref) && ref.kind === "warehouse" && whChangesTicked(ref)) sqlEditCheck(tab, on.redraw);
  const id = `sql-edit-why-${e.run || "none"}`;
  return h("span", { class: "sql-edit-btn" },
    btn("Edit rows", null, () => {
      if (why) { announce(why); return; }
      if (e.on) on.stop(); else on.start();
    }, `tool small${e.on ? " toggled" : ""}`, {
      "aria-pressed": String(e.on), ...(why ? { "aria-disabled": "true", "aria-describedby": id } : {}),
      title: why || (e.on ? "Leave Edit rows. Changes not saved are kept until you discard them or run the query again."
        : `Change, add and delete rows of ${e.check.table} here. Nothing is sent until you review the changes and confirm.`) }),
    why ? h("span", { id, class: "sr-only" }, why) : null);
}

// The key columns: the first time on a table, the person says which columns pick out one row. Resolves
// to the list, or null when cancelled.
function sqlEditPickKeys(ref, check) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (!done) { done = true; resolve(v); } };
    const can = check.columns.filter((c) => c.key).map((c) => c.name);
    const kept = (sqlEditKeysRead(ref, check.table) || []).filter((k) => can.includes(k));
    const guess = kept.length ? kept : can.filter((n) => /(^|_)(id|key)$/i.test(n)).slice(0, 1);
    const boxes = can.map((name) => h("input", { type: "checkbox", value: name, checked: guess.includes(name) || null,
      onchange: () => { go.disabled = !boxes.some((b) => b.checked); } }));
    const go = btn("Edit rows", null, () => {
      const keys = boxes.filter((b) => b.checked).map((b) => b.value);
      sqlEditKeysSave(ref, check.table, keys);
      finish(keys);
      closeDialog();
    }, "tool primary");
    go.disabled = !boxes.some((b) => b.checked);
    showDialog(`Which columns pick out one row of ${check.table}?`, h("div", { class: "sql-edit-keys" },
      h("p", {}, "Each change is matched by these columns. If a change finds no row, or more than one, nothing is saved."),
      h("fieldset", {}, h("legend", { class: "sr-only" }, "Key columns"),
        ...can.map((name, i) => h("label", { class: "sql-edit-key" }, boxes[i], " ", name))),
      can.length < check.columns.length ? h("p", { class: "muted-text small" },
        "Columns whose values can't be matched exactly as read (float, binary, times the result didn't keep every digit of) can't be keys.") : null,
      h("p", { class: "muted-text small" }, "Kept for this table on this PC.")),
    [btn("Cancel", null, () => { finish(null); closeDialog(); }, "tool outline"), go], () => finish(null));
    (boxes.find((b) => b.checked) || boxes[0])?.focus();
  });
}

// What a row's change is: {set: {column: text|null}} or {delete: true}.
function sqlEditRow(e, id) {
  if (!e.rows.has(id)) e.rows.set(id, { set: {} });
  return e.rows.get(id);
}
function sqlEditTidy(e, id) {
  const c = e.rows.get(id);
  if (c && !c.delete && !Object.keys(c.set || {}).length) e.rows.delete(id);
}
// Whether one more changed row fits in a save; says what to do when it doesn't.
function sqlEditRoom(e, id) {
  if (id !== undefined && e.rows.has(id)) return true;
  if (sqlEditCounts(e).total < SQL_EDIT_MAX) return true;
  announce(`One save takes up to ${SQL_EDIT_MAX} changed rows. Review and save these, then carry on.`);
  e.full = true;
  return false;
}

const STALE = "Run the query again to edit more rows: the rows you saved have changed since it read them.";
const sqlEditText = (v) => (v === null || v === undefined ? "NULL" : String(v));

// The grid in Edit rows: role="grid", a roving cell focus, Enter or F2 edits a cell, Esc undoes it,
// Delete marks the row for deletion (as does each row's Delete row button), Ctrl+0 sets NULL.
function sqlEditGrid(r, e, on) {
  const cols = e.check.columns;
  const keyed = new Set(e.keys);
  const ids = r.row_ids || r.rows.map((_, k) => r.offset + k);
  const focusAt = e.focus || { r: 0, c: 0 };
  const cellAt = (rk, c) => `${rk}:${c}`;
  const nameOf = (rk) => (rk < ids.length ? `row ${r.offset + rk + 1}` : `new row ${rk - ids.length + 1}`);
  const cell = (rk, c, content, attrs = {}) => h("td", { role: "gridcell", tabindex: cellAt(rk, c) === cellAt(focusAt.r, focusAt.c) ? "0" : "-1",
    "data-r": String(rk), "data-c": String(c), ...attrs }, ...content);
  const head = h("tr", { role: "row" }, h("th", { role: "columnheader", class: "i" }, h("span", { class: "sr-only" }, "Row")),
    ...cols.map((c) => h("th", { role: "columnheader" }, c.name, keyed.has(c.name) ? h("span", { class: "sql-edit-keytag" }, " key") : null,
      !c.edit ? h("span", { class: "sr-only" }, " (can't be edited)") : null)));
  const body = r.rows.map((row, rk) => {
    const id = ids[rk];
    const ch = e.rows.get(id);
    const del = !!ch?.delete;
    return h("tr", { role: "row", class: del ? "sql-edit-del" : null, "data-id": String(id) },
      h("th", { role: "rowheader", class: "i" }, String(r.offset + rk + 1),
        e.stale ? null : btn(del ? "Undo delete" : "Delete row", null, () => on.toggleDelete(rk), "tool small sql-edit-delbtn",
          { "aria-label": `${del ? "Undo delete of" : "Delete"} ${nameOf(rk)}` }),
        del ? h("span", { class: "sr-only" }, " (to delete)") : null),
      ...cols.map((c, ci) => {
        const old = row[ci];
        const changed = ch && !del && Object.prototype.hasOwnProperty.call(ch.set, c.name);
        const editing = e.editing && e.editing.r === rk && e.editing.c === ci;
        if (editing) {
          return cell(rk, ci, [h("input", { class: "sql-edit-input", value: changed ? (ch.set[c.name] ?? "") : (old === null ? "" : String(old)),
            "aria-label": `${c.name}, ${nameOf(rk)}`, spellcheck: "false" })], { class: "sql-edit-editing" });
        }
        return cell(rk, ci, changed
          ? [h("s", { "aria-hidden": "true" }, sqlEditText(old)), " ", sqlEditText(ch.set[c.name]), h("span", { class: "sr-only" }, ` (was ${sqlEditText(old)})`)]
          : [cellText(old)], { class: `${changed ? "sql-edit-changed" : ""}${keyed.has(c.name) ? " sql-edit-key" : ""}${old === null && !changed ? " null" : ""}` });
      }));
  });
  const adds = e.adds.map((a, ai) => {
    const rk = ids.length + ai;
    return h("tr", { role: "row", class: "sql-edit-new" },
      h("th", { role: "rowheader", class: "i" }, "+", h("span", { class: "sr-only" }, " (new row)"),
        btn("Remove", null, () => on.removeAdd(ai), "tool small sql-edit-delbtn", { "aria-label": `Remove ${nameOf(rk)}` })),
      ...cols.map((c, ci) => {
        const editing = e.editing && e.editing.r === rk && e.editing.c === ci;
        const has = Object.prototype.hasOwnProperty.call(a.values, c.name);
        if (editing) {
          return cell(rk, ci, [h("input", { class: "sql-edit-input", value: has ? (a.values[c.name] ?? "") : "",
            "aria-label": `${c.name}, ${nameOf(rk)}`, spellcheck: "false" })], { class: "sql-edit-editing" });
        }
        return cell(rk, ci, [has ? sqlEditText(a.values[c.name]) : ""], { class: has ? "" : "muted-text" });
      }));
  });
  const table = h("table", { role: "grid", class: "sql-result-table sql-edit-grid", "aria-rowcount": String(r.rows.length + e.adds.length + 1),
    "aria-label": `Edit rows of ${e.check.table}. Arrow keys move, Enter or F2 edits a cell, Escape undoes it, Ctrl+0 sets NULL, Delete marks the row for deletion.` },
  h("thead", {}, head), h("tbody", {}, ...body, ...adds));
  const rowsN = r.rows.length + e.adds.length;
  const at = (td) => ({ r: Number(td.dataset.r), c: Number(td.dataset.c) });
  table.addEventListener("focusin", (ev) => {
    const td = ev.target.closest("td[role=gridcell]");
    if (!td) return;
    e.focus = at(td);
    for (const x of table.querySelectorAll("td[tabindex='0']")) if (x !== td) x.tabIndex = -1;
    td.tabIndex = 0;
  });
  table.addEventListener("keydown", (ev) => {
    const input = ev.target.closest(".sql-edit-input");
    const td = ev.target.closest("td[role=gridcell]");
    if (!td) return;
    const pos = at(td);
    if (input) {
      if (ev.key === "Enter" || ev.key === "Tab") { ev.preventDefault(); on.commit(pos, input.value); }
      else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); on.cancelEdit(pos); }
      else if (ev.key === "0" && ev.ctrlKey) { ev.preventDefault(); on.commit(pos, null); }
      return;
    }
    const move = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[ev.key];
    if (move) {
      ev.preventDefault();
      const nr = Math.max(0, Math.min(rowsN - 1, pos.r + move[0])), nc = Math.max(0, Math.min(cols.length - 1, pos.c + move[1]));
      table.querySelector(`td[data-r="${nr}"][data-c="${nc}"]`)?.focus();
    } else if (ev.key === "Home" || ev.key === "End") {
      ev.preventDefault();
      table.querySelector(`td[data-r="${pos.r}"][data-c="${ev.key === "Home" ? 0 : cols.length - 1}"]`)?.focus();
    } else if (ev.key === "Enter" || ev.key === "F2") {
      ev.preventDefault();
      on.beginEdit(pos);
    } else if (ev.key === "Escape") {
      if (on.undoCell(pos)) { ev.preventDefault(); ev.stopPropagation(); }
    } else if (ev.key === "Delete" && pos.r < r.rows.length) {
      ev.preventDefault();
      on.toggleDelete(pos.r);
    } else if (ev.key === "0" && ev.ctrlKey) {
      ev.preventDefault();
      on.commit(pos, null);
    }
  });
  table.addEventListener("dblclick", (ev) => {
    const td = ev.target.closest("td[role=gridcell]");
    if (td && !ev.target.closest(".sql-edit-input")) on.beginEdit(at(td));
  });
  return table;
}

// Edit rows on the SQL page: the bar, the grid, Review changes and Save. ctx: { tab, ref, r, redraw,
// openTab, rerun, historyAdd }. Returns the nodes that take the grid's place.
function sqlEditView(ctx) {
  const { tab, ref, r, redraw } = ctx;
  const e = sqlEditState(tab);
  const cols = e.check.columns;
  const ids = r.row_ids || r.rows.map((_, k) => r.offset + k);
  // The redraw is synchronous, so the cell (or its box) gets focus at once: typing never lands elsewhere.
  const focusCell = (pos) => {
    const td = document.querySelector(`.sql-edit-grid td[data-r="${pos.r}"][data-c="${pos.c}"]`)
      || document.querySelector(`.sql-edit-grid td[data-r="${Math.max(0, r.rows.length - 1)}"][data-c="${pos.c}"]`);  // a row that went
    const box = td?.querySelector(".sql-edit-input");
    (box || td)?.focus();
    box?.select();
  };
  const again = (pos) => { e.full = false; redraw(); if (pos) focusCell(pos); };
  const isAdd = (pos) => pos.r >= ids.length;
  const on = {
    beginEdit(pos) {
      if (e.stale) { announce(STALE); return; }
      if (!cols[pos.c].edit) { announce(`${cols[pos.c].name} can't be edited here.`); return; }
      if (!isAdd(pos) && e.keys.includes(cols[pos.c].name)) { announce("Key columns can't be edited: they say which row to change."); return; }
      if (!isAdd(pos) && e.rows.get(ids[pos.r])?.delete) { announce("This row is marked for deletion. Undo that to edit it."); return; }
      if (!isAdd(pos) && !sqlEditRoom(e, ids[pos.r])) { redraw(); return; }
      e.editing = pos;
      again(pos);
    },
    commit(pos, value) {
      e.editing = null;
      const name = cols[pos.c].name;
      if (isAdd(pos)) {
        e.adds[pos.r - ids.length].values[name] = value;
      } else {
        const old = r.rows[pos.r][pos.c];
        const row = sqlEditRow(e, ids[pos.r]);
        if (value !== null && old !== null && String(old) === value) delete row.set[name];
        else if (value === null && old === null) delete row.set[name];
        else row.set[name] = value;
        sqlEditTidy(e, ids[pos.r]);
      }
      announce(`${name} set to ${sqlEditText(value)}. ${sqlEditSummary(e)}.`);
      again(pos);
    },
    cancelEdit(pos) { e.editing = null; again(pos); },
    undoCell(pos) {
      const name = cols[pos.c].name;
      if (isAdd(pos)) {
        const a = e.adds[pos.r - ids.length];
        if (!Object.prototype.hasOwnProperty.call(a.values, name)) return false;
        delete a.values[name];
      } else {
        const row = e.rows.get(ids[pos.r]);
        if (!row || row.delete || !Object.prototype.hasOwnProperty.call(row.set, name)) return false;
        delete row.set[name];
        sqlEditTidy(e, ids[pos.r]);
      }
      announce(`${name} change undone. ${sqlEditSummary(e)}.`);
      again(pos);
      return true;
    },
    toggleDelete(rk) {
      if (e.stale) { announce(STALE); return; }
      const id = ids[rk];
      const row = e.rows.get(id);
      const label = e.keys.map((k) => `${k} ${sqlEditText(r.rows[rk][cols.findIndex((c) => c.name === k)])}`).join(", ");
      if (row?.delete) {
        e.rows.delete(id);
        announce(`Row with ${label} no longer marked for deletion.`);
      } else {
        if (!sqlEditRoom(e, id)) { redraw(); return; }
        e.rows.set(id, { delete: true });
        announce(`Row with ${label} marked for deletion. Escape undoes it.`);
      }
      again({ r: rk, c: e.focus?.c ?? 0 });
    },
    removeAdd(ai) {
      e.adds.splice(ai, 1);
      announce(`New row removed. ${sqlEditSummary(e)}.`);
      again({ r: Math.max(0, ids.length + ai - 1), c: 0 });
    },
  };
  // Esc on a row marked for deletion undoes it, as the announcement says.
  const undoDelete = on.undoCell;
  on.undoCell = (pos) => {
    if (!isAdd(pos) && e.rows.get(ids[pos.r])?.delete) { on.toggleDelete(pos.r); return true; }
    return undoDelete(pos);
  };
  const { total } = sqlEditCounts(e);
  const add = e.stale ? null : btn("Add row", "add", () => {
    if (!sqlEditRoom(e)) { redraw(); return; }
    e.adds.push({ values: {} });
    const pos = { r: ids.length + e.adds.length - 1, c: Math.max(0, cols.findIndex((c) => c.edit)) };
    e.editing = pos;
    announce(`New row added at the end. ${sqlEditSummary(e)}.`);
    again(pos);
  }, "tool small");
  const discard = btn("Discard", null, () => {
    Object.assign(e, { rows: new Map(), adds: [], editing: null, result: null, full: false });
    announce("Changes discarded.");
    again(e.focus || { r: 0, c: 0 });
  }, "tool small", { disabled: !total && !e.result });
  const review = e.stale ? null : btn("Review changes", null, () => sqlEditReview(ctx, review), "tool small primary", { disabled: !total || e.saving });
  const result = e.result;
  const bar = h("div", { class: `sql-edit-bar${result && !result.ok ? " bad" : ""}${result?.ok ? " ok" : ""}` },
    h("span", { class: "sql-edit-count", role: "status", tabindex: "-1" },
      result?.ok ? result.text : e.saving ? "Saving..." : sqlEditSummary(e)),
    e.full ? h("span", { class: "sql-edit-full", role: "alert" }, `One save takes up to ${SQL_EDIT_MAX} changed rows. Review and save these, then carry on.`) : null,
    result && !result.ok ? h("span", { class: "sql-edit-failed", role: "alert" }, h("b", {}, "Nothing was saved. "), result.text,
      ` Your ${total} change${total === 1 ? " is" : "s are"} still here. Run again reads the rows as they are now and clears these changes, so you can redo them.`) : null,
    h("span", { class: "spacer" }),
    result && !result.ok ? btn("Run again", null, ctx.rerun, "tool small") : null,
    ...(e.stale ? [] : [btn("Key columns...", null, async () => {
      const keys = await sqlEditPickKeys(ref, e.check);
      if (keys) { e.keys = keys; announce(`Rows are matched by ${keys.join(", ")}.`); }
      redraw();
    }, "tool small", { title: `Rows are matched by ${e.keys.join(", ")}. Change which columns pick out one row.` }), add, discard, review]));
  return [bar, sqlEditGrid(r, e, on)];
}

// Review changes: the engine builds the statements (a dry run, nothing sent), shown before anything runs.
// Save goes to the page's change confirm, then runs them as one change.
async function sqlEditReview(ctx, opener) {
  const { tab, ref, r, redraw } = ctx;
  const e = sqlEditState(tab);
  const changes = [...[...e.rows].map(([row, c]) => (c.delete ? { row, delete: true } : { row, set: c.set })),
    ...e.adds.filter((a) => Object.keys(a.values).length).map((a) => ({ insert: a.values }))];
  let plan;
  try {
    plan = await rpc("sql_grid_edit", { execution: e.run, keys: e.keys, changes, dry_run: true });
  } catch (err) {
    e.result = { ok: false, text: String(err).replace(/^Error: /, "") };
    redraw();
    return;
  }
  if (plan.refused) {
    e.result = { ok: false, text: `Statement ${plan.refused.statement} was refused (${plan.refused.reason}).` };
    redraw();
    return;
  }
  const script = plan.grid_edit.statements.map((st) => `${st};`).join("\n");
  sqlEditReviewDialog(ref, plan, {
    back: () => { closeDialog(); opener?.isConnected ? opener.focus() : document.querySelector(".sql-edit-bar .primary")?.focus(); },
    openTab: () => { closeDialog(); ctx.openTab(`Changes to ${plan.grid_edit.table}`, script); },
    save: async () => {
      closeDialog();
      if (!(await whChangeConfirm(ref, plan))) { setTimeout(() => document.querySelector(".sql-edit-bar .primary")?.focus()); return; }
      sqlEditSave(ctx, changes, script);
    },
  });
}

// The review itself: each change in words, columns left out of the match, and the statements.
function sqlEditReviewDialog(ref, plan, on) {
  const g = plan.grid_edit;
  const script = g.statements.map((st) => `${st};`).join("\n");
  const save = btn("Save changes", null, on.save, "tool primary");
  showDialog(`Review ${g.changes.length} change${g.changes.length === 1 ? "" : "s"} to ${g.table}`, h("div", { class: "sql-edit-review" },
    h("ul", {}, ...g.changes.map((line) => h("li", {}, line))),
    g.unmatched.length ? h("p", { class: "muted-text small" },
      `Not compared when matching a row: ${g.unmatched.join("; ")}.`) : null,
    h("pre", { class: "sql-edit-script", tabindex: "0", "aria-label": "The statements that run" }, script),
    h("p", { class: "muted-text small" }, `Runs in Fabric on ${ref.name} and uses capacity, in one transaction. Each statement must change exactly one row; if any row changed after your query read it, nothing is kept.`)),
  [btn("Open in a new tab", null, on.openTab, "tool outline"), btn("Back", null, on.back, "tool outline"), save], () => {});
  save.focus();
}

async function sqlEditSave(ctx, changes, script) {
  const { tab, ref, r, redraw } = ctx;
  const e = sqlEditState(tab);
  e.saving = true;
  redraw();
  const startedAt = Date.now();
  let status;
  try {
    status = await rpc("sql_grid_edit", { execution: e.run, keys: e.keys, changes, confirm: true, confirm_name: ref.name });
    let wait = 150;
    while (["queued", "running", "cancelling"].includes(status.state)) {
      await new Promise((res) => setTimeout(res, wait));
      wait = Math.min(1000, wait * 1.5);
      status = await rpc("sql_status", { execution: status.id });
    }
  } catch (err) {
    status = { state: "failed", error: String(err).replace(/^Error: /, "") };
  }
  e.saving = false;
  ctx.historyAdd({ at: startedAt, sql: script, state: status.state, seconds: status.seconds ?? null, rows: status.rows ?? null,
    change: true, affected: status.affected ?? null, error: status.state === "completed" ? undefined : sqlHistoryError(status.error),
    batch: status.failed_batch || undefined });
  if (tab.edit !== e) return;  // the query ran again meanwhile
  if (status.state === "completed") {
    const ids = r.row_ids || r.rows.map((_, k) => r.offset + k);
    const cols = e.check.columns;
    const updated = [...e.rows.values()].filter((c) => !c.delete).length;
    const deleted = [...e.rows.values()].filter((c) => c.delete).length;
    const added = changes.filter((c) => c.insert).length;
    // The grid shows the values saved; a deleted row goes, a new one is added at the end.
    const keep = [], keepIds = [];
    r.rows.forEach((row, k) => {
      const c = e.rows.get(ids[k]);
      if (c?.delete) return;
      keep.push(cols.map((col, ci) => (c && Object.prototype.hasOwnProperty.call(c.set, col.name) ? c.set[col.name] : row[ci])));
      keepIds.push(ids[k]);
    });
    r.rows = keep;
    r.row_ids = keepIds;
    const text = `Saved ${updated + deleted + added} change${updated + deleted + added === 1 ? "" : "s"} to ${e.check.table}: ` +
      [`${updated} row${updated === 1 ? "" : "s"} updated`, `${deleted} deleted`, `${added} added`].join(", ") +
      ". The grid shows your values; run the query again to read the table as it is now.";
    Object.assign(e, { rows: new Map(), adds: [], editing: null, result: { ok: true, text } });
    e.stale = true;  // positions no longer match the run's snapshot: run the query again to edit more
    announce(text);
  } else {
    e.result = { ok: false, text: String(status.error || `The save ${status.state}.`).replace(/^Error: /, "") };
    announce(`Nothing was saved. ${e.result.text}`);
  }
  redraw();
  setTimeout(() => document.querySelector(".sql-edit-count")?.focus?.());
}
