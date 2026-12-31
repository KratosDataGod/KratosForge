// What's running, where, and how it went: the environment picker and compute pill in the top
// bar, the activity tray behind the bell, plain-language errors, and the small helpers every
// page uses to show a run the same way. Loaded before app.js; everything here runs after startup.

// ---------- times ----------

// Dates and times, the same on every page (#956), in the person's own Windows format. Each takes
// an ISO string, a Date or milliseconds (callers turn epoch seconds into milliseconds), and gives
// opts.empty ("" unless the page names a word such as "never") for a missing or unreadable value,
// never "Invalid Date". opts.seconds adds seconds; opts.weekday adds the day of the week; opts.utc reads a
// plain day ("2026-10-28") as it is.
function readDate(at) {
  if (at === null || at === undefined || at === "") return null;
  const d = at instanceof Date ? at : new Date(at);
  return Number.isNaN(d.getTime()) ? null : d;
}

function dateText(at, opts = {}) {
  const d = readDate(at);
  if (!d) return opts.empty ?? "";
  const zone = opts.utc ? { timeZone: "UTC" } : {};
  return opts.weekday ? d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric", ...zone })
    : d.toLocaleDateString(undefined, { dateStyle: "medium", ...zone });
}

function timeText(at, opts = {}) {
  const d = readDate(at);
  return d ? d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", ...(opts.seconds ? { second: "2-digit" } : {}) }) : (opts.empty ?? "");
}

function dateTimeText(at, opts = {}) {
  const d = readDate(at);
  return d ? d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: opts.seconds ? "medium" : "short" }) : (opts.empty ?? "");
}

// How long ago, then the date once it's two days back.
function relTime(at) {
  const t = readDate(at);
  if (!t) return "";
  const s = Math.round((Date.now() - t.getTime()) / 1000);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  if (s < 172800) return "yesterday";
  return dateText(t);
}

// A relative time with the exact time on hover.
function when(iso) {
  return h("span", { title: dateTimeText(iso, { seconds: true }) }, relTime(iso));
}

// Fabric's job times (endTimeUtc and the like) often carry no zone; they are UTC, and Date reads
// a time with no zone as local. Only for Fabric's times: this PC's own times keep their reading.
const fabricUtc = (iso) => (iso && !/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? `${iso}Z` : iso);

// Seconds a Fabric run started from this app took, or "" while it hasn't ended. Fabric's own start
// when it gave one (ours is this PC's clock, in whole seconds, after the request), and never below 0.
function fabricRunSeconds(r) {
  if (!r.finished_at) return "";
  const took = (new Date(fabricUtc(r.finished_at)) - new Date(fabricUtc(r.fabric_started_at || r.started_at))) / 1000;
  return Number.isFinite(took) ? Math.max(0, took) : "";
}

function took(seconds) {
  if (seconds === null || seconds === undefined || seconds === "") return "";
  const s = Number(seconds);
  if (s > 0 && s < 0.05) return "<0.1s";  // measured, just too short to round to a tenth: never "0s"
  if (s < 10) return `${Math.round(s * 10) / 10}s`;
  if (s < 60) return `${Math.round(s)}s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}m ${Math.round(s % 60)}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

// What a metadata run's status means in one line: the reason when it didn't succeed.
function runReason(r) {
  if (r.status === "ok") return "";
  return r.message || (r.status === "needs_decision" ? "Waiting for your choice" : "");
}

// ---------- plain-language errors ----------

// Sidecar errors arrive as "ExceptionName: message". Known causes become a sentence; the raw
// text stays available under Details.
function friendlyError(err) {
  // The engine's error classes that write for people, with a next step (WR-537, see the pass-through below).
  const PEOPLE_ERRORS = "ValueError|LookupError|KeyError|RuntimeError|PermissionError|PlatformError|NotSetUp|NoMetadataProject|KernelGone|FileNotFoundError|GateError|GitError|Conflict|NotInInventory|Refused|FabricError|OneLakeBadReply|FileTooBig|DatabricksError|DatabricksAuthError|TokenRefused|SnowflakeError|Unsupported|SessionClosed|SignInRequired|LeaseBusy|ProdConfirmNeeded|RemoteNotAuthorized|FrameGone|BackupError|SyncError|BundleError|CliError|ProviderError|SpendLimitError|CredentialError|WriteFailed|RerunNeeded|FileProblem";
  const raw = String((err && typeof err === "object" ? err.message : err) || "").trim();  // new Error("") has no reason, not "Error"
  // fabric_api._error writes "POST /workspaces/x/items failed with 409 Code: Fabric's message. Next step.
  // Request id R." The request line is for support, so it goes under Details, and the next step comes
  // first: "Next step. Fabric said: Fabric's message. Request ID R." The next step is found by how
  // fabric_api's hints begin (_HINTS, _NEXT_STEP, _UNSURE; ui.test.cjs keeps the two in step). Anything
  // else, such as a request with no next step, is left as it is (null).
  const FABRIC_HINT_STARTS = ["Your account doesn't have permission", "Pick a name", "Fabric is limiting requests",
    "Fabric had a problem on its side", "Fabric didn't accept your sign-in", "Correct what Fabric's message names",
    "Refresh the list", "Refresh, then try again", "Check Fabric's message", "Fabric may or may not have done it"];
  function fabricRequestError(message) {
    const m = /^(?:GET|POST|PUT|PATCH|DELETE|HEAD) \S+ failed with \d{3}(?: [A-Za-z][\w.]*)?: ([\s\S]*?)(?: (Request id [A-Za-z0-9-]+\.))?$/.exec(message);
    if (!m) return null;
    const rest = m[1].replace(/\.$/, "");
    let at = -1;
    for (const start of FABRIC_HINT_STARTS) {
      for (let i = rest.indexOf(start); i >= 0; i = rest.indexOf(start, i + 1)) {
        if ((i === 0 || rest.slice(i - 2, i) === ". ") && i > at) at = i;
      }
    }
    if (at < 0) return null;
    const said = rest.slice(0, Math.max(0, at - 2)).trim();
    return `${rest.slice(at)}.${said ? ` Fabric said: ${said}.` : ""}${m[2] ? ` ${m[2].replace(/^Request id/, "Request ID")}` : ""}`;
  }
  // Errors about files and folders on this PC, and the engine's own time limits ("TimeoutError: The
  // query ran longer than..."): Python's exception name dropped, "[Errno 2] No such file or
  // directory: 'x'" said in words, the raw text kept under Details.
  function localError(raw) {
    const m = /^(FileNotFoundError|FileExistsError|IsADirectoryError|NotADirectoryError|PermissionError|TimeoutError): ([\s\S]*)$/.exec(raw);
    if (!m) return null;
    const [, name, message] = m;
    const os = /^\[(?:Errno|WinError) \d+\] [^:]*(?::\s*'?(.*?)'?)?$/.exec(message.trim());
    if (!os) return { text: message.replace(/^'(.*)'$/, "$1") || "The app couldn't use a file on this PC.", details: raw };
    if (name === "TimeoutError") return null;  // "[Errno 110] Connection timed out" is the network: the patterns below say so
    const at = os[1] ? ` ${os[1].replace(/\\\\/g, "\\")}` : "";  // Python's repr doubles Windows backslashes
    const text = {
      FileNotFoundError: `There is no file or folder at${at || " that path"} on this PC. Check the path, or pick the file again.`,
      FileExistsError: `Something already exists at${at || " that path"} on this PC. Pick another name or folder.`,
      IsADirectoryError: `${at ? at.trim() : "That path"} is a folder, and a file was expected. Pick a file.`,
      NotADirectoryError: `Part of${at || " that path"} is a file, and a folder was expected. Check the path.`,
      PermissionError: `This PC didn't allow access to${at || " that file or folder"}. Close any program that has it open, or pick a folder you can write to.`,
    }[name];
    return { text, details: raw };
  }
  // Order matters (PR-UX-02): the engine's own hung, stopped and blocked messages first, then errors about
  // files on this PC (localError, above), and only then Fabric's HTTP patterns, so a missing local
  // file is never "Fabric couldn't find that item" and a local time limit is never "Couldn't reach Fabric".
  const engine = [
    [/^The engine stopped answering/, "The local engine stopped answering, so the app restarted it. Notebook variables were cleared, so run the notebook's cells again. The details below name the request that hung."],
    [/^The engine keeps stopping as it starts/, "The local engine keeps stopping as it starts, so KratosForge has stopped starting it for a few minutes. Your files and settings are untouched. The details below say when it tries again and which files to send IT."],
    // The app ended the engine itself (Stop, or the hand-over to an update), and its log's last line says so: not a
    // crash. The log runs on across engines, so an older engine's line further up doesn't count.
    [/^The Python sidecar stopped[\s\S]*KratosForge ended it \(Stop or an update\)\.(\nFull log:[^\n]*)?$/, "KratosForge stopped the local engine on purpose (Stop was pressed, or it restarted to install an update), so this didn't finish. Nothing was half-written: a table being written keeps its last version. Run it again."],
    // Rust aborts the whole engine when an allocation fails (Polars, delta-rs), and its log says so.
    [/^The Python sidecar stopped[\s\S]*(memory allocation of \d+ bytes failed|running out of memory)/, "This PC ran out of memory, so the local engine stopped. Nothing was half-written: a table being written keeps its last version. Close other apps, or read less at once, then run it again. The engine restarts on your next action."],
    [/^The Python sidecar stopped/, "The local engine stopped while doing this. It restarts on your next action; if it keeps stopping, the details below show why."],
    [/Application Control policy|WinError 4551/i, "Windows blocked part of the local engine (Smart App Control or an App Control policy). Restart KratosForge to see which files and what to do."],
  ];
  const known = [
    // Conditional Access, by what it asked for (docs/troubleshooting.md). Windows sign-in not starting comes first: then the device was never shown.
    [/Windows sign-in didn't start, so this sign-in used the browser/, "Windows sign-in didn't start, so KratosForge signed in through the browser, and your organization's sign-in rules (Conditional Access) need Windows to show that this PC is managed. Restart KratosForge and sign in again; if it repeats, the details below help IT."],
    [/AADSTS53000\b|AADSTS530003\b/, "Your organization's sign-in rules (Conditional Access) only allow a PC it manages and finds compliant, and this one isn't. Use a managed PC, or ask IT to check this one; docs/permissions.md says what they can allow."],
    [/AADSTS53001\b/, "Your organization's sign-in rules (Conditional Access) only allow a PC joined to its domain, and this one isn't. Use a joined PC, or ask IT."],
    [/AADSTS53002\b/, "Your organization's sign-in rules (Conditional Access) only allow approved apps, and KratosForge's sign-in (Microsoft's Fabric CLI app) isn't one. Ask IT; docs/permissions.md says what they can allow."],
    [/AADSTS53004\b/, "Your organization needs you to set up multi-factor authentication before you sign in. Set it up at https://aka.ms/mfasetup, then sign in again."],
    [/AADSTS53003\b|AADSTS530032\b|ConditionalAccess/i, "Your organization's sign-in rules (Conditional Access) blocked this sign-in, for example from this location or network, or for Microsoft's developer tools. Ask IT and quote the code in the details below; docs/permissions.md says what they can allow."],
    [/AADSTS700016|AADSTS90094|AADSTS90008|admin_consent|needs? admin approval/i, "Your organization hasn't allowed this sign-in yet. Ask a Microsoft Entra admin; docs/permissions.md says what they can do."],
    [/Capacity\.Read\.All|list_?capacities/i, "Your sign-in can't list capacities, so pick the workspace's capacity in Fabric instead. docs/permissions.md explains why and what IT can change."],
    [/InsufficientScopes|AADSTS65001|consent_required/i, "Your sign-in doesn't carry the permission this feature needs. docs/permissions.md lists each feature's permission and what IT can change."],
    [/AADSTS50076|AADSTS50079|AADSTS50074|AADSTS50072/, "Your organization needs an extra sign-in step (multi-factor authentication). Sign in again and finish the step in the Microsoft window."],
    [/AADSTS50020|AADSTS50034|AADSTS90072/, "That account doesn't belong to your organization's Fabric tenant. Sign in with your work account."],
    // WR-791: the engine names the feature when Microsoft's app isn't allowed its service's token
    [/AADSTS65002: Your organization's own sign-in app is needed for warehouse queries/i, "Warehouse queries need your organization's own sign-in app. Your organization doesn't let Microsoft's sign-in apps, which KratosForge uses by default, get an Azure SQL token. Everything else keeps working. An admin can register an app with Azure SQL Database user_impersonation, and docs/permissions.md shows how."],
    [/AADSTS65002: Your organization's own sign-in app is needed for warehouse Monitoring/i, "Warehouse Monitoring needs your organization's own sign-in app. Your organization doesn't let Microsoft's sign-in apps, which KratosForge uses by default, get an Azure Data Explorer token. Everything else keeps working. An admin can register an app with Azure Data Explorer user_impersonation, and docs/permissions.md shows how."],
    // #1079: Windows sign-in refused a token for one service (seen for Azure SQL and Kusto); the rest still works
    [/IncorrectConfiguration|AADSTS65002/i, "Windows sign-in wouldn't give KratosForge's built-in sign-in a token for this service (warehouse queries or warehouse Monitoring often need one). The rest of the app keeps working. docs/troubleshooting.md says what IT can check."],
    [/AADSTS50058|AADSTS50173|AADSTS700082|AADSTS70043|invalid_grant|\b401\b|Unauthorized|token.*expired/i, "Your sign-in expired. Sign in again and retry."],
    [/^SignInError: (AADSTS\d+)/, "Microsoft sign-in didn't finish. Sign in again; if it happens again, ask IT and quote the code in the details below."],
    [/^SignInError: /, "Microsoft sign-in didn't finish. Sign in again; if it happens again, the details below help IT."],
    [/AADSTS|interaction_required/i, "Your sign-in needs attention. Sign in again and retry; if it happens again, ask IT and quote the code in the details below."],
    [/\b403\b|Forbidden|InsufficientPrivileges|PrincipalTypeNotSupported/i, "You don't have permission for that in this workspace. A workspace admin can make you a Contributor or above."],
    [/\b404\b|NotFound|ItemNotFound|does not exist/i, "Fabric couldn't find that item. It may have been deleted or renamed, so refresh the list and pick it again."],
    [/\b429\b|TooManyRequests|throttl/i, "Fabric is busy and asked the app to slow down. Try again in a minute."],
    [/ConnectionError|Max retries|timed out|Timeout|NameResolution|getaddrinfo|ECONN|network/i, "Couldn't reach Fabric. Check the internet connection and try again."],
    [/DisplayName is Invalid|InvalidDisplayName/i, "Fabric doesn't accept that name. A lakehouse name can use only letters, numbers and underscores, and must start with a letter."],
    [/CapacityNotActive|capacity.*paused|CapacityLimitExceeded/i, "The workspace's Fabric capacity is paused or full. Ask a capacity admin to resume or scale it, or try again later. Work on this PC isn't affected."],
  ];
  if (/^SignInCancelled: /.test(raw)) return { text: "", details: "", cancelled: true };  // closed the sign-in window: not a failure
  if (!raw) return { text: "Something went wrong and no reason was given. Try again; if it keeps happening, report a problem.", details: "" };
  for (const [re, text] of engine) if (re.test(raw)) return { text, details: raw };
  // An Academy lab's own words for the learner (academy/errors.py), such as DuckDB's message for SQL that
  // didn't run: shown as they are, before Fabric's patterns ("does not exist" is a local table here).
  const lab = /^LabError: ([\s\S]*)$/.exec(raw);
  if (lab) return { text: lab[1], details: "" };
  const local = localError(raw);
  if (local) return local;
  // WR-537: a write that may or may not have happened (fabric_api._UNSURE, CommitOutcomeUnknown, a Databricks
  // statement or job that may have started) or an upload whose connection dropped (onelake.UploadDropped,
  // publish.DataUploadDropped). The engine's own words say to check first, or what the upload left, so they
  // come before the network pattern, whose "try again" could have it done twice. server.py may put a network
  // hint in front ("The server didn't answer in time. ... (WriteOutcomeUnknown: ...)"): the message inside it is shown.
  const said = /^[A-Z][A-Za-z]*: /.test(raw) ? /^([A-Z][A-Za-z]*): ([\s\S]*)$/.exec(raw)
    : /^[\s\S]*? \(([A-Z][A-Za-z]*): ([\s\S]*)\)$/.exec(raw);
  // The engine's classes that write for people (listed at the pass-through below): a Python crash such as
  // "TypeError: ... may have started" keeps the bug-report sentence.
  const writes = new RegExp(`^(${PEOPLE_ERRORS})$`);
  if (said && (/^(WriteOutcomeUnknown|CommitOutcomeUnknown|UploadDropped|DataUploadDropped)$/.test(said[1])
      || (writes.test(said[1]) && /may or may not have|may have (started|been created)|wasn't sent again/.test(said[2])))) {
    return { text: (said[1] === "FabricError" && fabricRequestError(said[2])) || said[2], details: raw };
  }
  // Databricks' and Snowflake's own errors name their platform and say what to do, so the Fabric patterns
  // below ("Couldn't reach Fabric", "Your sign-in expired", "a workspace admin can make you a Contributor")
  // would name the wrong one.
  if (said && /^(DatabricksError|DatabricksAuthError|TokenRefused|SnowflakeError)$/.test(said[1])) {
    return { text: said[2], details: raw };
  }
  for (const [re, text] of known) if (re.test(raw)) return { text, details: raw };
  // The sidecar's own errors already explain themselves; only drop the exception name.
  // PlatformError is the platform refusing in words a person can act on (central/core.py), like "Only platform admins can ...".
  // NotInInventory is a LookupError (workload_service.py) whose name ends in neither Error nor Exception.
  // WR-537: the engine's error classes that write for people, with a next step: Fabric (fabric_api._error,
  // _operation_failed), OneLake (onelake.py), Databricks, Snowflake, engine sessions (engines/contract.py) and
  // others. A Python crash (TypeError, AttributeError, ...) still gets the bug-report sentence below.
  const m = new RegExp(`^(${PEOPLE_ERRORS}): ([\\s\\S]*)$`).exec(raw)
    || /^(HTTPError): (OneLake didn't [\s\S]*)$/.exec(raw);  // onelake._onelake_error, not requests' own "404 Client Error: ... for url"
  if (m) {
    const text = (m[1] === "FabricError" && fabricRequestError(m[2])) || m[2].replace(/^'(.*)'$/, "$1");
    return { text, details: m[1] === "GateError" || m[1] === "GitError" ? "" : raw };
  }
  if (/^[A-Z][A-Za-z]*(Error|Exception): /.test(raw)) {
    return { text: "Something went wrong inside the app. The details below help with a bug report.", details: raw };
  }
  return { text: raw, details: "" };
}

// UX-011: one way to show a failure inside a page or panel. A sentence from friendlyError, what to
// do, Retry when the caller passes one, and the raw text under Details with Copy. Pass retry only
// for a read, or an action that is safe to repeat: it runs again with no further question.
// Returns null for a cancelled sign-in, which isn't a failure.
function errorPanel(err, { retry = null, label = "", hint = "" } = {}) {
  const f = friendlyError(err);
  if (f.cancelled) return null;
  const raw = f.details || "";
  const what = hint || (retry ? "Try again. If it keeps failing, copy the details into Report a problem."
    : raw ? "If it keeps happening, copy the details into Report a problem." : "");
  const again = retry && btn("Retry", "sync", async () => {
    again.disabled = true;
    try { await retry(); } finally { if (again.isConnected) again.disabled = false; }
  }, "tool small error-panel-retry");
  const copy = () => navigator.clipboard.writeText(raw)
    .then(() => toast("Copied the details"), () => toast("Couldn't copy. Select the text and copy it instead.", true, { quiet: true }));
  return h("div", { class: "error-panel", role: "alert" },
    label && !f.text.startsWith(label) ? h("b", { class: "error-panel-label" }, label) : null,
    h("p", { class: "error-panel-text" }, f.text),
    what ? h("p", { class: "error-panel-hint" }, what) : null,
    again || null,
    raw ? h("details", { class: "error-panel-details" }, h("summary", {}, "Details"),
      h("pre", {}, raw), btn("Copy", null, copy, "tool small", { "aria-label": "Copy the details" })) : null);
}

// ---------- activity ----------

// Items: {id, status: info|ok|error|failed|running, title, text, details, at, progress, results, url, request}.
// Kept on this PC so the history survives a restart; nothing in them is needed to work.
const activity = { items: [], open: false, filter: "all", seenAt: 0, pollTimer: null, platform: null, incidents: null };
// Jobs started in Fabric (fabric:…) ran as the last account, and the policy exceptions about to end
// (policy-exception:…, governance.js) were that person's, so they leave the tray and Fabric jobs stop
// being followed. Runs and problems on this PC stay: they are this PC's history. The platform notices
// and incidents for you are read again when the tray opens. The first sign-in after the app starts has
// no last account to compare with, so the tray kept from the last session stays, as it did before.
onAccountChange((before) => {  // features.js
  if (!before) return;
  clearTimeout(activity.pollTimer);
  const kept = activity.items.filter((i) => !/^(fabric|policy-exception):/.test(String(i.id || "")));
  Object.assign(activity, { pollTimer: null, platform: null, incidents: null });
  if (kept.length === activity.items.length) return;
  activity.items = kept;
  saveActivity();
  renderBell();
  if (activity.open) renderTray();
});

(function loadActivity() {
  try {
    const saved = JSON.parse(localStorage.getItem("fd.activity") || "{}");
    activity.items = (saved.items || []).map((i) => (i.status === "running" ? { ...i, stale: true } : i));
    activity.seenAt = saved.seenAt || 0;
  } catch { /* private window or cleared storage: start empty */ }
})();

function saveActivity() {
  try {
    localStorage.setItem("fd.activity", JSON.stringify({ items: activity.items.slice(0, 80), seenAt: activity.seenAt }));
  } catch { /* storage full or blocked: the tray still works for this session */ }
}

// The same problem again within ten minutes (the engine failing to start fails every call the pages
// make) updates the entry already there, with a count and the other places it happened, instead of
// adding one per call: 34 copies of one failure hide the problem that's actually new.
const REPEAT_MS = 10 * 60 * 1000;

function repeatOf(item) {
  if (item.id || !PROBLEM.has(item.status)) return -1;
  const now = Date.now();
  return activity.items.findIndex((x) => x.status === item.status && (x.text || "") === (item.text || "")
    && (x.details || "") === (item.details || "") && now - new Date(x.at).getTime() < REPEAT_MS);
}

function logActivity(item) {
  const r = repeatOf(item);
  if (r >= 0) {
    const was = activity.items[r];
    const titles = [...new Set([was.title, ...(was.alsoIn || []), item.title].filter(Boolean))];
    item = { ...item, id: was.id, repeats: (was.repeats || 1) + 1, title: item.title || was.title,
      alsoIn: titles.filter((t) => t !== (item.title || was.title)).slice(-5), at: new Date().toISOString() };
  }
  const id = item.id || `a${Date.now()}${Math.random().toString(36).slice(2, 6)}`;
  const i = activity.items.findIndex((x) => x.id === id);
  const next = { at: new Date().toISOString(), ...(i >= 0 ? activity.items[i] : {}), ...item, id, stale: false };
  if (i >= 0) activity.items.splice(i, 1);
  activity.items.unshift(next);
  activity.items = activity.items.slice(0, 80);
  saveActivity();
  renderBell();
  if (activity.open) renderTray();
  return next;
}

const PROBLEM = new Set(["error", "failed"]);

function renderBell() {
  const bell = document.getElementById("bell");
  if (!bell) return;
  const running = activity.items.filter((i) => i.status === "running" && !i.stale).length;
  const unseen = (i) => new Date(i.at).getTime() > activity.seenAt;
  const problems = activity.items.filter((i) => PROBLEM.has(i.status) && unseen(i)).length;
  const notices = activity.items.filter((i) => i.notice && !PROBLEM.has(i.status) && unseen(i)).length;
  const forYou = typeof incWaitingOnMe === "function" ? incWaitingOnMe().length : 0;  // incidents.js
  const count = running + problems + notices + forYou;
  const parts = [running ? `${running} running` : "", problems ? `${problems} new problem${problems === 1 ? "" : "s"}` : "",
    notices ? `${notices} notice${notices === 1 ? "" : "s"}` : "",
    forYou ? `${forYou} incident${forYou === 1 ? "" : "s"} waiting on you` : ""].filter(Boolean);
  bell.setAttribute("aria-label", `Activity${parts.length ? `, ${parts.join(", ")}` : ""}`);
  bell.title = parts.length ? `Activity: ${parts.join(", ")}` : "Activity";
  bell.classList.toggle("on", activity.open);
  bell.replaceChildren(icon("alert", 20), ...(count ? [h("span", { class: `badge${problems || forYou ? " bad" : ""}` }, count)] : []));
}

function toggleTray(open = !activity.open) {
  activity.open = open;
  if (open) activity.seenAt = Date.now();
  saveActivity();
  renderBell();
  renderTray();
  placeFabricView();
  if (open) Promise.all([loadPlatformNotices(), loadIncidentsForMe()]).then(() => { if (activity.open) renderTray(); });
}

function renderTray() {
  const root = document.getElementById("tray-root");
  if (!activity.open) { motionLeave(root.querySelector(":scope > .tray")); root.replaceChildren(); return; }
  const running = activity.items.filter((i) => i.status === "running" && !i.stale);
  const problems = activity.items.filter((i) => PROBLEM.has(i.status));
  const platform = platformNoticesShown();
  if (activity.filter === "platform" && !platform) activity.filter = "all";
  const forYou = typeof incidentsForMeShown === "function" && incidentsForMeShown();  // incidents.js
  if (activity.filter === "for_you" && !forYou) activity.filter = "all";
  const shown = activity.filter === "running" ? running : activity.filter === "problems" ? problems : activity.items;
  const chip = (id, label) => h("button", { class: `chip${activity.filter === id ? " on" : ""}`, onclick: () => { activity.filter = id; renderTray(); } }, label);
  root.replaceChildren(h("aside", { class: "tray", "aria-label": "Activity" },
    h("div", { class: "tray-head" }, h("h2", {}, "Activity"), h("span", { class: "spacer" }),
      btn("Clear finished", null, () => {
        activity.items = activity.items.filter((i) => i.status === "running" && !i.stale);
        saveActivity(); renderBell(); renderTray();
      }, "tool link small"),
      h("button", { class: "tool small", "aria-label": "Close", onclick: () => toggleTray(false) }, icon("dismiss", 16))),
    h("div", { class: "tray-chips" }, chip("all", "All"), chip("running", `Running ${running.length}`), chip("problems", `Problems ${problems.length}`),
      forYou ? chip("for_you", incForYouLabel()) : null,
      platform ? chip("platform", `Platform ${activity.platform.open.length}`) : null),
    h("div", { class: "tray-list" }, activity.filter === "platform" ? platformTrayList() : activity.filter === "for_you" ? incidentsTrayList()
      : shown.length ? shown.map(trayItem)
      : h("p", { class: "muted-text tray-empty" }, activity.filter === "all" ? "Nothing yet. Runs, publishes and problems show up here." : "Nothing here."))));
}

const TRAY_LABEL = { update: ["Update", "info"], running: ["Running", "info"], ok: ["Done", "pass"], info: ["Done", "pass"], cancelled: ["Cancelled", "neu"], failed: ["Failed", "fail"], error: ["Couldn't finish", "fail"] };

function trayItem(i) {
  const [label, cls] = i.stale ? ["Unknown", "neu"] : TRAY_LABEL[i.status] || ["", "neu"];
  const links = [];
  if (i.results) links.push(btn("See results", null, () => { toggleTray(false); showRunResults(i.results, i.results.find((r) => r.status === "needs_decision")); }, "tool link small"));
  if (i.monitor) links.push(btn("Open in Monitor", null, () => { toggleTray(false); go("monitor"); }, "tool link small"));
  if (i.url) links.push(btn("Open in Fabric", null, () => { toggleTray(false); openInFabric(i.url); }, "tool link small"));
  if (i.status === "running" && !i.stale && remoteActivity(i) && cancelFabricRunShown()) {
    links.push(previewMarked("cancelFabricRun", btn("Cancel run", null, () => cancelFabricJob(i.id.slice("fabric:".length)), "tool link small danger")));
  }
  if (i.update) links.push(btn("Check for updates", null, () => { toggleTray(false); checkForUpdates(); }, "tool link small"));
  if (i.details) links.push(btn("Copy details", null, () => copyText(i.details, "Details"), "tool link small"));
  return h("div", { class: `tray-item${PROBLEM.has(i.status) ? " bad" : ""}` },
    h("div", { class: "row" }, h("span", { class: `pill-s ${cls}` }, label), h("b", { class: "grow" }, i.title || ""), h("span", { class: "muted-text small" }, when(i.at))),
    i.status === "running" && !i.stale ? runningBar(i) : null,
    i.text ? h("div", { class: "tray-text" }, i.text) : null,
    i.repeats > 1 ? h("div", { class: "muted-text small" }, `Happened ${i.repeats} times`
      + (i.alsoIn?.length ? `, also in: ${i.alsoIn.join(", ")}` : "")) : null,
    i.stale ? h("div", { class: "muted-text small" }, "The app was closed while this ran. Monitor has its final state.") : null,
    i.details ? h("details", {}, h("summary", {}, "Details"), h("pre", {}, i.details)) : null,
    links.length ? h("div", { class: "row wrap" }, links) : null);
}

// A job the app started in Fabric (id fabric:…) reports no progress of its own.
const remoteActivity = (i) => String(i.id || "").startsWith("fabric:") && i.progress === undefined;

// A running entry's bar: how far it is when that's known, the navy wolf for a run in Fabric, else indeterminate.
function runningBar(i) {
  if (remoteActivity(i)) return remoteProgress(i.title);
  return h("div", { class: "progress", role: "progressbar", "aria-label": i.title },
    h("div", { class: i.progress === undefined ? "bar indeterminate" : "bar", style: i.progress === undefined ? "" : `width:${Math.round(i.progress * 100)}%` }));
}

// Jobs the app started in Fabric: follow every unfinished one until it ends, wherever the user is.
async function trackFabricJobs() {
  clearTimeout(activity.pollTimer);
  const same = sameAccount();  // features.js: runs read as the last account aren't put back in the tray
  const runs = await rpc("fabric_runs", { limit: 50 }).catch(() => null);
  if (!runs || !same()) return;
  let open = 0;
  for (const r of runs) {
    const id = `fabric:${r.job_id}`;
    const item = activity.items.find((i) => i.id === id);
    const done = FABRIC_DONE.has(r.status);
    if (!done) {
      open++;
      if (!item || item.status !== "running" || item.stale) {
        logActivity({ id, status: "running", title: item?.title || `${r.name} · ${r.kind}`, text: `In Fabric on ${r.workspace_name || "the workspace"}`, url: r.url, at: r.started_at, monitor: true });
      }
    } else if (item && item.status === "running" && !item.request) {
      // Metadata runs (item.request) finish through watchMetaFabricRun, which also reads their results.
      const ok = r.status === "Completed";
      const cancelled = r.status === "Cancelled";  // someone stopped it: not a problem
      logActivity({ id, status: ok ? "ok" : cancelled ? "cancelled" : "failed",
        text: ok ? "Finished in Fabric" : `${r.status} in Fabric. ${r.message || ""}`.trim(), at: fabricUtc(r.finished_at) || new Date().toISOString() });
      toast(`${item.title}: ${ok ? "finished" : r.status.toLowerCase()} in Fabric`, !ok && !cancelled, { quiet: true });
    }
  }
  if (open) activity.pollTimer = setTimeout(trackFabricJobs, 15000);
}

// Cancel in Monitor > Runs and the tray is Preview until a cancel has been checked on a tenant.
const cancelFabricRunShown = () => previewShown() && !!PREVIEW_FEATURES.cancelFabricRun;

// Cancel a Fabric job this app started (Monitor > Runs and the tray), after a danger confirm. Fabric
// stops it in its own time: the run reads Cancelling until fabric_runs reads how it ended.
async function cancelFabricJob(jobId) {
  const runs = await rpc("fabric_runs", { limit: 50, refresh: false }).catch(() => null);
  const r = runs?.find((x) => x.job_id === jobId);
  if (!r) { toast("This run isn't in the app's list of Fabric runs any more. Cancel it from Fabric's Monitoring hub.", true); return false; }
  const name = r.name || "this run";
  const ws = r.workspace_name || "its workspace";
  if (FABRIC_DONE.has(r.status)) { toast(`${name} already ended in Fabric (${r.status}).`); return false; }
  const ok = await confirmDialog(`Cancel ${name} in Fabric?`,
    `This asks Fabric to stop the ${(r.kind || "job").toLowerCase()} on ${ws}. What it already wrote stays written, and the capacity it used so far is still used. It can't be resumed: run it again to start over.`,
    "Cancel run", { danger: true, cancelLabel: "Keep running" });
  if (!ok) return false;
  const out = await attempt(() => rpc("cancel_fabric_run", { workspace_id: r.workspace_id, item_id: r.item_id, job_id: jobId }), "Could not cancel");
  if (!out) return false;
  const id = `fabric:${jobId}`;
  if (activity.items.some((i) => i.id === id)) logActivity({ id, text: `Cancelling in Fabric on ${ws}` });
  toast(`Asked Fabric to cancel ${name}. It shows Cancelled once Fabric stops it.`);
  trackFabricJobs();
  return true;
}

// ---------- environment and compute in the top bar ----------

function envWhere(p, env) {
  const cfg = p?.environments?.[env] || {};
  const local = (cfg.target || (env === "dev" ? "local" : "onelake")) === "local";
  const ws = cfg.workspace_name || cfg.workspace_id;
  if (!p || local) return { fabric: false, text: "Runs on this PC", short: "This PC" };
  if (!ws) return { fabric: false, text: "No workspace yet", short: "Not set up" };
  if (cfg.compute === "fabric") return { fabric: true, text: `Runs in Fabric · ${ws}`, short: `Fabric · ${ws}` };
  return { fabric: false, text: `Runs on this PC · writes to ${ws}`, short: `This PC · writes to ${ws}` };
}

function setGlobalEnv(env) {
  state.meta.env = env;
  state.meta.runs = null;
  try { localStorage.setItem("fd.env", env); } catch { /* not remembered: fine */ }
  render();
}

// Only the Data mesh pages (and the entity page) work against one environment, so the picker
// shows there and nowhere else. Home's environment tiles pick one by opening it.
const ENV_VIEWS = new Set(["metadata", "entity"]);

function renderEnvBar() {
  const slot = document.getElementById("env-slot");
  if (!slot || !state.meta) return;
  if (!ENV_VIEWS.has(state.view) || !state.meta.project?.path) { slot.replaceChildren(); return; }
  const env = state.meta.env;
  const where = envWhere(state.meta.project, env);
  const select = h("select", { class: "env-select", "aria-label": "Environment", onchange: (e) => setGlobalEnv(e.target.value) },
    Object.entries(ENV_LABEL).map(([id, label]) => h("option", { value: id, selected: env === id ? true : null }, label)));
  slot.replaceChildren(
    h("label", { class: "env-label" }, h("span", { class: "muted-text" }, "Data mesh environment"), select),
    h("button", { class: `pill compute${where.fabric ? " fabric" : ""}`, title: "Where this environment runs. Change it in Data mesh > Environments and promote.",
      onclick: () => goMeta("environments") }, icon(where.fabric ? "cloud" : "desktop", 14), where.text));
}

// ---------- one way to show a run ----------

// An entity name that wraps after its layer ("silver." then "orders"), never mid-word.
function entityName(name) {
  const [layer, ...rest] = String(name).split(".");
  return rest.length ? [`${layer}.`, h("wbr"), rest.join(".")] : name;
}

// A metadata run row for the entity page: status, where and when, and the reason if it failed.
// Where a metadata run ran: Fabric, an agent (by name and host) or this PC, as the engine says.
function ranOn(r) {
  return r.ran_on || (r.compute === "fabric" ? "Fabric" : "This PC");
}

function runLine(r, onOpen) {
  const where = ranOn(r);
  const reason = runReason(r);
  return h("div", { class: "run-line" },
    statusPill(r.status),
    h("div", { class: "grow" },
      h("div", {}, `${ENV_LABEL[r.env] || r.env} · ${where} · `, when(r.started_at)),
      h("div", { class: reason ? "reason" : "muted-text small" },
        reason || `${r.rows_written ?? 0} rows written${r.quarantined ? `, ${r.quarantined} quarantined` : ""} · ${took(r.seconds)}`)),
    onOpen ? btn("Details", null, onOpen, "tool link small") : null);
}
