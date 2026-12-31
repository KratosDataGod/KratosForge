// WR-1094 (Preview), from the approved mockup ux/platform-parity-next screen 8: the SQL page on this PC with no
// sign-in. Create > SQL query offers "On this PC · no sign-in": the files in a folder (each file is a table) or
// an empty scratch database. Both are local data projects (docs/local-data.md), kept in KratosForge's own
// folder on this PC and run by the local data engine (sql_start target "local"). Nothing signs in to Fabric
// or uses capacity, and the files in the folder are read where they are, never changed.
//
// A local ref is { kind: "local", project, name, folder }: the project's id, what the page calls it, and the
// folder it reads ("" for the scratch database).

const SQL_LOCAL_FOLDER = "kf.sql.local.folder";  // the folder last chosen, offered again in the dialog
const SQL_LOCAL_SCRATCH = "Scratch";
// A local run's statement classes that are allowed but stop for a confirm first: DROP, TRUNCATE, CREATE OR
// REPLACE, or DELETE or UPDATE without WHERE on the project's own tables (sql_policy.py).
const SQL_LOCAL_CONFIRMS = ["local_project_write", "local_mutation"];

const sqlLocalOn = () => previewShown() && !!PREVIEW_FEATURES.sqlLocal;

function isLocalRef(ref) {
  return ref?.kind === "local" && typeof ref.project === "string" && !!ref.project;
}

function sqlLocalLabel(ref) {
  return ref.folder ? `Files in ${ref.folder}` : "Scratch database";
}

function sqlLocalHint(ref) {
  return ref.folder
    ? "-- Each file in the folder is a table, such as dbo.orders. DuckDB SQL runs on this PC, with no sign-in.\n"
    : "-- An empty database on this PC: CREATE TABLE, INSERT and SELECT with DuckDB SQL, with no sign-in.\n";
}

function sqlLocalLastFolder() {
  try { return localStorage.getItem(SQL_LOCAL_FOLDER) || ""; } catch { return ""; }
}

// The folder's project, made the first time this folder is opened and reused after that.
async function sqlLocalFolderRef(path) {
  const same = (a, b) => String(a || "").replace(/[\\/]+$/, "").toLowerCase() === String(b || "").replace(/[\\/]+$/, "").toLowerCase();
  const projects = await rpc("list_local_projects", {});
  let project = projects.find((p) => (p.sources || []).some((s) => same(s.path, path)));
  if (!project) {
    const base = `Files in ${path}`.slice(0, 96);
    const taken = new Set(projects.map((p) => p.name.toLowerCase()));
    let name = base;
    for (let n = 2; taken.has(name.toLowerCase()); n++) name = `${base} ${n}`;
    project = await rpc("local_create_project", { name });
    try {
      await rpc("local_add_source", { project: project.id, path });
    } catch (err) {
      await rpc("local_forget_project", { project: project.id }).catch(() => {});  // no empty project left behind
      throw err;
    }
  }
  const folder = (project.sources || []).find((s) => same(s.path, path))?.path || path;
  try { localStorage.setItem(SQL_LOCAL_FOLDER, folder); } catch { /* offered again next time only if kept */ }
  return { kind: "local", project: project.id, name: folder.split(/[\\/]/).filter(Boolean).pop() || folder, folder };
}

async function sqlLocalScratchRef() {
  const projects = await rpc("list_local_projects", {});
  const project = projects.find((p) => p.name.toLowerCase() === SQL_LOCAL_SCRATCH.toLowerCase() && !(p.sources || []).length)
    || await rpc("local_create_project", { name: projects.some((p) => p.name.toLowerCase() === SQL_LOCAL_SCRATCH.toLowerCase())
      ? `${SQL_LOCAL_SCRATCH} database` : SQL_LOCAL_SCRATCH });
  return { kind: "local", project: project.id, name: "Scratch database", folder: "" };
}

async function sqlLocalOpen(make, what) {
  const ref = await attempt(make, what);
  if (ref) openSqlQuery(ref);
  return ref;
}

async function sqlLocalPickFolder(start = "") {
  return attempt(() => invoke("pick_folder", { start: start || sqlLocalLastFolder() || null }), "Couldn't show the folder dialog");
}

// Change folder: the SQL page on another folder (a project of its own; the old one stays as it was).
async function sqlLocalChangeFolder(ref) {
  const path = await sqlLocalPickFolder(ref.folder);
  if (path) await sqlLocalOpen(() => sqlLocalFolderRef(path), "Couldn't open that folder");
}

// The project's tables as the SQL page lists them ({schema: [names]}), their columns, and what couldn't be read.
async function sqlLocalCatalog(ref) {
  const c = await rpc("list_local_tables", { project: ref.project });
  const tables = {};
  const cols = {};
  for (const t of c.tables || []) {
    if (t.status && t.status !== "ok") continue;
    (tables[t.schema] = tables[t.schema] || []).push(t.table);
    cols[sqlTableName(t.schema, t.table)] = (t.columns || []).map((col) => ({ name: col.name, type: col.type }));
  }
  const issues = [...(c.sources || []).flatMap((s) => s.issues || []), ...(c.tables_folder?.issues || [])]
    .filter((i) => i && typeof i.path === "string");
  return { tables, cols, issues };
}

const sqlLocalFile = (path) => String(path).split(/[\\/]/).filter(Boolean).pop() || String(path);

// Under the tables: each file it couldn't read as usual, then Refresh and (for a folder) Change folder.
function sqlLocalExplorerFoot(ref, p, actions) {
  const issues = p.localIssues || [];
  return [
    ...issues.slice(0, 20).map((i) => h("div", { class: "tree-row sql-local-issue", title: i.problem },
      h("span", { class: "sql-local-mark", "aria-hidden": "true" }, "!"), h("span", { class: "label" }, sqlLocalFile(i.path)),
      h("span", { class: "sr-only" }, ": couldn't be read as usual"))),
    h("div", { class: "sql-local-actions" }, btn("Refresh", null, actions.refresh, "tool small link"),
      ref.folder ? [h("span", { class: "muted-text", "aria-hidden": "true" }, " · "), btn("Change folder", null, actions.change, "tool small link")] : null),
  ];
}

// Above the results: what the engine said about each such file, in its own words. Past three, the rest
// fold under "Show all" (a native details, so the keyboard reaches every reason).
function sqlLocalIssueNotes(issues) {
  if (!issues.length) return [];
  const note = (i) => h("div", { class: "callout sql-local-warn", role: "note" },
    h("b", {}, sqlLocalFile(i.path)), ` ${String(i.problem || "").trim()} After you change the file, choose Refresh. The other files are tables as usual.`);
  const shown = issues.slice(0, 3).map(note);
  if (issues.length > 3) {
    shown.push(h("details", { class: "sql-local-more" }, h("summary", {}, `Show all: ${issues.length - 3} more files`), issues.slice(3, 50).map(note)));
  }
  return shown;
}

function sqlLocalFoot(ref) {
  const carry = btn("Carry it to a lakehouse later", null, () => (sqlPage.fabricRef ? openSqlQuery(sqlPage.fabricRef) : go("onelake")), "tool small link");
  return h("p", { class: "muted-text small sql-local-foot" },
    ref.folder ? "Reads the files where they are and never changes them. " : "",
    "Tables you create are kept in KratosForge's own folder on this PC, so they're there next time. ", carry, " by switching Runs on.");
}

function sqlLocalConfirm(ref, refused) {
  return confirmDialog(`Run statement ${refused.statement}?`,
    `Statement ${refused.statement} ${refused.label || "changes the project's own tables"}. It's a DROP, TRUNCATE or CREATE OR REPLACE, or a DELETE or UPDATE ` +
    `without WHERE, and it changes only the tables of ${sqlLocalLabel(ref)} kept on this PC${ref.folder ? ", never the files in the folder" : ""}. Nothing has run yet.`,
    "Run it", { danger: true });
}

// Whether a run may have made, changed or dropped a table, so the Explorer reads the list again.
function sqlLocalChanges(query) {
  return /\b(create|drop|alter|insert|delete|update|merge|truncate)\b/i.test(String(query));
}

// The New SQL query dialog's group (newsql.js). `choice(label, detail, extra)` makes one of its radios and
// returns { row, input }; picking a folder checks the folder row.
function sqlLocalGroup(choice, group) {
  let folder = sqlLocalLastFolder();
  const path = h("span", { class: "mono small new-sql-path", id: "new-sql-path" }, folder);
  const files = choice({ local: "folder", folder: () => folder }, "Files in a folder", "Each CSV, Parquet, JSON or Delta file is a table");
  files.input.setAttribute("aria-describedby", "new-sql-path");  // the chosen folder is read with the radio
  const choose = btn("Choose folder…", null, async () => {
    const picked = await sqlLocalPickFolder(folder);
    if (!picked) return;
    folder = picked;
    path.textContent = picked;
    files.input.checked = true;
    announce(`Folder: ${picked}`);
  }, "tool outline small", { "aria-describedby": "new-sql-path" });
  const scratch = choice({ local: "scratch" }, "Empty scratch database", "Try SQL with no tables yet");
  return group("On this PC · no sign-in", previewTag(), [files.row, h("div", { class: "new-sql-folder" }, choose, path), scratch.row]);
}

// Opens what the dialog picked: the folder (asking for one if none is chosen yet) or the scratch database.
async function sqlLocalOpenChoice(pick) {
  if (pick.local === "scratch") return sqlLocalOpen(sqlLocalScratchRef, "Couldn't open the scratch database");
  const path = pick.folder() || await sqlLocalPickFolder();
  if (!path) return null;
  return sqlLocalOpen(() => sqlLocalFolderRef(path), "Couldn't open that folder");
}
