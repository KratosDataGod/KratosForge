// Academy > Assessments > Review (Preview, ACP-07 WR-758): board 10 of the program mockups. Questions you met in
// finished exams come back before they fade (academy/review.py, a Leitner schedule). Answer, say how sure you were
// and check: only a right answer you were sure of moves a question to a longer gap. Kept on this PC
// (academy_review, academy_review_answer); nothing is sent anywhere. Keys: 1 to 9 pick an answer, N or S set how
// sure, Enter checks and then goes on.

const academyReviewUi = { open: false, data: null, total: 0, done: 0, pick: [], sure: false, result: null, busy: false, skipped: [],
  refocus: false, stopped: false };
const ACADEMY_REVIEW_GAPS = { 1: "Every day", 3: "3 days", 7: "7 days", 16: "16 days", 35: "35 days" };

function academyReviewOpen() {
  Object.assign(academyReviewUi, { open: true, data: null, total: 0, done: 0, pick: [], sure: false, result: null, skipped: [], stopped: false });
  academyPage.tab = "assessments";
  academyPage.open = null;
  go("academy");
}

function academyReviewClose() {
  academyReviewUi.open = false;
  render();
}

async function renderAcademyReview(body) {
  const ui = academyReviewUi;
  if (!ui.data) {
    const data = await rpc("academy_review", { pack_id: academyPage.pack }).catch((err) => {
      if (body.isConnected) fill(body, errorPanel(err, { label: "Couldn't load your review", retry: () => render() }));
      return null;
    });
    if (!data || !body.isConnected) return;
    ui.data = data;
    if (!ui.done) ui.total = data.due.length;   // read again after the last answer: Done for today shows what changed
  }
  const crumb = h("nav", { class: "row academy-review-crumb", "aria-label": "Breadcrumb" },
    h("button", { type: "button", class: "academy-link", onclick: academyReviewClose }, "Assessments"),
    h("span", { class: "muted-text", "aria-hidden": "true" }, "›"), h("span", { "aria-current": "page" }, "Review"));
  const queue = ui.data.due.filter((q) => !ui.skipped.includes(q.item));
  const current = ui.result ? ui.data.due.find((q) => q.item === ui.result.item) : ui.stopped ? null : queue[0];
  fill(body, crumb, current ? academyReviewQuestion(current) : academyReviewDone(ui.data), h("p", { class: "muted-text small" }, ACADEMY_LOCAL));
}

function academyReviewQuestion(q) {
  const ui = academyReviewUi;
  const total = ui.total;
  const n = Math.min(ui.done + ui.skipped.length + (ui.result ? 0 : 1), total);
  const head = h("div", { class: "row wrap academy-review-head" },
    h("h2", {}, `Review · ${n} of ${total}`), h("span", { class: "spacer" }),
    h("div", { class: "academy-bar academy-review-bar", role: "img", "aria-label": `${ui.done} of ${total} done` },
      h("div", { style: `width:${total ? Math.round((100 * ui.done) / total) : 0}%` })),
    btn("Stop for today", null, () => { Object.assign(ui, { stopped: true, result: null, data: null }); render(); }, "tool outline"));
  const last = q.last ? Math.round((new Date(`${ui.data.today}T00:00:00`) - new Date(`${q.last}T00:00:00`)) / 86400000) : null;
  const meta = h("div", { class: "row wrap small muted-text" }, h("span", { class: "academy-chip" }, q.objective),
    h("span", {}, `Seen ${q.seen} time${q.seen === 1 ? "" : "s"}${last == null ? "" : ` · last ${last === 0 ? "today" : last === 1 ? "yesterday" : `${last} days ago`}`}`));
  const live = h("div", { class: "academy-review-live", role: "status", "aria-live": "polite" });
  if (ui.result) {
    const r = ui.result;
    const right = new Set(r.key);
    const msg = !r.correct ? "Not quite. This comes back tomorrow."
      : r.sure_gap_days ? `Right. You said not sure, so this comes back in ${r.gap_days} day${r.gap_days === 1 ? "" : "s"} instead of ${r.sure_gap_days}.`
        : `Right. This comes back in ${r.gap_days} day${r.gap_days === 1 ? "" : "s"}.`;
    fill(live, h("p", { class: `academy-review-notice ${r.correct ? "ok" : "warn"}` }, msg));
    const next = btn("Next", null, academyReviewNext, "tool primary");
    setTimeout(() => { if (next.isConnected) next.focus(); }, 0);
    return h("section", { class: "card pad academy-review", "aria-labelledby": "academy-review-q" }, head, live, meta,
      h("p", { class: "academy-review-stem", id: "academy-review-q" }, q.stem),
      h("ul", { class: "academy-review-opts after" }, q.options.map((o) => {
        const mine = ui.pick.includes(o.id);
        return h("li", { class: right.has(o.id) ? "right" : mine ? "wrong" : null },
          `${o.text}`, right.has(o.id) ? h("span", { class: "academy-ok" }, " · right answer") : mine ? h("span", { class: "muted-text" }, " · your answer") : null);
      })),
      r.explanation ? h("p", { class: "academy-note" }, r.explanation, " ",
        r.source ? h("a", { href: "#", onclick: (e) => { e.preventDefault(); openLink(r.source); } },
          typeof assessSourceName === "function" ? assessSourceName(r.source) : "Microsoft Learn") : null) : null,
      h("div", { class: "row" }, next));
  }
  const multi = q.type === "multiple";
  const opts = h("fieldset", { class: "academy-review-opts" },
    h("legend", { class: "sr-only" }, multi ? `Choose ${q.picks} answers` : "Choose one answer"),
    q.options.map((o, i) => {
      const input = h("input", { type: multi ? "checkbox" : "radio", name: "academy-review-opt", value: o.id,
        onchange: (e) => {
          if (multi) ui.pick = e.target.checked ? [...new Set([...ui.pick, o.id])] : ui.pick.filter((x) => x !== o.id);
          else ui.pick = [o.id];
        } });
      input.checked = ui.pick.includes(o.id);
      return h("label", { class: "academy-review-opt" }, input, h("span", { class: "muted-text small", "aria-hidden": "true" }, `${i + 1}`), o.text);
    }));
  const conf = h("div", { class: "academy-review-conf", role: "group", "aria-labelledby": "academy-review-sure" },
    [[false, "Not sure", "Right keeps the same gap"], [true, "Sure", "Right moves it to a longer gap"]].map(([v, label, hint]) =>
      h("button", { type: "button", "aria-pressed": ui.sure === v ? "true" : "false", onclick: () => { ui.sure = v; render(); } },
        label, h("small", {}, hint))));
  const panel = h("section", { class: "card pad academy-review", "aria-labelledby": "academy-review-q", tabindex: "-1",
    onkeydown: (e) => academyReviewKeys(e, q) }, head, live, meta,
  h("p", { class: "academy-review-stem", id: "academy-review-q" }, q.stem),
  multi ? h("p", { class: "muted-text small" }, `Choose ${q.picks}.`) : null, opts,
  h("h3", { id: "academy-review-sure" }, "How sure are you?"), conf,
  h("div", { class: "row" }, btn("Check", null, () => academyReviewCheck(q), "tool primary", ui.busy ? { disabled: "" } : {}),
    h("button", { type: "button", class: "academy-link", onclick: () => { ui.skipped.push(q.item); ui.pick = []; ui.sure = false; render(); } }, "Skip")));
  if (ui.refocus) { ui.refocus = false; setTimeout(() => { if (panel.isConnected) panel.focus(); }, 0); }
  return panel;
}

function academyReviewKeys(e, q) {
  if (e.target.closest && e.target.closest("button, a")) return;
  const ui = academyReviewUi;
  const k = e.key;
  if (/^[1-9]$/.test(k) && q.options[Number(k) - 1]) {
    const id = q.options[Number(k) - 1].id;
    ui.pick = q.type === "multiple" ? (ui.pick.includes(id) ? ui.pick.filter((x) => x !== id) : [...ui.pick, id]) : [id];
  } else if (k === "n" || k === "N") ui.sure = false;
  else if (k === "s" || k === "S") ui.sure = true;
  else if (k === "Enter") { e.preventDefault(); academyReviewCheck(q); return; } else return;
  e.preventDefault();
  ui.refocus = true;
  render();
}

async function academyReviewCheck(q) {
  const ui = academyReviewUi;
  if (ui.busy) return;
  if (!ui.pick.length) { toast("Choose an answer first"); return; }
  ui.busy = true;
  const r = await attempt(() => rpc("academy_review_answer", { pack_id: academyPage.pack, item: q.item, choice: ui.pick,
    confidence: ui.sure ? "sure" : "unsure" }), "Could not check the answer");
  ui.busy = false;
  if (!r) return;
  Object.assign(ui, { result: r, done: ui.done + 1 });
  render();
}

function academyReviewNext() {
  const ui = academyReviewUi;
  const item = ui.result?.item;
  const due = ui.data.due.filter((q) => q.item !== item);
  const left = due.some((q) => !ui.skipped.includes(q.item));
  Object.assign(ui, { result: null, pick: [], sure: false, data: left ? { ...ui.data, due } : null, stopped: !left });
  render();
}

function academyReviewDone(d) {
  const ui = academyReviewUi;
  const empty = !d.items;
  return h("section", { class: "card pad academy-review", "aria-labelledby": "academy-review-done" },
    h("h2", { id: "academy-review-done" }, empty ? "Nothing to review yet" : ui.done ? "Done for today" : "Nothing due today"),
    h("p", { class: "muted-text small" }, empty
      ? "Questions you answer in a practice exam, diagnostic or drill come back here a day later, then at longer gaps as you get them right."
      : [ui.done ? `${ui.done} answered` : null,
        d.tomorrow > 0 ? `next review tomorrow: ${d.tomorrow} item${d.tomorrow === 1 ? "" : "s"}` : "nothing due tomorrow"].filter(Boolean).join(" · ")),
    empty ? h("div", { class: "row" }, btn("Back to Assessments", null, academyReviewClose, "tool outline")) : h("div", { class: "academy-review-top" },
      h("div", {}, h("h3", {}, "Where your items are"),
        h("ul", { class: "academy-review-boxes" }, d.boxes.map((b) => h("li", {}, h("b", {}, String(b.items)), h("small", {}, ACADEMY_REVIEW_GAPS[b.days] || `${b.days} days`)))),
        h("p", { class: "muted-text small" }, "Only a right answer you were sure of moves an item to a longer gap. A wrong answer brings it back tomorrow.")),
      h("div", {}, h("h3", {}, "Recognized or did it"),
        h("table", { class: "list academy-table" }, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Objective"),
          h("th", { scope: "col", class: "num" }, "Recognized"), h("th", { scope: "col", class: "num" }, "Did it"))),
        h("tbody", {}, d.objectives.map((o) => h("tr", {}, h("th", { scope: "row" }, `${o.id} ${o.text || ""}`),
          h("td", { class: "num" }, o.questions ? `${o.recognised} of ${o.questions}` : "—"),
          h("td", { class: "num" }, o.exercises ? `${o.did_it} of ${o.exercises}` : "—"))))),
        h("p", { class: "muted-text small" }, "\"Recognized\" counts questions answered right, and \"Did it\" counts exercises passed again."))),
    d.weak.length ? h("p", { class: "academy-review-notice warn" },
      `Weak: ${d.weak.map((w) => `${w.objective} ${w.text || ""}`.trim()).join("; ")}, wrong ${d.weak.length === 1 ? (d.weak[0].wrong === 2 ? "twice" : `${d.weak[0].wrong} times`) : "twice or more"} in 30 days.`,
      typeof academyPlanOpen === "function" ? h("button", { type: "button", class: "academy-link", onclick: academyPlanOpen }, "See the plan") : null) : null,
    empty ? null : h("div", { class: "row" }, btn("Back to Assessments", null, academyReviewClose, "tool outline")));
}
