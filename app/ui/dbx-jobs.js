// Workspaces > Databricks > Jobs (Preview, DBX-003), from approved mockup ux/dbx-compute-jobs/mockup.html,
// screens 2a to 2i: make a Databricks job from a Jobs API 2.2 spec. Validate checks the spec on this PC
// and shows what Create would send (databricks_job_validate, nothing is sent). Create makes the job paused,
// and Run now starts one run; each is a write, behind its own confirm here, and sent once
// (databricks_job_create, databricks_job_run in engines/databricks_job_authoring.py). When Databricks
// didn't answer, the write may have happened, so it isn't sent again: the view says to check first and
// offers the check (databricks_jobs_named, a read). It shares the Workspace picker with Catalog and Compute.

// stage: spec | created | started | unsure (a create with no answer) | found (the check's answer)
const jobState = { who: "", spec: "", check: null, stage: "spec", error: null, job: null, run: null, found: null,
  token: "", busy: "", body: null, seq: 0 };
const JOB_FILE_MAX = 4_000_000;   // bytes; the engine's own cap on a spec (databricks_job_authoring.MAX_BODY)

function jobReset(extra = {}) {
  Object.assign(jobState, { check: null, stage: "spec", error: null, job: null, run: null, found: null, token: "", busy: "", ...extra });
}

async function renderDatabricksJobs() {
  const body = h("div", { class: "uc-catalog jobs" }, loading("Reading Databricks connections…"));
  setView(h("div", { class: "page" }, h("h1", {}, "Workspaces"), workspacesTabs("databricks_sync"), body));
  jobState.body = body;
  const data = await rpc("engine_connections").catch(() => ({ connections: [] }));
  ucState.conns = (data.connections || []).filter((c) => c.host);
  if (state.view !== "databricks_jobs" || jobState.body !== body) return;
  ucUse(ucState.conns.some((c) => c.key === ucState.connection) ? ucState.connection : ucState.conns[0]?.key || "");
  // A job made in one workspace isn't the next one's: a change of workspace or sign-in starts over, keeping the spec.
  if (jobState.who !== ucState.who) jobReset({ who: ucState.who });
  jobDraw();
}

function jobDraw() {
  const body = jobState.body;
  if (body?.isConnected) keepFocus(body, () => jobDrawNow(body));
}

// After a call's answer is drawn: its status is said to screen readers (the status box is drawn with its
// text already in it, so no live change would be heard), and when the card changed (spec to created,
// created to started, a create with no answer, the check's answer) focus goes to the new card's heading,
// since the button that started the call is gone.
function jobSettled(stageBefore) {
  const body = jobState.body;
  if (!body?.isConnected) return;
  const status = body.querySelector(".uc-status");
  if (status) {
    const [pill, ...rest] = status.children;
    announce([pill?.textContent, ...rest.map((el) => el.textContent)].filter(Boolean).join(". "));
  }
  if (jobState.stage !== stageBefore) {
    const head = body.querySelector("h2");
    if (head) { head.setAttribute("tabindex", "-1"); head.focus(); }
  }
}

const jobHost = () => (ucState.conns || []).find((c) => c.key === ucState.connection)?.host || "";
const jobName = () => jobState.check?.name || jobState.job?.name || "the job";

// One call at a time. Its answer is kept only while it is still the latest call for this workspace.
async function jobCall(busy, method, params) {
  const seq = ++jobState.seq, who = ucState.who;
  jobState.busy = busy;
  jobDraw();
  const out = await rpc(method, { connection: ucState.connection, ...params })
    .catch((err) => ({ ok: false, error: friendlyError(err).text, maybe_done: false }));
  if (seq !== jobState.seq || who !== ucState.who) return null;
  jobState.busy = "";
  return out;
}

async function jobValidate() {
  if (jobState.busy) return;
  if (!jobState.spec.trim()) { Object.assign(jobState, { check: null, error: { text: "Paste a job spec first, or open a .json file." } }); jobDraw(); return; }
  const out = await jobCall("validate", "databricks_job_validate", { spec: jobState.spec });
  if (!out) return;
  Object.assign(jobState, { check: out, error: null });
  jobDraw();
  jobSettled(jobState.stage);
}

function jobConfirm(title, lead, small, okLabel) {
  return confirmDialog(title, lead, okLabel, { after: small });
}

async function jobCreate() {
  const check = jobState.check;
  if (jobState.busy || !check?.ok) return;
  const host = ucHostShort(jobHost());
  const ok = await jobConfirm(check.scheduled ? `Create ${check.name}, paused?` : `Create ${check.name}?`,
    `KratosForge will create ${check.name} in the workspace ${host}${check.scheduled ? ", paused" : ""}. Creating it doesn't run it and bills nothing.`,
    "This confirm is good for one create in the next 2 minutes.", "Create job");
  if (!ok) return;
  const before = jobState.stage;
  const out = await jobCall("create", "databricks_job_create", { spec: jobState.spec, confirmed: true });
  if (!out) return;
  if (out.ok) jobReset({ stage: "created", job: { ...out, schedule: jobSchedule() } });
  else if (out.maybe_done) Object.assign(jobState, { stage: "unsure", error: out });
  else Object.assign(jobState, { error: out });
  jobDraw();
  jobSettled(before);
}

async function jobRun() {
  const job = jobState.job;
  if (jobState.busy || !job) return;
  const again = !!jobState.token;
  const host = ucHostShort(jobHost());
  const ok = await jobConfirm(`Start a run of ${job.name} now?`,
    `KratosForge will start one run of ${job.name} in the workspace ${host} now. It runs on the compute the job names and bills DBUs while it runs.`,
    `${again ? "It's sent with the same run token as before, so if the last one started, this one can't start a second run." : "Starting it again with the same run token can't start a second run."} This confirm is good for one run in the next 2 minutes.`,
    "Start run");
  if (!ok) return;
  const before = jobState.stage;
  const out = await jobCall("run", "databricks_job_run", { job_id: job.job_id, confirmed: true, idempotency_token: jobState.token });
  if (!out) return;
  if (out.ok) Object.assign(jobState, { stage: "started", run: out, token: "", error: null });
  else Object.assign(jobState, { error: out, token: out.maybe_done ? out.idempotency_token || jobState.token : "" });
  jobDraw();
  jobSettled(before);
}

async function jobCheck() {
  if (jobState.busy) return;
  const before = jobState.stage;
  const out = await jobCall("check", "databricks_jobs_named", { name: jobName() });
  if (!out) return;
  if (out.ok) Object.assign(jobState, { stage: "found", found: out.jobs || [] });
  else Object.assign(jobState, { error: { ...jobState.error, check: out.error } });
  jobDraw();
  jobSettled(before);
}

// What the job's spec says starts it, as the Created card shows it: always paused here.
function jobSchedule() {
  const b = jobState.check?.body || {};
  if (b.schedule) return `${b.schedule.quartz_cron_expression} (${b.schedule.timezone_id}), paused`;
  if (b.trigger) return "A trigger, paused";
  if (b.continuous) return "Continuous, paused";
  return "";
}

function jobOpenFile(input) {
  const f = input.files?.[0];
  if (!f) return;
  if (f.size > JOB_FILE_MAX) { jobState.error = { text: "The file is larger than any job spec Databricks takes. Open the job's spec file instead." }; jobDraw(); return; }
  f.text().then((text) => { jobReset({ spec: text }); jobDraw(); });
}

function jobSteps(done) {
  const names = ["Validate on this PC", "Create, paused", "Run now"];
  const parts = [];
  names.forEach((name, i) => {
    if (i) parts.push(h("span", { "aria-hidden": "true" }, "›"));
    parts.push(i < done ? h("span", { class: "done" }, `✓ ${name}`) : i === done ? h("b", {}, `${i + 1}. ${name}`) : h("span", {}, `${i + 1}. ${name}`));
  });
  // A plain p can't take a name, so the step number is sr-only text.
  return h("p", { class: "job-steps" }, h("span", { class: "sr-only" }, `Step ${Math.min(done + 1, 3)} of 3: `), parts);
}

const jobBtn = (label, busyAs, onclick, cls, attrs = {}) => btn(jobState.busy === busyAs ? `${label.replace(/…$/, "")}…` : label, null,
  onclick, cls, { "aria-disabled": jobState.busy ? "true" : null, ...attrs });

function jobDrawNow(body) {
  const conns = ucState.conns || [];
  const head = h("div", { class: "row wrap uc-head" }, dbxViews("databricks_jobs"),
    conns.length ? h("label", { class: "uc-inline" }, h("b", {}, "Workspace"), h("select", { "aria-label": "Workspace",
      onchange: (e) => { ucUse(e.target.value); jobReset({ who: ucState.who }); jobState.seq++; jobDraw(); } },
    conns.map((c) => h("option", { value: c.key, selected: c.key === ucState.connection }, `${ucConnName(c)} (${ucHostShort(c.host)})`)))) : null);
  if (!conns.length) {
    body.replaceChildren(head, h("section", { class: "card pad uc-detail" },
      ucStatus("neu", "Not set up", "There's no Databricks workspace connection on this PC yet. Add one in Settings > Connections."),
      h("div", { class: "uc-btns" }, btn("Open Connections", null, () => { state.settingsTab = "connections"; go("settings"); }, "tool primary"))));
    return;
  }
  const banner = h("div", { class: "uc-banner", role: "note" }, h("span", { class: "pill-s info" }, "Workspace"),
    h("span", {}, "Jobs are made in the Databricks workspace, not on this PC. Every job is created paused, and each write asks you first."));
  const card = jobState.stage === "spec" ? jobSpecCard() : jobState.stage === "unsure" || jobState.stage === "found" ? jobUnsureCard() : jobMadeCard();
  body.replaceChildren(head, banner, card);
}

function jobSpecCard() {
  const check = jobState.check;
  const file = h("input", { type: "file", accept: ".json,application/json", hidden: true, "aria-label": "Job spec file", onchange: (e) => jobOpenFile(e.target) });
  const area = h("textarea", { class: "job-spec mono", spellcheck: "false", "aria-label": "Jobs API 2.2 spec",
    "aria-describedby": "job-spec-hint", "data-fkey": "spec",
    oninput: (e) => { jobState.spec = e.target.value; if (jobState.check || jobState.error) { jobState.check = null; jobState.error = null; jobDraw(); } } });
  area.value = jobState.spec;
  const valid = !!check?.ok;
  const after = [];
  if (jobState.error) after.push(jobErrorBox(jobState.error));
  else if (check && !check.ok) {
    const n = (check.problems || []).length;
    after.push(ucStatus("fail", n === 1 ? "1 problem" : `${n} problems`, "Fix the spec and validate it again. Nothing was sent."),
      h("ul", { class: "job-probs small" }, (check.problems || []).map((p) => h("li", {}, p))));
  } else if (valid) {
    const tasks = `${check.tasks} task${check.tasks === 1 ? "" : "s"}${check.scheduled ? ", with a schedule" : ""}.`;
    after.push(ucStatus("pass", "Valid", `${tasks} ${check.note}`),
      h("h3", {}, "What Create sends"),
      h("div", { class: "job-ev" }, h("div", { class: "small muted-text" },
        `${check.method} ${check.path} on ${ucHostShort(jobHost())}${check.scheduled ? " · schedule set to PAUSED" : ""}`),
      h("pre", { class: "mono", tabindex: "0", "aria-label": "The request Create sends" }, JSON.stringify(check.body, null, 2))));
  }
  return h("section", { class: "card pad uc-detail", "aria-label": "New job from a spec" },
    h("div", { class: "row wrap" }, h("h2", { class: "grow" }, "New job from a spec"),
      btn("Open a .json file…", null, () => file.click(), "tool outline small"), file),
    jobSteps(valid ? 1 : 0),
    h("label", { class: "job-field" }, h("b", {}, "Jobs API 2.2 spec"),
      h("span", { id: "job-spec-hint", class: "small muted-text" }, "Paste the JSON that jobs/create takes. Fields this version doesn't send are refused by name."), area),
    h("div", { class: "uc-btns" },
      jobBtn(valid ? "Validate again" : "Validate", "validate", () => jobValidate(), valid ? "tool outline" : "tool primary", { "data-fkey": "validate" }),
      valid ? jobBtn("Create job…", "create", () => jobCreate(), "tool primary", { "data-fkey": "create" })
        : btn("Create job…", null, null, "tool outline", { disabled: true, title: "Validate the spec first" })),
    after);
}

// An answer that isn't a result: Databricks' refusal in the engine's words, or a problem in the spec.
function jobErrorBox(err) {
  const probs = err.problems?.length > 1 ? h("ul", { class: "job-probs small" }, err.problems.map((p) => h("li", {}, p))) : null;
  return [ucStatus(err.maybe_done ? "wrn" : "fail", err.maybe_done ? "Check first" : err.status === 403 ? "No access" : "Not sent", err.error || err.text), probs];
}

function jobHead(job) {
  const host = jobHost();
  return h("div", { class: "row wrap" }, h("h2", { class: "grow" }, job.name),
    job.paused ? h("span", { class: "pill-s neu" }, "Paused") : null,
    btn("Copy job ID", null, () => copyText(job.job_id, "Job ID"), "tool outline small"),
    host ? btn("Open in Databricks", null, () => openLink(`${host.replace(/\/$/, "")}/jobs/${job.job_id}`), "tool outline small") : null);
}

function jobMadeCard() {
  const job = jobState.job;
  const started = jobState.stage === "started";
  const kv = [["Job ID", job.job_id, "mono"], ["Workspace", ucHostShort(job.host || jobHost()), "mono"], ["Schedule", job.schedule]];
  const status = started
    ? ucStatus("pass", "Run started", `Run ${jobState.run.run_id} started. Follow it in Monitor > Databricks.`)
    : jobState.error ? jobErrorBox(jobState.error) : ucStatus("info", "Created", job.note);
  const monitor = () => { dbxMon.connection = ucState.connection; monitorPage.panel = "databricks"; go("monitor"); };
  const runLabel = jobState.token ? "Start again with the same token…" : "Run now…";
  return h("section", { class: "card pad uc-detail", "aria-label": `Job ${job.name}` },
    jobHead(job), jobSteps(started ? 3 : 2),
    started ? null : h("dl", { class: "uc-kv" }, kv.filter(([, v]) => v).map(([k, v, cls]) => [h("dt", {}, k), h("dd", { class: cls || null }, v)])),
    status,
    h("div", { class: "uc-btns" }, started || jobState.error?.maybe_done ? btn("Open in Monitor", null, monitor, started ? "tool primary" : "tool outline") : null,
      btn("New job", null, () => { jobReset(); jobDraw(); }, "tool outline", { "data-fkey": "new" }),
      started ? null : jobBtn(runLabel, "run", () => jobRun(), "tool primary", { "data-fkey": "run" })));
}

function jobWhen(ms) {
  const d = new Date(Number(ms));
  if (!ms || Number.isNaN(d.getTime())) return "";
  const today = new Date().toDateString() === d.toDateString();
  return today ? `Today ${timeText(d)}` : dateTimeText(d);
}

function jobUnsureCard() {
  const name = jobName();
  const host = jobHost();
  const found = jobState.found;
  const parts = [];
  if (jobState.stage === "unsure") {
    parts.push(jobErrorBox(jobState.error));
    if (jobState.error?.check) parts.push(h("p", { class: "small uc-error" }, jobState.error.check));
    parts.push(h("div", { class: "uc-btns" },
      jobBtn(`Check for ${name}`, "check", () => jobCheck(), "tool primary", { "data-fkey": "check" }),
      host ? btn("Open Jobs in Databricks", null, () => openLink(`${host.replace(/\/$/, "")}/jobs`), "tool outline") : null));
  } else if (!found.length) {
    parts.push(ucStatus("info", "Not found", `The workspace has no job called ${name}, so it wasn't created. You can create it again.`),
      h("div", { class: "uc-btns" }, btn("Back to the spec", null, () => { jobState.stage = "spec"; jobState.error = null; jobDraw(); }, "tool primary")));
  } else {
    const newest = [...found].sort((a, b) => Number(b.created) - Number(a.created));
    const when = jobWhen(newest[0].created);
    parts.push(ucStatus("info", "Found", found.length === 1
      ? `The workspace has 1 job called ${name}${when ? `, created ${when.startsWith("Today") ? `at ${when.slice(6)}` : when}` : ""}. It's most likely the one you just created, so don't create it again.`
      : `The workspace has ${found.length} jobs called ${name}. The newest is most likely the one you just created, so don't create it again.`),
    h("div", { class: "table-wrap" }, h("table", { class: "list" },
      h("thead", {}, h("tr", {}, h("th", {}, "Job ID"), h("th", {}, "Name"), h("th", {}, "Created"), h("th", {}, h("span", { class: "sr-only" }, "Action")))),
      h("tbody", {}, newest.map((j) => h("tr", {}, h("td", { class: "mono" }, j.job_id), h("td", {}, j.name), h("td", {}, jobWhen(j.created) || "·"),
        h("td", {}, btn("Use this job", null, () => {
          jobReset({ stage: "created", job: { ok: true, host, job_id: j.job_id, name: j.name, paused: !!jobState.check?.scheduled,
            note: jobState.check?.scheduled ? jobState.check.note : "The job was created. It runs only when started.", schedule: jobSchedule() } });
          jobDraw();
        }, "tool outline small", { "aria-label": `Use job ${j.job_id}`, "data-fkey": `use:${j.job_id}` }))))))));
  }
  return h("section", { class: "card pad uc-detail", "aria-label": "New job from a spec" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "New job from a spec")), jobSteps(1), parts);
}
