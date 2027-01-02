// Academy > Home > Study plan (Preview, ACP-07 WR-757): board 9 of the program mockups. One page, not a wizard:
// the settings (to a date, 7 to 90 days or at your own pace; hours a week), how the plan is made, and the
// plan the engine made (planner.py, deterministic) with a week strip and each week's activities. The plan is
// kept on this PC (academy_plan_make / academy_plan_remove); nothing is sent anywhere.

const academyPlanUi = { open: false, length: null, target: "", hours: null, week: null, more: false, left: false, busy: false };
const ACADEMY_PLAN_LENGTHS = [["date", "To a date"], ["7", "7 days"], ["14", "14 days"], ["30", "30 days"], ["60", "60 days"],
  ["90", "90 days"], ["self_paced", "At my own pace"]];
const ACADEMY_PLAN_SHOWN = 6;

function academyPlanOpen() {
  Object.assign(academyPlanUi, { open: true, week: null, more: false, left: false });
  academyPage.tab = "home";
  academyPage.open = null;
  go("academy");
}

function academyMinutes(m) {
  const hrs = Math.floor(m / 60), min = m % 60;
  return hrs && min ? `${hrs} h ${min} min` : hrs ? `${hrs} h` : `${min} min`;
}

function academyShortDay(iso) {
  const d = new Date(`${iso}T00:00:00`);
  return { day: d.getDate(), mon: d.toLocaleString("en-GB", { month: "short" }), year: d.getFullYear() };
}

// "14–20 Dec" or "28 Dec–3 Jan"; with words ("21 to 27 Dec") for headings.
function academyRange(a, b, words = false) {
  const x = academyShortDay(a), y = academyShortDay(b);
  const sep = words ? " to " : "–";
  return x.mon === y.mon ? `${x.day}${sep}${y.day} ${y.mon}` : `${x.day} ${x.mon}${sep}${y.day} ${y.mon}`;
}

function academyPlanEnd(plan) {
  return plan.settings.target || plan.weeks[plan.weeks.length - 1].end;
}

async function renderAcademyPlan(body) {
  const view = await rpc("academy_plan", { pack_id: academyPage.pack }).catch((err) => {
    if (body.isConnected) fill(body, errorPanel(err, { label: "Couldn't load the study plan", retry: () => render() }));
    return null;
  });
  if (!view || !body.isConnected) return;
  fill(body, ...academyPlanPage(view));
  // Choosing a week redraws the page; give focus back to that week's button so the change is heard.
  if (academyPlanUi.focusWeek != null) {
    body.querySelector(`.academy-weeks button[data-week="${Number(academyPlanUi.focusWeek)}"]`)?.focus();
    academyPlanUi.focusWeek = null;
  }
}

function academyPlanPage({ plan, passed, today }) {
  const s = plan?.settings;
  if (academyPlanUi.length == null) academyPlanUi.length = s ? (s.template || "date") : "date";
  if (academyPlanUi.hours == null) academyPlanUi.hours = s ? s.hours_per_week : 6;
  if (!academyPlanUi.target) academyPlanUi.target = s?.target || "";
  const crumb = h("nav", { class: "row academy-plan-crumb", "aria-label": "Breadcrumb" },
    h("button", { type: "button", class: "academy-link", onclick: () => { academyPlanUi.open = false; render(); } }, "Home"),
    h("span", { class: "muted-text", "aria-hidden": "true" }, "›"), h("span", { "aria-current": "page" }, "Study plan"));
  return [crumb, h("div", { class: "academy-plan-top" }, academyPlanForm(today, !!plan), academyPlanHow()),
    plan ? academyPlanWeeks(plan, new Set(passed), today) : null, h("p", { class: "muted-text small" }, ACADEMY_LOCAL)];
}

function academyPlanForm(today, hasPlan) {
  const ui = academyPlanUi;
  const err = h("p", { class: "academy-plan-err", role: "alert" });
  const date = h("input", { type: "date", id: "academy-plan-date", min: today, value: ui.target,
    oninput: (e) => { ui.target = e.target.value; } });
  const hours = h("input", { type: "number", id: "academy-plan-hours", min: "0.5", max: "80", step: "0.5", value: String(ui.hours),
    "aria-describedby": "academy-plan-hours-note", oninput: (e) => { ui.hours = e.target.value; } });
  const make = async () => {
    const n = Number(ui.hours);
    if (!(n >= 0.5 && n <= 80)) { err.textContent = "Enter 0.5 to 80 hours a week."; hours.focus(); return; }
    if (ui.length === "date" && !(ui.target > today)) { err.textContent = "Choose a date after today."; date.focus(); return; }
    err.textContent = "";
    const params = { pack_id: academyPage.pack, hours_per_week: n,
      ...(ui.length === "date" ? { exam_date: ui.target } : { template: ui.length }) };
    ui.busy = true;
    const out = await attempt(() => rpc("academy_plan_make", params), "Could not make the plan");
    ui.busy = false;
    if (out) { Object.assign(ui, { week: null, more: false, left: false }); toast("Study plan saved on this PC"); render(); }
  };
  return h("section", { class: "card pad academy-plan-form", "aria-labelledby": "academy-plan-make" },
    h("h2", { id: "academy-plan-make" }, hasPlan ? "Change the study plan" : "Make a study plan"),
    h("p", { class: "muted-text small" }, "From your evidence on this PC. You can change it any time. Nothing is sent anywhere."),
    h("div", { class: "academy-plan-field" }, h("span", { class: "academy-plan-label", id: "academy-plan-len" }, "How long"),
      h("div", { class: "academy-seg", role: "group", "aria-labelledby": "academy-plan-len" }, ACADEMY_PLAN_LENGTHS.map(([id, label]) =>
        h("button", { type: "button", "aria-pressed": ui.length === id ? "true" : "false", onclick: () => { ui.length = id; render(); } }, label)))),
    ui.length === "date" ? h("label", { class: "academy-plan-field", for: "academy-plan-date" },
      h("span", { class: "academy-plan-label" }, "Exam or target date"), date) : null,
    h("label", { class: "academy-plan-field", for: "academy-plan-hours" }, h("span", { class: "academy-plan-label" }, "Hours a week"), hours,
      h("small", { class: "muted-text", id: "academy-plan-hours-note" }, "15% of it is kept for review.")),
    err,
    h("div", { class: "row" }, btn(hasPlan ? "Plan again" : "Make the plan", null, make, "tool primary", ui.busy ? { disabled: "" } : {}),
      btn("Cancel", null, () => { academyPlanUi.open = false; render(); }, "tool outline")));
}

function academyPlanHow() {
  return h("section", { class: "card pad", "aria-labelledby": "academy-plan-how" },
    h("h2", { id: "academy-plan-how" }, "How the plan is made"),
    h("ul", { class: "academy-plan-rules small" },
      h("li", {}, "Objectives you've already shown are left out, and so are exercises you've passed."),
      h("li", {}, "Heavier domains and weaker objectives come first."),
      h("li", {}, "Each week mixes topics. Guided comes before challenge, and prerequisites come first."),
      h("li", {}, "The last week ends with a practice exam when it fits.")),
    h("p", { class: "academy-note" }, "A suggested plan from your evidence. It changes as you work, and it is not a prediction of passing the exam."));
}

function academyPlanWeeks(plan, passed, today) {
  const ui = academyPlanUi;
  if (ui.week == null) ui.week = (plan.weeks.find((w) => w.start <= today && today <= w.end) || plan.weeks[0]).week;
  const wk = plan.weeks.find((w) => w.week === ui.week) || plan.weeks[0];
  const end = academyPlanEnd(plan);
  const start = academyShortDay(plan.settings.made), last = academyShortDay(end);
  const title = `Your plan: ${start.day} ${start.mon} to ${last.day} ${last.mon}${start.year !== last.year ? ` ${last.year}` : ""}`;
  const leftMin = plan.unplanned.reduce((t, u) => t + u.minutes, 0);
  const hrs = plan.settings.hours_per_week;
  let status;
  if (plan.fits) {
    const acts = plan.weeks.reduce((t, w) => t + w.items.filter((i) => i.kind === "exercise").length, 0);
    const exam = plan.weeks.some((w) => w.items.some((i) => i.kind === "practice_exam"));
    status = h("p", { class: "academy-notice ok", role: "status" }, `Everything fits, with ${acts} activities${exam ? " and a practice exam in the last week" : ""}.`);
  } else {
    const n = plan.unplanned.length;
    const day = academyShortDay(end);
    status = h("div", { class: "academy-notice warn", role: "status" },
      h("span", {}, `At ${hrs} h a week, ${n} ${n === 1 ? "activity" : "activities"} (about ${academyMinutes(leftMin)}) don't fit before ${day.day} ${day.mon}.` +
        (plan.hours_per_week_to_fit ? ` About ${plan.hours_per_week_to_fit} h a week would fit everything.`
          : plan.self_paced ? "" : " More hours a week wouldn't fit it all, so choose a later date.")),
      h("span", { class: "row academy-notice-actions" },
        plan.hours_per_week_to_fit ? btn(`Use ${plan.hours_per_week_to_fit} h`, null, async () => {
          const out = await attempt(() => rpc("academy_plan_make", { pack_id: academyPage.pack, hours_per_week: plan.hours_per_week_to_fit,
            ...(plan.settings.target ? { exam_date: plan.settings.target } : { template: plan.settings.template }) }), "Could not make the plan");
          if (out) { Object.assign(ui, { hours: plan.hours_per_week_to_fit, week: null }); render(); }
        }, "tool outline") : null,
        btn("See what doesn't fit", null, () => { ui.left = !ui.left; render(); }, "tool outline", { "aria-expanded": ui.left ? "true" : "false" })));
  }
  const strip = h("div", { class: "academy-weeks", role: "group", "aria-label": "Weeks" }, plan.weeks.map((w) => {
    const used = w.items.reduce((t, i) => t + i.minutes, 0);
    const exam = w.items.some((i) => i.kind === "practice_exam");
    return h("button", { type: "button", "aria-pressed": w.week === wk.week ? "true" : "false", "data-week": String(w.week),
      onclick: () => { Object.assign(ui, { week: w.week, more: false, focusWeek: w.week }); render(); } },
    `Week ${w.week}`, h("small", {}, [academyRange(w.start, w.end), used ? academyMinutes(used) : null, exam ? "exam" : null].filter(Boolean).join(" · ")));
  }));
  const study = wk.items.reduce((t, i) => t + i.minutes, 0);
  const items = ui.more ? wk.items : wk.items.slice(0, ACADEMY_PLAN_SHOWN);
  const list = wk.items.length ? h("ol", { class: "academy-plan-items" }, items.map((i) => academyPlanItem(i, passed)))
    : h("p", { class: "muted-text" }, "Nothing planned this week.");
  const more = wk.items.length - ACADEMY_PLAN_SHOWN;
  return h("section", { class: "card pad academy-plan", "aria-labelledby": "academy-plan-title" },
    h("h2", { id: "academy-plan-title" }, title), status,
    ui.left && !plan.fits ? h("div", { class: "academy-plan-left" }, h("h3", {}, "What doesn't fit"),
      h("ol", { class: "academy-plan-items" }, plan.unplanned.map((u) => academyPlanItem(u, passed, u.reason === "longer_than_a_week" ? "longer than a week" : null)))) : null,
    strip,
    h("h3", { class: "academy-plan-week" }, `Week ${wk.week} · ${academyRange(wk.start, wk.end, true)} · ${academyMinutes(study)} of study, ${academyMinutes(wk.review_minutes)} of review`),
    list,
    h("div", { class: "row academy-plan-links" },
      more > 0 ? h("button", { type: "button", class: "academy-link", "aria-expanded": ui.more ? "true" : "false",
        onclick: () => { ui.more = !ui.more; render(); } }, ui.more ? "Show fewer" : `Show ${more} more`) : null,
      h("button", { type: "button", class: "academy-link", onclick: async () => {
        const out = await attempt(() => rpc("academy_plan_make", { pack_id: academyPage.pack, hours_per_week: plan.settings.hours_per_week,
          ...(plan.settings.target && plan.settings.target > today ? { exam_date: plan.settings.target } : { template: plan.settings.template || "self_paced" }) }), "Could not plan again");
        if (out) { Object.assign(ui, { week: null, more: false }); toast("Planned again from today"); render(); }
      } }, "Plan again from today"),
      h("button", { type: "button", class: "academy-link", onclick: async () => {
        if (!(await confirmDialog("Remove the study plan?", "This removes the plan from this PC. Your evidence, exercises and readiness stay as they are.", "Remove plan", { danger: true }))) return;
        const out = await attempt(() => rpc("academy_plan_remove", { pack_id: academyPage.pack }), "Could not remove the plan");
        if (out) { Object.assign(academyPlanUi, { week: null, length: null, hours: null, target: "" }); render(); }
      } }, "Remove the plan")),
    h("p", { class: "muted-text small" }, plan.note));
}

function academyPlanItem(i, passed, why = null) {
  if (i.kind === "practice_exam") {
    return h("li", {}, h("span", { class: "academy-plan-check", "aria-hidden": "true" }),
      h("span", { class: "academy-plan-t" }, "Practice exam ", h("span", { class: "muted-text small" }, "· in Assessments")),
      h("span", { class: "small" }, academyMinutes(i.minutes)));
  }
  const done = passed.has(i.exercise);
  return h("li", { class: done ? "done" : null },
    h("span", { class: "academy-plan-check", "aria-hidden": "true" }, done ? "✓" : ""),
    h("span", { class: "academy-plan-t" }, h("a", { href: "#", onclick: (e) => { e.preventDefault(); academyPlanUi.open = false; academyOpen(i.exercise); } },
      `${i.exercise} ${i.title}`),
    h("span", { class: "muted-text small" }, ` · ${i.objective} · ${ACADEMY_MODES[i.mode] || i.mode}${why ? ` · ${why}` : ""}`),
    done ? h("span", { class: "sr-only" }, " (passed)") : null),
    h("span", { class: "row academy-plan-meta" }, i.class ? academyPill(i.class) : null, h("span", { class: "small" }, academyMinutes(i.minutes))));
}
