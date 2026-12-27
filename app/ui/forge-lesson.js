// Academy lesson to notebook (Forge Blocks WR-854, Preview; mockup board 3, approved 2026-12-09).
// "Open in notebook" on a DuckDB SQL exercise makes a notebook with the exercise's task, its sample data
// and an `answer` cell (academy/notebook_starter.py). In that notebook a side pane checks the work with the
// exercise's own validation, then offers Save to my library and shows where the code has been checked.
// Grading is the Academy's (academy_validate): this pane never decides a pass itself.

const fls = { info: new Map(), check: new Map(), busy: false, hidden: new Set() };

function forgeLessonButton(ex, pack) {
  if (!forgeBlocksShown() || ex.adapter !== "duckdb_lab") return null;
  return btn("Open in notebook", "notebook", async () => {
    const nb = await attempt(() => rpc("forge_lesson_open", { pack_id: pack, exercise_id: ex.id }), "Couldn't open the exercise in a notebook");
    if (!nb) return;
    fls.info.delete(nb.name);
    fls.focusCheck = nb.name;  // once the Exercise pane draws, focus its Check my work
    await openNotebook(nb.name);
    toast("Opened in a new notebook. Write your SQL in the answer cell, then choose Check my work.");
  }, "tool outline", { title: "A notebook with this exercise's data and your answer cell. Check my work grades it the same way." });
}

function flInfo(name) {
  if (fls.info.has(name)) return fls.info.get(name);
  fls.info.set(name, null);
  rpc("forge_lesson_info", { notebook: name }).then((info) => {
    fls.info.set(name, info || false);
    if (info && state.notebook?.name === name) {
      renderNotebook();
      if (fls.focusCheck === name) document.querySelector(".fl-pane .fl-check")?.focus();
    }
    if (fls.focusCheck === name) fls.focusCheck = null;
  }, () => fls.info.set(name, false));
  return null;
}

function forgeLessonPanel(nb) {
  if (!forgeBlocksShown() || fls.hidden.has(nb.name)) return null;
  const info = flInfo(nb.name);
  if (!info) return null;
  if (nb.comments?.open || nb.prove?.open || (fbs.open && fbs.block)) return null;  // one side pane at a time
  const c = fls.check.get(nb.name);
  const passed = !!c?.passed;
  const checks = !c ? h("p", { class: "muted-text" }, "Check my work grades the SQL in the answer cell on a fresh copy of this exercise's data.")
    : c.running ? h("p", { class: "muted-text", role: "status" }, "Checking on this PC…")
      : c.error ? h("p", { class: "error-text", role: "alert" }, c.error)
        : h("div", { class: `fl-result ${passed ? "pass" : "fail"}`, role: "status" },
          h("b", {}, passed ? `Check my work: passed ${c.results.length} of ${c.results.length}.` :
            `Not yet: ${c.results.filter((r) => r.passed).length} of ${c.results.length} checks pass.`),
          h("ul", {}, c.results.map((r) => h("li", {}, `${r.passed ? "✓" : "✗"} ${r.message || r.detail || r.kind}`))));
  const nameIn = h("input", { value: info.title, maxlength: 100, disabled: !passed });
  const row = (label, word, cls, note) => h("div", { class: "fl-where" }, h("span", {}, label), h("span", { class: `pill-s ${cls}`, title: note || null }, word));
  return h("aside", { class: "commentspane fl-pane", "aria-label": "Exercise" },
    h("div", { class: "explorer-head" }, `${info.exercise} ${info.title}`,
      h("button", { class: "tool small", "aria-label": "Hide the exercise pane", onclick: () => { fls.hidden.add(nb.name); renderNotebook(); flFocusSelectedCell(); } }, icon("dismiss", 14))),
    h("div", { class: "fb-pane-body" },
      btn("Check my work", "ok", () => flCheck(nb, info), "tool primary fl-check", { disabled: fls.busy }),
      checks,
      h("h3", { class: "fl-h" }, "Save what you built"),
      h("p", { class: "muted-text" }, passed ? "Turned on because Check my work passed." : "Turns on once Check my work passes."),
      h("label", { class: "field" }, "Name", nameIn),
      h("div", { class: "fb-actions-inline" },
        btn("Save to my library", "save", () => flSave(nb, info, nameIn.value), "tool primary", { disabled: !passed }),
        info.suggested_block ? btn("Use the block instead", null, () => { state.showExplorer = true; state.explorerTab = "blocks"; fbOpen(info.suggested_block); }, "tool outline") : null),
      h("h3", { class: "fl-h" }, "Before you deploy"),
      h("p", { class: "muted-text" }, "Where this code has really been checked. It says Checked only after a check passes there."),
      row(`This PC (${info.engine || "DuckDB"})`, passed ? "Checked" : "Not checked yet", passed ? "pass" : "neu"),
      row("Fabric", "Not run yet", "neu", "A run on Fabric uses your test workspace and needs your OK first."),
      row("Databricks", "Not run yet", "neu"),
      info.does_not_verify.length ? h("div", {}, h("p", { class: "muted-text" }, "A pass doesn't prove:"),
        h("ul", { class: "fl-list" }, info.does_not_verify.map((t) => h("li", {}, t)))) : null,
      h("p", { class: "muted-text" }, "Nothing is sent to the cloud from this pane. ",
        h("button", { class: "link-btn", onclick: () => { academyPage.pack = info.pack; academyOpen(info.exercise); } }, "Back to the exercise"))));
}

// With the pane gone, focus goes to the selected cell (or the first one) rather than nowhere.
function flFocusSelectedCell() {
  const el = document.querySelector(`[data-cell="${state.selected}"]`) || document.querySelector("[data-cell]");
  el?.focus({ preventScroll: true });
}

async function flCheck(nb, info) {
  if (fls.busy) return;
  fls.busy = true;
  fls.check.set(nb.name, { running: true });
  renderNotebook();
  try {
    const r = await rpc("forge_lesson_check", { notebook: nb.name, sources: nb.cells.map((c) => c.source) });
    fls.check.set(nb.name, r);
    if (r.passed && r.recorded) toast(`${info.exercise} passed. It counts in your Academy progress.`);
  } catch (err) {
    fls.check.set(nb.name, { error: friendlyError(err).text });
  } finally {
    fls.busy = false;
  }
  if (state.notebook?.name !== nb.name) return;
  renderNotebook();
  document.querySelector(".fl-pane .fl-check")?.focus();  // focus stays on the button that was pressed
  const said = document.querySelector(".fl-pane .fl-result b, .fl-pane .error-text");
  if (said && typeof announce === "function") announce(said.textContent);  // the result node is new, so say it
}

async function flSave(nb, info, name) {
  const cells = nb.cells.filter((c) => c.type === "code").map((c) => ({ type: "code", source: c.source }));
  const saved = await attempt(() => rpc("forge_library_save_cells", { place: "mine", name: name || info.title, cells,
    lesson: `${info.pack}/${info.exercise}`, description: `Built in the ${info.exercise} exercise` }), "Couldn't save");
  if (saved) toast(`Saved ${saved.name} to My library.`, false, { action: { label: "Open library", run: () => { fbs.lib.place = "mine"; fbs.lib.standard = false; go("forgeLibrary"); } } });
}
