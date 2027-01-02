// Create > SQL query (WR-1182, NU-04), from the approved mockup ux/platform-parity-next screen 7: the SQL page
// without finding a lakehouse first. "Where should it run?" lists the lakehouses this PC opened the SQL page on
// (run on this PC), files on this PC with no sign-in (WR-1094, sqllocal.js) and, with Preview on, the Databricks and Snowflake warehouses of saved connections (the
// Runs on picker's list, sqlplatform.js). It only opens the SQL page: nothing runs from here.

const SQL_RECENT = "kf.sql.recent";
const SQL_RECENT_MAX = 5;

// A lakehouse ref (lakehouseRef in app.js) as kept here: its names and ids, never anything read from it.
function sqlRecentClean(ref) {
  const keep = ["workspace_id", "workspace_name", "lakehouse_id", "name"];
  if (!ref || typeof ref.lakehouse_id !== "string" || !ref.lakehouse_id) return null;
  return Object.fromEntries(keep.filter((k) => typeof ref[k] === "string").map((k) => [k, ref[k]]));
}

// Each entry keeps the organization (tenant) it was opened in, so after a sign-out or a switch of organization
// on a shared PC the dialog lists only the signed-in organization's lakehouses. A row without a time is dropped.
const sqlRecentTenant = () => String(state.tenant || "");

function sqlRecentAll() {
  try {
    const kept = JSON.parse(localStorage.getItem(SQL_RECENT) || "[]");
    return Array.isArray(kept) ? kept.map((r) => {
      const ref = sqlRecentClean(r?.ref);
      const at = Number(r?.at);
      return ref && at > 0 ? { ref, at, tenant: typeof r.tenant === "string" ? r.tenant : "" } : null;
    }).filter(Boolean) : [];
  } catch { return []; /* unreadable storage: no recent lakehouses */ }
}

function sqlRecentList() {
  const tenant = sqlRecentTenant();
  return sqlRecentAll().filter((r) => r.tenant === tenant).slice(0, SQL_RECENT_MAX);
}

// Called by openSqlQuery for a lakehouse (not a warehouse or a platform connection): newest first, no repeats.
function sqlRecentAdd(ref) {
  const clean = sqlRecentClean(ref);
  if (!clean) return;
  const tenant = sqlRecentTenant();
  const all = sqlRecentAll();
  const mine = all.filter((r) => r.tenant === tenant && r.ref.lakehouse_id !== clean.lakehouse_id);
  const list = [{ ref: clean, at: Date.now(), tenant }, ...mine.slice(0, SQL_RECENT_MAX - 1), ...all.filter((r) => r.tenant !== tenant)];
  try { localStorage.setItem(SQL_RECENT, JSON.stringify(list.slice(0, SQL_RECENT_MAX * 4))); } catch { /* storage unavailable */ }
}

async function newSqlQueryDialog() {
  const recent = sqlRecentList();
  const conns = typeof sqlPlatformsOn === "function" && sqlPlatformsOn() ? await sqlPlatformConnections() : [];
  // WR-1094 (Preview): files on this PC or an empty scratch database, with no sign-in (sqllocal.js).
  const local = typeof sqlLocalOn === "function" && sqlLocalOn();
  if (!recent.length && !conns.length && !local) return newSqlQueryNeedsLakehouse();
  const signedIn = !!state.user;
  const choices = [];
  const choice = (ref, label, detail) => {
    const input = h("input", { type: "radio", name: "new-sql-where", checked: !choices.length });
    choices.push({ input, ref });
    return { input, row: h("label", { class: "new-sql-choice" }, input, h("b", {}, label), " ", h("span", { class: "muted-text small" }, detail)) };
  };
  const radio = (ref, label, detail) => choice(ref, label, detail).row;
  const group = (title, tag, rows) => h("div", { class: "new-sql-group", role: "group", "aria-label": title },
    h("div", { class: "new-sql-group-head" }, title, tag ? [h("span", { class: "sep" }, " "), tag] : null), rows);
  const pickOther = btn(recent.length ? "Pick another lakehouse…" : "Pick a lakehouse…", null, () => { closeDialog(); go("onelake"); }, "tool small link new-sql-other");
  // Signed out, the files on this PC come first (nothing else can run yet); signed in, after lakehouses and warehouses.
  const localGroup = local && !signedIn ? sqlLocalGroup(choice, group) : null;
  const lakes = recent.map((r) => radio(r.ref, r.ref.name, `${r.ref.workspace_name || "Fabric"} · opened ${relTime(r.at)}`));
  const lakeGroup = signedIn || lakes.length ? [group("Lakehouses · runs on this PC", null, lakes), signedIn ? pickOther : null]
    : group("Lakehouses · runs on this PC", null, h("p", { class: "text" }, "Sign in to query a Fabric lakehouse's tables. ",
      btn("Sign in", null, async () => { closeDialog(); if (await signIn()) newSqlQueryDialog(); }, "tool small link")));
  const whs = conns.map((c) => radio(c, c.name, `${SQL_PLATFORMS[c.kind].name} · ${c.where} · read only`));
  const localAfter = local && signedIn ? sqlLocalGroup(choice, group) : null;
  const open = () => {
    const pick = choices.find((c) => c.input.checked);
    if (!pick) return;
    closeDialog();
    if (pick.ref.local) sqlLocalOpenChoice(pick.ref);
    else openSqlQuery(pick.ref);
  };
  showDialog("New SQL query", h("div", { class: "new-sql" },
    h("p", { class: "text" }, "Where should it run?"),
    localGroup,
    lakeGroup,
    whs.length ? group("Warehouses · runs on the platform", previewTag(), whs) : null,
    localAfter,
    local && !signedIn && !conns.length ? h("p", { class: "muted-text small" }, "Working with Databricks or Snowflake? ",
      btn("Add a connection in Settings > Connections", null, () => { closeDialog(); state.settingsTab = "connections"; go("settings"); }, "tool small link")) : null,
    h("p", { class: "muted-text small" }, "You can change it later with Runs on at the top of the SQL page.")),
  [btn("Cancel", null, closeDialog, "tool outline"), btn("Open SQL editor", null, open, "tool primary")]);
}

// Nothing to run on yet: a SQL query needs a lakehouse, so the way to one (or to a platform connection).
function newSqlQueryNeedsLakehouse() {
  const signedIn = !!state.user;
  const first = signedIn
    ? btn("Pick a lakehouse", null, () => { closeDialog(); go("onelake"); }, "tool primary")
    : btn("Sign in", null, async () => { closeDialog(); if (await signIn()) newSqlQueryDialog(); }, "tool primary");
  showDialog("New SQL query", h("div", { class: "new-sql" },
    h("p", { class: "text" }, "A SQL query runs against a lakehouse's tables, so it needs one first."),
    h("div", { class: "callout new-sql-needs" },
      h("p", {}, signedIn ? "Pick a lakehouse from your Fabric workspaces, or create a new one. "
        : [h("b", {}, "Sign in"), " to pick a lakehouse from your Fabric workspaces, or create a new one. "],
      "Its tables are read from OneLake to this PC. Running a query starts no Fabric job, though reading OneLake still uses some capacity."),
      h("div", { class: "uc-btns" }, first, btn("New lakehouse", null, () => { closeDialog(); newLakehouse(); }, "tool outline"))),
    h("p", { class: "muted-text small" }, "Working with Databricks or Snowflake? ",
      btn("Add a connection in Settings > Connections", null, () => { closeDialog(); state.settingsTab = "connections"; go("settings"); }, "tool small link"))),
  [btn("Close", null, closeDialog, "tool outline")]);
}
