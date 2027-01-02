// Settings, the account menu, Report a problem, What's new and
// Get started. The values live in the sidecar's app_settings.py: this person's choices, or
// what their organization fixed in its policy file.

const SOURCE_TEXT = {
  policy: "Set by your organization's policy",
  environment: "Set by the FABRIC_DESKTOP_CLIENT_ID environment variable",
  user: "Set by you",
  built_in: "Comes with KratosForge",
  default: "Default",
};
// When sign-in isn't Microsoft's own, people see that app's name, publisher and consent prompt instead,
// so Settings says so plainly and how to go back (unit testing item 4).
function clientIdNote(source) {
  const lead = "Sign-in isn't using Microsoft's Fabric sign-in. Microsoft shows this app's own name and publisher, and may ask you or an admin to approve it.";
  if (source === "policy") return `${lead} Your organization set it, so only they can change it. Ask IT to change client_id in Group Policy or the policy file.`;
  if (source === "environment") return `${lead} It comes from the FABRIC_DESKTOP_CLIENT_ID setting on this PC. To go back, remove that variable (setx FABRIC_DESKTOP_CLIENT_ID ""), restart KratosForge and sign in again.`;
  if (source === "user") return `${lead} To go back, clear the ID and sign in again.`;
  if (source === "built_in") return `${lead} It came with this build.`;
  return null;
}
// Shown under the app ID when nothing set one.
const MICROSOFT_SIGN_IN = "Microsoft's Fabric sign-in (no app registration)";

// Settings > Help and about: the workspaces IT keeps in Fabric (keep_in_fabric.py summary), by name where
// the workspace list knows it.
function keptInFabricRows(k) {
  if (!k?.active) return null;
  const names = (k.workspace_ids || []).map((id) => (state.workspaces || []).find((w) => String(w.id).toLowerCase() === id)?.displayName || id);
  const text = k.unreadable ? "Every workspace, until the problems below are fixed"
    : k.every ? "Every workspace"
    : `${names.length} workspace${names.length === 1 ? "" : "s"}, ${names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0]}`;
  return [h("dt", {}, "Kept in Fabric (policy)"),
    h("dd", {}, text, h("div", { class: "muted-text small" }, "People can't change this list in Settings."))];
}

async function loadSettings() {
  state.settings = await rpc("app_settings").catch(() => state.settings || null);
  applyMotion();  // motion.js
  applyAppearance();  // features.js
  applyEditorPrefs();  // editorprefs.js
  // Nothing is in Preview (WR-1375) and Settings no longer has the switch that hid those features, so a
  // person's own earlier choice to hide them is put back here: only the organization's policy turns them off.
  if (state.settings?.show_preview?.source === "user" && state.settings.show_preview.value === false) {
    const back = await rpc("save_app_settings", { changes: { show_preview: true } }).catch(() => null);
    if (back) state.settings = back;
  }
  if (!skinState.list) loadSkins().then(() => typeof render === "function" && render());  // skins.js: once; the rail then takes the skin's order
  return state.settings;
}

async function saveSettings(changes, label = "Not saved") {
  const res = await attempt(() => rpc("save_app_settings", { changes }), label);
  if (res) state.settings = res;
  applyMotion();
  applyAppearance();  // features.js
  applyEditorPrefs();  // editorprefs.js
  return res;
}

function clientId() {
  return state.settings?.client_id?.value || "";
}

// The link an Entra admin opens once to approve Fabric Desktop for everyone in their organization.
function adminConsentUrl(id = clientId()) {
  return `https://login.microsoftonline.com/organizations/adminconsent?client_id=${encodeURIComponent(id)}`;
}

async function copyText(text, what) {
  try {
    await navigator.clipboard.writeText(text);
    toast(`${what} copied`);
    return true;
  } catch {
    return false;
  }
}

// "Copy a SELECT" until an editor can run SQL on these platforms; the label then goes back to "New SQL query".
async function copySelect(text, where) {
  try {
    await navigator.clipboard.writeText(text);
    toast(`Copied SELECT … LIMIT 100. Paste it into ${where} to run it.`);
  } catch {
    toast("Couldn't copy to the clipboard.");
  }
}

function openLink(url) {
  return attempt(() => invoke("open_link", { url }), "Could not open the link");
}

// ---------- sign-out ----------

async function signOut() {
  if (!(await confirmDialog("Sign out?", "KratosForge forgets your sign-in on this PC, in the app and in the Fabric views. " +
    "Scheduled runs on this PC wait until someone signs in again. Notebooks and settings stay.", "Sign out"))) return;
  // A refused sign-out keeps the sign-in: saying "Signed out" over the error would leave it on this PC (#1437).
  if (!(await attempt(() => rpc("sign_out"), "Sign-out failed"))) return;
  await invoke("fabric_view_sign_out").catch(() => {});
  Object.assign(state, { user: null, tenant: null, guest: false, organization: "", workspaces: null, openWorkspace: null });
  workspacesForAccount();  // app.js
  try { localStorage.removeItem("fd.ready.write"); } catch { /* */ }
  toast("Signed out");
  go("home");
}

// ---------- organization: a guest signing in to the company that invited them ----------
// Settings > Account > Switch organization, and "Guest of another company?" on the sign-in prompt
// (app.js signInCallout). The engine checks a domain or tenant id before sign-in, then Microsoft signs
// the same account in to that organization (organizations_service.py). Preview: untried on a live tenant.

function orgName(org) {
  return org ? (org.name || org.domain || org.tenant_id || "") : "";
}

// After a sign-in or a switch: who, which organization, and whether the account is a guest there.
function setSignedIn(result) {
  state.user = result.user;
  state.tenant = result.tenant;
  state.guest = !!result.guest;
  state.organization = result.organization || "";
  state.accounts = undefined;  // read again for the account menu and the app bar (Preview)
  workspacesForAccount();  // app.js: the last account's item lists go
}

async function switchOrganizationDialog() {
  const s = await attempt(() => rpc("organization_status"), "Couldn't read the organization");
  if (!s) return;
  if (s.fixed) {
    toast("IT chose the organization KratosForge signs in to. To change it, ask IT.");
    return;
  }
  // choice: "own", a recent organization's tenant id, or "new" (typed below and checked).
  let choice = s.current?.tenant_id && s.recent.some((r) => r.tenant_id === s.current.tenant_id) ? s.current.tenant_id
    : s.current ? "new" : "own";
  let found = s.current && choice === "new" ? s.current : null;
  const field = h("input", { type: "text", id: "org-domain", value: found ? (found.domain || found.tenant_id) : "",
    placeholder: "northwind.com", autocomplete: "off", spellcheck: "false", "aria-describedby": "org-msg org-hint",
    oninput: () => { found = null; mark(""); draw(); },
    onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); check(); } } });
  const msg = h("div", { id: "org-msg", class: "small", role: "status" });
  const mark = (text, bad = false) => {
    msg.textContent = text;
    msg.className = `small ${bad ? "fail-text" : "ok-text"}`;
    msg.setAttribute("role", bad ? "alert" : "status");
    field.classList.toggle("bad", bad);
    if (bad) field.setAttribute("aria-invalid", "true"); else field.removeAttribute("aria-invalid");
  };
  const checkBtn = btn("Check", null, () => check(), "tool outline");
  async function check() {
    const text = field.value.trim();
    if (!text) { mark("Type the organization's domain, like northwind.com, or its tenant id.", true); return; }
    checkBtn.disabled = true;
    try {
      found = await rpc("organization_check", { text });
      mark(`Found ${orgName(found)}. Microsoft asks you to sign in next.`);
    } catch (e) {
      found = null;
      mark(friendlyError(e).text, true);
    } finally {
      checkBtn.disabled = false;
      draw();
    }
  }
  const fieldBox = h("div", { class: "org-field" },
    h("label", { for: "org-domain" }, h("b", {}, "Its domain or tenant id")),
    h("div", { class: "row wrap" }, field, checkBtn), msg,
    h("div", { id: "org-hint", class: "muted-text small" },
      "Ask the company that invited you if you're not sure. A domain looks like northwind.com."));
  const option = (value, title, sub) => h("label", { class: `choice-row${choice === value ? " selected" : ""}` },
    h("input", { type: "radio", name: "org", value, checked: choice === value ? true : null,
      onchange: () => { choice = value; draw(); if (value === "new") field.focus(); } }),
    h("span", {}, h("b", {}, title), sub ? h("span", { class: "muted-text small" }, sub) : null));
  const list = h("div", { class: "choices", role: "radiogroup", "aria-label": "Organizations" });
  const go = h("button", { class: "tool primary org-go", onclick: () => submit() }, "Sign in");
  function target() {
    if (choice === "own") return { tenant: "", name: s.home_domain ? `your own organization (${s.home_domain})` : "your own organization" };
    if (choice === "new") return found ? { tenant: found.tenant_id, domain: found.domain, name: orgName(found) } : null;
    const r = s.recent.find((x) => x.tenant_id === choice);
    return r ? { tenant: r.tenant_id, domain: r.domain, name: orgName(r) } : null;
  }
  function draw() {
    list.replaceChildren(
      option("own", "Your own organization", s.home_domain || (s.user ? "" : "The one your work account belongs to")),
      ...s.recent.map((r) => option(r.tenant_id, orgName(r), r.used ? `Used ${relTime(r.used * 1000)}` : "")),
      option("new", "Another organization", "The company that invited you as a guest"));
    fieldBox.hidden = choice !== "new";
    const t = target();
    go.disabled = !t;
    go.textContent = t ? `Sign in to ${t.name}` : "Sign in";
  }
  async function submit() {
    const t = target();
    if (!t) return;
    // Sign-in can wait on a window for a while. Until it answers, a dialog that can't be dismissed covers
    // the page, so nothing is started in the organization being left. It is held (app.js dialogHeld), so
    // code still running from before can't close it or put another dialog in its place.
    const wait = showDialog(`Signing in to ${t.name}`,
      h("p", { class: "text" }, "Finish signing in using the window that opened. If you can't see it, it may be behind KratosForge. This closes when you're signed in or close that window."),
      [], null, { dismiss: false, hold: true });
    let result;
    try {
      result = await attempt(() => rpc("organization_switch", { tenant: t.tenant, domain: t.domain || "" }),
        "Couldn't sign in to that organization");
    } finally {
      releaseDialog(wait);  // app.js
    }
    if (!result) return;  // the engine kept the organization it had
    setSignedIn({ user: result.user, tenant: result.tenant, guest: result.guest, organization: result.guest ? orgName(result.current) : "" });
    Object.assign(state, { workspaces: null, openWorkspace: null });
    try { localStorage.removeItem("fd.ready.write"); } catch { /* */ }
    toast(result.guest ? `Signed in to ${orgName(result.current)} as a guest` : "Signed in to your own organization");
    render();
    loadWorkspaces();
  }
  draw();
  showDialog("Switch organization", h("div", { class: "org-dialog" },
    h("p", { class: "muted-text" }, "If another company invited you as a guest, sign in to its organization to see its Fabric workspaces. Your account stays the same."),
    list, fieldBox), [btn("Cancel", null, closeDialog, "tool"), go]);
  (choice === "new" ? field : list.querySelector("input:checked"))?.focus();
}

// Settings > Account: which organization sign-in goes to. Shown with preview features, and always
// when the account is a guest or IT fixed the organization, so nobody is left in one without knowing.
function organizationRow(org) {
  if (!org || !(previewShown() || org.guest || org.fixed)) return null;
  const name = org.current ? orgName(org.current) : "";
  const own = org.home_domain ? `Your own (${org.home_domain})` : "Your own";
  const title = h("span", {}, "Organization", " ", previewTag());
  if (org.fixed) {
    return settingRow(title, `${name || own}. IT chose this organization for sign-in. To change it, ask IT.`, null, "policy");
  }
  const help = org.current
    ? `${name}${org.current.domain && org.current.domain !== name ? ` (${org.current.domain})` : ""}. Workspaces, lakehouses and runs in Fabric now come from ${name}.`
    : `${own}. Guest of another company? Switch to its organization to see its workspaces.`;
  return settingRow(title, help, btn("Switch organization", null, switchOrganizationDialog, "tool outline"));
}

// ---------- account menu ----------

async function accountMenu(anchor) {
  const switcher = previewShown() && state.user ? await loadAccounts() : null;
  const here = switcher?.accounts?.find((a) => a.active);
  const items = !state.user
    ? [{ label: "Sign in", icon: "person", action: () => signIn().then((ok) => ok && render()) }]
    : here ? [{ info: `Working in ${here.organization} as ${here.username}` },
      ...switcher.accounts.filter((a) => !a.active).map((a) => ({ label: `Switch to ${a.username} (${a.organization})`, icon: "person", action: () => switchAccount(a) })),
      { label: "Add account", icon: "add", action: addAccount }]
      : [{ info: `Signed in as ${state.user}` }];
  items.push(
    previewShown() ? { label: "Profile", icon: "person", action: () => { profilePage.tab = "overview"; go("profile"); } } : null,
    { label: "Settings", icon: "settings", action: () => go("settings") },
    { label: "Help and user guide", icon: "help", action: () => invoke("open_doc", { page: "user-guide.md" }).catch(() => {}) },
    { label: "Report a problem", icon: "bug", action: reportProblem },
    { label: "What's new", icon: "rocket", action: () => showWhatsNew(true) },
    { label: "Check for updates", icon: "sync", action: checkForUpdates },
    { info: `KratosForge build ${state.build || "unknown"} · ${channelLabel()}` },
  );
  if (state.user) items.push(here ? { label: "Sign out of this account", icon: "signOut", action: signOutOfAccount }
    : { label: "Sign out", icon: "signOut", action: signOut });
  showMenu(anchor, items.filter(Boolean));
}

// ---------- account switcher (Preview): saved work accounts, one chosen (accounts_service.py) ----------
// Every token is for the chosen account; a schedule keeps the account it was made under. A switch drops answers
// still on their way for the last account (accountEpoch, app.js) and the Fabric view's sign-in, so nothing of one
// account is shown or used as another.

async function loadAccounts() {
  if (!previewShown() || !state.user) return (state.accounts = null);
  state.accounts = await rpc("accounts_list").catch(() => null);
  return state.accounts;
}

function loadAccountsOnce() {
  if (state.accounts !== undefined || !state.user || !previewShown()) return;
  state.accounts = null;
  loadAccounts().then((r) => { if (r) renderChrome(); });
}

function activeAccount() {
  return state.accounts?.accounts?.find((a) => a.active) || null;
}

// "Contoso · chris@contoso.com": in the app bar, in Prod and danger confirms, and on schedules.
function accountLine() {
  const a = activeAccount();
  return a ? `${a.organization} · ${a.username}` : "";
}

// The Fabric view never carries one account's session into another's. If it can't forget the last one, it stays
// closed and the person is told, rather than showing the old account's Fabric.
async function forgetFabricViewSignIn() {
  for (let tries = 0; tries < 2; tries++) {
    try { await invoke("fabric_view_sign_out"); return true; } catch { /* tried again once */ }
  }
  await invoke("fabric_view_hide").catch(() => {});
  toast("The Fabric view couldn't forget the last account's sign-in, so it may still show that account. Sign out in the Fabric view before you use it, or restart KratosForge.");
  return false;
}

// Account changes: the epoch goes up before the engine is asked, so nothing that answers in between is drawn for
// either account. These calls go through invoke, not rpc, so their own answer isn't dropped with the rest.
async function accountCall(method, params = {}) {
  accountEpoch++;
  return invoke("rpc", { method, params });
}

async function afterAccountChange(said) {
  accountEpoch++;
  const forgot = await forgetFabricViewSignIn();
  state.accounts = undefined;
  Object.assign(state, { openWorkspace: null, workspaces: null });
  const who = await attempt(() => rpc("sign_in"), "Sign-in failed");
  if (who) setSignedIn(who);
  if (forgot) toast(said);
  go("home");
}

async function switchAccount(a) {
  if (await attempt(() => accountCall("account_switch", { account: a.id }), "Not switched")) {
    await afterAccountChange(`Now working in ${a.organization} as ${a.username}. The Fabric view asks you to sign in again.`);
  }
}

async function addAccount() {
  const r = await attempt(() => accountCall("account_add"), "Account not added");
  const a = r?.accounts?.find((x) => x.active);
  if (a) await afterAccountChange(`Added ${a.username}. Now working in ${a.organization}.`);
}

async function signOutOfAccount() {
  const a = activeAccount();
  if (!(await confirmDialog("Sign out of this account?", `KratosForge forgets ${a?.username || "this account"}'s sign-in on this PC, in the app ` +
    "and in the Fabric views. Your other saved accounts stay signed in. Schedules that run as this account wait until it signs in again.",
  "Sign out"))) return;
  if (!(await attempt(() => accountCall("account_sign_out"), "Sign-out failed"))) return;
  accountEpoch++;
  await forgetFabricViewSignIn();
  Object.assign(state, { user: null, tenant: null, guest: false, organization: "", workspaces: null, openWorkspace: null, accounts: undefined });
  workspacesForAccount();
  toast("Signed out of that account. Choose another from the account menu, or sign in.");
  go("home");
}

function channelLabel() {
  return state.settings?.channel?.value === "preview" ? "Preview channel" : "Stable channel";
}

// ---------- Report a problem ----------

// Takes out what a public issue mustn't carry: tokens, keys, passwords, email addresses (a guest's too),
// the tenant's onmicrosoft.com and SharePoint names, the organization on OneDrive folders, the Windows user name in paths, and tenant,
// workspace and item ids. The same rules as the engine's
// redact.py; both are tested against app/tests/redact-cases.json.
function redactReport(text, level = "support") {
  const slash = "(?:\\\\\\\\|\\\\|/)+";
  const out = String(text)
    .replace(/-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----(?:[\s\S]*?-----END (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----|[\s\S]*)/g, "[removed]")
    .replace(/eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*/g, "[removed]")
    .replace(/(\bbearer\s+)[A-Za-z0-9._~+/=\-]{8,}/gi, "$1[removed]")
    .replace(/(\bauthorization\s*[:=]\s*basic\s+)[A-Za-z0-9+/=]{4,}/gi, "$1[removed]")
    .replace(/(\b(?:basic|Basic|BASIC)\s+)(?=[A-Za-z0-9+/]*(?:[0-9+/=]|[a-z][A-Z]))[A-Za-z0-9+/]{8,}={0,2}/g, "$1[removed]")
    .replace(/(\bsig=)[^&\s"'<>]+/gi, "$1[removed]")
    .replace(/\b(?:fdt|kfp)_[A-Za-z0-9_\-]{20,}/g, "[removed]")
    .replace(/(--(?:password|passwd|pwd)\s+)(?:"[^"\n]*"?|'[^'\n]*'?|[^\s"']+)/gi, "$1[removed]")
    .replace(/(\b(?:set-)?cookie\s*:(?![ \t]*\[removed\])[ \t]*)[^\r\n]+/gi, "$1[removed]")
    .replace(/([?&#]code=)[^&\s"'<>#]+/gi, "$1[removed]")
    .replace(/(?<=[a-z0-9+.\-])(:\/\/)[^/\s:@"'<>]+:[^@/\s"'<>]+@/gi, "$1[removed]@")
    .replace(/(?<=[a-z0-9+.\-])(?!(?:(?<=(?<![a-z0-9+.\-])abfs)|(?<=(?<![a-z0-9+.\-])abfss)|(?<=(?<![a-z0-9+.\-])wasb)|(?<=(?<![a-z0-9+.\-])wasbs)):\/\/[^/\s:@"'<>]+@(?:onelake\.(?:dfs|blob)\.fabric\.microsoft\.com(?=[/:?#\s"'<>]|$)|[a-z0-9\-]+\.(?:dfs|blob)\.core\.windows\.net(?=[/:?#\s"'<>]|$)))(:\/\/)[^/\s:@"'<>]+@/gi, "$1[removed]@")
    .replace(/https:\/\/(?:[A-Za-z0-9.\-]+\.webhook\.office\.com\/|outlook\.office(?:365)?\.com\/webhook(?:b2)?\/)[^\s"'<>]+/gi, "[removed]")
    .replace(/\/webhook(?:b2)?\/[^\s"'<>/]+@[^\s"'<>/]+\/IncomingWebhook\/[^\s"'<>]+/gi, "[removed]")
    .replace(/\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b/g, "[removed]")
    .replace(/(?<![A-Za-z0-9_~.\-])[A-Za-z0-9_~.\-]{3}\dQ~[A-Za-z0-9_~.\-]{31,34}(?![A-Za-z0-9_~.\-])/g, "[removed]")
    .replace(/\bAKIA[0-9A-Z]{16}\b/g, "[removed]")
    .replace(/(?<![A-Za-z0-9_\-])(?:sk-[A-Za-z0-9_\-]{20,}|AIza[0-9A-Za-z_\-]{35})/g, "[removed]")
    .replace(/\bdapi[0-9a-f]{32}(?:-\d+)?\b/g, "[removed]")
    .replace(/\bdose[0-9a-f]{32}\b/g, "[removed]")
    .replace(/\bglpat-[A-Za-z0-9_\-]{20,}(?:\.[A-Za-z0-9_\-]+)*/g, "[removed]")
    .replace(/\bnpm_[A-Za-z0-9]{36}\b/g, "[removed]")
    .replace(/(?:https?:\/\/)?\bhooks\.slack\.com\/(?:services|workflows|triggers)\/[^\s"'<>]+/gi, "[removed]")
    .replace(/\bH4sI[A-Za-z0-9+/_\-]{40,}={0,2}/g, "[removed]")
    .replace(/(\b(?:ocp-apim-)?subscription[_-]?key"?\s*[=:]\s*"?)[^\s"'&;,]+/gi, "$1[removed]")
    .replace(/("(?:client_secret|(?:set-)?cookie|password|passwd|(?:[a-z0-9]+[_-])*passphrase|pwd|accountkey|sharedaccesskey|(?:[a-z0-9]+[_-])*token|api[_-]?key|secret(?:[_-]?key)?)"\s*:\s*")(?:(?:[^"\\]|\\.)*(?=")|(?:[^"\\\n]|\\.)*)/gi, "$1[removed]")
    .replace(/('(?:client_secret|(?:set-)?cookie|password|passwd|(?:[a-z0-9]+[_-])*passphrase|pwd|accountkey|sharedaccesskey|(?:[a-z0-9]+[_-])*token|api[_-]?key|secret(?:[_-]?key)?)'\s*:\s*')(?:(?:[^'\\]|\\.)*(?=')|(?:[^'\\\n]|\\.)*)/gi, "$1[removed]")
    .replace(/((?:\b|(?<=_)(?=passphrase|token))(?:client_secret|password|passwd|passphrase|pwd|accountkey|sharedaccesskey|token|api[_-]?key|secret(?:[_-]?key)?)\s*[=:]\s*")(?:(?:[^"\\]|\\.)*(?=")|(?:[^"\\\n]|\\.)*)/gi, "$1[removed]")
    .replace(/((?:\b|(?<=_)(?=passphrase|token))(?:client_secret|password|passwd|passphrase|pwd|accountkey|sharedaccesskey|token|api[_-]?key|secret(?:[_-]?key)?)\s*[=:]\s*')(?:(?:[^'\\]|\\.)*(?=')|(?:[^'\\\n]|\\.)*)/gi, "$1[removed]")
    .replace(/\bxox[abposr]-[A-Za-z0-9\-]{10,}\b/g, "[removed]")
    .replace(/(?:\b|(?<=_)(?=passphrase|token))(client_secret|password|passwd|passphrase|pwd|accountkey|sharedaccesskey|token|api[_-]?key|secret(?:[_-]?key)?)("?\s*[=:]\s*"?)[^\s"'&;,]+/gi, "$1$2[removed]");
  if (level !== "support") return out;
  return out
    // As the engine's _EMAIL: a name or domain in any script, an apostrophe only between letters, and a run
    // with no address after it skipped whole. Whitespace is Python's \s (\x85 is one, BOM is not).
    .replace(/((?:[^\x00-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000@"'<>()\[\]{},;:\\/|=&?!*`^$~]|(?<=[\p{L}\p{N}])'(?=[\p{L}\p{N}]))+@[^\x00-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000@"'<>()\[\]{},;:\\/|=&?!*`^$~._%+#]+(?:\.[^\x00-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000@"'<>()\[\]{},;:\\/|=&?!*`^$~._%+#]+)+)|(?:[^\x00-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000@"'<>()\[\]{},;:\\/|=&?!*`^$~]|(?<=[\p{L}\p{N}])'(?=[\p{L}\p{N}]))+/gu, (m, address) => (address ? "[email]" : m))
    .replace(/\b(?=[a-z0-9.\-]{0,253}\.onmicrosoft\.(?:com|us|de|cn)\b)[a-z0-9][a-z0-9\-]*(?:\.[a-z0-9][a-z0-9\-]*)*(\.onmicrosoft\.(?:com|us|de|cn))\b/gi, "[tenant]$1")
    .replace(/(OneDrive - )([^\\/"'<>:\r\n]+)/g, "$1[organization]")
    .replace(/\b(?=[a-z0-9\-]{0,253}\.sharepoint\.(?:com|us|de|cn)\b)[a-z0-9][a-z0-9\-]*?(-my|-admin)?(\.sharepoint\.(?:com|us|de|cn))\b/gi, "[tenant]$1$2")
    .replace(/(\.sharepoint\.(?:com|us|de|cn)\/(?:sites|teams)\/)[^\/\s"'<>?#]+(?:(?: [^\/\s"'<>?#]+)+(?=[\/"'<>?#\r]|$))?/gim, "$1[site]")
    .replace(/(\/personal\/)[^\/\\\t-\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"'<>?#&]+/giu, "$1[user]")
    .replace(new RegExp(`([a-z]:${slash}(?:users|documents and settings)${slash})([^\\\\/"'<>\\r\\n]+)`, "gi"), "$1[user]")
    .replace(/(\/home\/|\/Users\/)([^\\/\s"'<>]+)/g, "$1[user]")
    .replace(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, "[id]");
}

function diagnostics() {
  const errors = activity.items.filter((i) => i.status === "error" || i.status === "failed").slice(0, 10);
  return [
    `KratosForge build: ${state.build || "unknown"} (${channelLabel()})`,
    `Engine Python: ${state.python || "unknown"}`,
    `Signed in: ${state.tenant ? "yes" : "no"}`,
    `Page: ${state.view}`,
    `Windows: ${navigator.userAgent}`,
    "",
    errors.length ? "Recent problems (newest first):" : "No recent problems in Activity.",
    ...errors.map((i) => `- ${new Date(i.at).toISOString()} ${i.title}${i.text ? `: ${i.text}` : ""}${i.details ? `\n    ${String(i.details).slice(0, 400).replace(/\n/g, "\n    ")}` : ""}`),
  ].map((line) => redactReport(line)).join("\n");
}

// With no support contact set by IT, Send opens a new issue on KratosForge's public GitHub repository, so
// the dialog says that before anything opens, and the diagnostics stay out unless the person adds them.
// An organization's own contact (support_url) gets them by default, as before.
function reportProblem() {
  const support = state.settings?.support_url?.value || "";
  const what = h("textarea", { rows: 3, placeholder: "What were you doing, and what went wrong?" });
  const info = h("textarea", { rows: support ? 9 : 3, class: "mono", readonly: true }, diagnostics());
  const add = h("input", { type: "checkbox" });
  add.checked = !!support;
  const report = () => redactReport(`${what.value.trim() || "(no description)"}${add.checked ? `\n\n${info.value}` : ""}`);
  const send = async () => {
    const text = report();
    if (support.startsWith("mailto:")) {
      // Mail apps cap a link's length; the full text is also on the clipboard.
      await copyText(text, "Report");
      openLink(`${support}${support.includes("?") ? "&" : "?"}subject=${encodeURIComponent("KratosForge problem")}&body=${encodeURIComponent(text.slice(0, 1500))}`);
    } else {
      await copyText(text, "Report");
      openLink(support || "https://github.com/KratosDataGod/KratosForge/issues/new");
    }
    closeDialog();
  };
  const details = "(no data, file contents, passwords, email addresses or IDs)";
  showDialog("Report a problem", h("div", { class: "setup" },
    support ? null : h("p", { class: "callout git-warn small", role: "note" },
      h("span", {}, h("strong", {}, "This opens a public issue on GitHub that anyone can read. "),
        "Don't write anything private, such as names, data or file contents.")),
    h("label", { class: "field" }, "What happened", what),
    support
      ? h("label", { class: "field" }, `Sent with it ${details}`, info)
      : [h("label", { class: "field" }, `Details you can add ${details}`, info),
        h("label", { class: "check" }, add, h("span", {}, "Add these details to the issue"))],
    h("p", { class: "muted-text small" }, support
      ? "Send copies all of this and opens your organization's support contact. Paste it there if it isn't filled in."
      : [h("strong", {}, "Open public issue"), " copies what you wrote and opens a new issue on GitHub. Paste it there."])),
  [btn("Copy only", null, () => copyText(report(), "Report"), "tool outline"), h("span", { class: "spacer" }),
    btn("Cancel", null, closeDialog, "tool outline"), btn(support ? "Send" : "Open public issue", null, send, "tool primary")]);
  // The warning is the dialog's description (describeDialog), read with its name. Start on Close, as
  // before, not on the checkbox showDialog would pick as the first input.
  document.querySelector("#dialog-root .dialog-head [aria-label=Close]")?.focus();
}

// ---------- Save support bundle (PB-062) ----------

// A zip for whoever is helping: the engine writes it (support_bundle.py) with every file redacted, to a
// folder the person picks. Nothing is sent from the app.
// What a bundle keeps on purpose, and where it should go (Chris, 2026-11-13): the same sentence is in
// CONTENTS.txt (support_bundle.KEPT), kept in step by a test.
const BUNDLE_KEPT = "Workspace, lakehouse, warehouse, table and notebook names, and the SQL that ran. "
  + "Send the bundle to your IT or support contact, not to a public forum or GitHub issue.";
const BUNDLE_FILES = {
  "about.json": "App and engine build, Python, Windows version, and where each setting comes from",
  "sidecar.log": "The last 2,000 lines of the engine's log",
  "sidecar.prev.log": "The last 2,000 lines of the engine's log from the run before",
  "app-crash.log": "When the app crashed, which build it was and where in the code",
  "agent.log": "The last 2,000 lines of the agent's log, on this server",
  "agent-crash.log": "Where the agent crashed, by file and function, on this server",
  "engine-crash.log": "Where the engine crashed, by file and function",
  "engine-crash.prev.log": "Older engine crash reports, set aside past 1 MB",
  "CONTENTS.txt": "What is in the zip and what was taken out",
};
const BUNDLE_MISSING = {
  "sidecar.log": "The engine hasn't written a log yet. CONTENTS.txt says so.",
};

function bundleRows(shown) {
  const rows = shown.files.map((f) => ({ name: f.name, what: BUNDLE_FILES[f.name] || "", size: sizeText(f.bytes) }));
  for (const name of shown.missing || []) {
    rows.push({ name, missing: true, what: BUNDLE_MISSING[name] || "Not on this PC. CONTENTS.txt says so.", size: "–" });
  }
  // CONTENTS.txt last, as drawn.
  return [...rows.filter((r) => r.name !== "CONTENTS.txt"), ...rows.filter((r) => r.name === "CONTENTS.txt")];
}

async function saveSupportBundle() {
  const shown = await attempt(() => rpc("support_bundle_preview"), "Couldn't read what a support bundle would hold");
  if (!shown) return;
  const rows = bundleRows(shown);
  const folder = h("input", { id: "sb-folder", class: "mono grow", readonly: true, value: shown.folder });
  const choose = btn("Choose folder…", "folderOpen", async () => {
    choose.disabled = true;  // one dialog at a time
    const chosen = await invoke("pick_folder", { start: folder.value || null })
      .catch((e) => { toast(friendlyError(e).text, true); return null; })
      .finally(() => { choose.disabled = false; });
    if (chosen) { folder.value = chosen; problem.replaceChildren(); problem.hidden = true; }
  }, "tool outline", { type: "button" });
  const contents = h("pre", { class: "mono small", hidden: true }, shown.contents);
  const toggle = btn("Show CONTENTS.txt", null, () => {
    contents.hidden = !contents.hidden;
    toggle.setAttribute("aria-expanded", String(!contents.hidden));
    toggle.textContent = contents.hidden ? "Show CONTENTS.txt" : "Hide CONTENTS.txt";
  }, "tool outline", { type: "button", "aria-expanded": "false" });
  const problem = h("div", { class: "callout git-warn small", role: "alert", hidden: true });
  const save = btn("Save", null, async () => {
    save.disabled = true;
    try {
      const res = await rpc("support_bundle_save", { folder: folder.value });
      closeDialog();
      toast(`Saved ${res.name} in ${res.folder}.`, false, {
        log: true, title: `Support bundle saved to ${res.folder}`, action: { label: "Show in folder", run: () => rpc("support_bundle_reveal", { path: res.path }).catch((e) => toast(friendlyError(e).text, true)) },
      });
    } catch (e) {
      problem.replaceChildren(h("span", { class: "pill-s fail" }, "Not saved"), " ", friendlyError(e).text);
      problem.hidden = false;
      save.disabled = false;
    }
  }, "tool primary");
  const anyMissing = rows.some((r) => r.missing);
  showDialog("Save support bundle", h("div", { class: "setup bundle" },
    h("p", {}, "A zip for whoever is helping you with a problem. Nothing is sent from KratosForge: you choose where it's saved and who gets it."),
    h("h3", {}, "What's in it"),
    h("table", { class: "vars bundle-files" },
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "File"), h("th", { scope: "col" }, "What it is"), h("th", { scope: "col", class: "num" }, "Size"))),
      h("tbody", {}, rows.map((r) => h("tr", {},
        h("td", { class: "name" }, r.name),
        h("td", {}, r.missing ? [h("span", { class: "pill-s wrn" }, "Not on this PC"), " "] : null, r.what),
        h("td", { class: "num" }, r.size))))),
    h("p", { class: "muted-text small" }, anyMissing
      ? "Save still works: about.json and CONTENTS.txt are always there. Other settings show their values, with the same details taken out."
      : "Other settings show their values, with the same details taken out."),
    h("h3", {}, "Taken out of every file"),
    h("ul", {},
      h("li", {}, "Tokens, keys and passwords"),
      h("li", {}, "Email addresses and user names in paths"),
      h("li", {}, "Tenant, workspace and item ids"),
      h("li", {}, "Settings that hold a secret, such as a connection string, show only whether they're set")),
    h("p", { class: "muted-text small" }, "No table data, notebook contents or sign-in cache is read."),
    h("h3", {}, "Kept, so whoever helps can find the problem"),
    h("p", {}, BUNDLE_KEPT),
    h("div", {}, toggle), contents,
    h("h3", {}, "Where it's saved"),
    h("label", { class: "field", for: "sb-folder" }, "Folder"),
    h("div", { class: "row" }, folder, window.__TAURI__?.core ? choose : null),
    h("p", { class: "muted-text small" }, "Saved as ", h("span", { class: "mono" }, "fabric-desktop-support-….zip"),
      "."),
    problem),
  [btn("Cancel", null, closeDialog, "tool outline"), save]);
}

// The policy file's SHA-256 and its last change (policy_watch.py, #1670), for IT to compare with the
// hash of the file they pushed (Get-FileHash). Shown only when there is a file.
function policyRecordRows(r) {
  if (!r?.sha256) return null;
  const when = r.changed_at ? dateTimeText(r.changed_at) : "";
  const how = r.first ? `First seen ${when}` : `Last changed ${when}`;
  return [
    h("dt", {}, "Its SHA-256"), h("dd", { class: "mono" }, r.sha256),
    h("dt", {}, "Changes"), h("dd", {}, r.managed === false
      ? `${how}, while the account signed in to this PC could change the file: not the way IT pushes it. Compare the SHA-256 with the file IT shipped. The audit log has each change.`
      : `${how}. The audit log has each change.`),
  ];
}

// ---------- Check for updates ----------

// What a manual update check found (check_for_update): "newer" offers Install and restart; every
// other kind offers only the channel's release page.
function updateCheckResult(report) {
  const short = (c) => c.slice(0, 7);
  const { commit, latest } = report;
  const channel = latest.channel === "preview" ? "Preview" : "Stable";
  if (!commit) return { kind: "local", text: "This is a local build, so it doesn't update itself." };
  if (!latest.commit) return { kind: "error", text: `Couldn't check the ${channel} channel: ${latest.error}` };
  if (latest.refused) return { kind: "error", text: latest.refused };
  if (latest.commit === commit) return { kind: "current", text: `You're up to date. The ${channel} channel has nothing newer than this build.` };
  if (report.auto_update === false) {
    return { kind: "managed", text: `Build ${short(latest.commit)} is out. Your organization rolls out new builds, so ask IT for it.` };
  }
  return { kind: "newer", text: `Build ${short(latest.commit)} is out. Install it now: KratosForge downloads it, ` +
    "saves the open notebook, closes and starts the new build." };
}

// The startup update on demand (account menu, Settings): this build next to the channel's newest,
// installed through the same checked download and hand-over as at startup (update_app), or
// downloaded by hand from the channel's release page.
async function checkForUpdates() {
  const short = (c) => (c ? c.slice(0, 7) : "unknown");
  const show = (lines, actions) => showDialog("Check for updates", h("div", { class: "setup" }, lines), actions);
  show([h("p", {}, "Checking for a newer build…")], []);
  let report;
  try {
    report = await invoke("check_for_update");
  } catch (err) {
    show([h("p", { class: "error-text" }, String(err))],
      [btn("Try again", null, checkForUpdates, "tool outline"), btn("Close", null, closeDialog, "tool primary")]);
    return;
  }
  const { latest } = report;
  const result = updateCheckResult(report);
  const facts = h("dl", { class: "about" },
    h("dt", {}, "This build"), h("dd", {}, report.commit ? short(report.commit) : state.build || "local build"),
    h("dt", {}, `Latest on ${latest.channel === "preview" ? "Preview" : "Stable"}`), h("dd", {}, short(latest.commit)));
  const manual = btn("Download manually", "arrowDownload", () => openLink(latest.page), "tool outline");
  const note = h("p", { class: "muted-text small" }, result.kind === "newer"
    ? "Running cells stop. Or download kratosforge.exe from the release page and run it in place of this one."
    : result.kind === "current" ? "" : "You can download kratosforge.exe from the channel's release page and run it in place of this one.");
  if (latest.note) note.prepend(`${latest.note} `);
  const text = h("p", { class: result.kind === "error" ? "error-text" : "" }, result.text);
  if (result.kind !== "newer") {
    show([facts, text, note.textContent ? note : null], [
      result.kind === "error" ? btn("Try again", null, checkForUpdates, "tool outline") : null,
      latest.page ? manual : null, h("span", { class: "spacer" }), btn("Close", null, closeDialog, "tool primary")].filter(Boolean));
    return;
  }
  const install = btn("Install and restart", "arrowDownload", async () => {
    install.disabled = true;
    later.disabled = true;
    try {
      if (await installUpdate(latest.commit, (label) => { install.lastChild.textContent = label; },
        (note) => { text.textContent = note; })) return;
      install.lastChild.textContent = "Install and restart";
    } catch (err) {
      text.className = "error-text";
      text.textContent = `Update to build ${short(latest.commit)} failed: ${err} You are still on ${short(report.commit)}.`;
      install.lastChild.textContent = "Try again";
    }
    install.disabled = later.disabled = false;
  }, "tool primary");
  const later = btn("Later", null, closeDialog, "tool outline");
  show([facts, text, note], [manual, h("span", { class: "spacer" }), later, install]);
}

// update_app's log line when the channel moved on since the person agreed to a build: the build
// they saw, then the one installed instead.
const REPLACED_BUILD = /^Build (\w{7}) was replaced on the update channel by build (\w{7})/;

// Saves the open notebook, then downloads the build and hands over to it, the same checked
// download as at startup (update_app). False when the notebook wasn't saved; throws when the
// update failed. setLabel shows how far the download is; setNote, when given, says when a newer
// build replaced the one shown.
async function installUpdate(commit, setLabel, setNote) {
  if (state.notebook?.dirty && !(await saveNotebook())) return false;
  setLabel("Downloading…");
  const unlisten = await window.__TAURI__.event.listen("component-log", (e) => {
    const moved = REPLACED_BUILD.exec(e.payload);
    if (moved && setNote) setNote(`Installing build ${moved[2]}, which replaced build ${moved[1]} on the channel.`);
    const m = /^progress (\d+)/.exec(e.payload);
    if (m) setLabel(m[1] === "100" ? "Restarting…" : `Downloading… ${m[1]}%`);
  });
  try {
    await invoke("update_app", { commit });
    setLabel("Restarting…");  // the new build takes over
    return true;
  } finally {
    unlisten();
  }
}

// ---------- New build banner ----------

// While the app is open, the same check as Check for updates (the channel's version.json, nothing
// else sent) every 4 hours. A newer build shows a banner below the top bar and a bell entry; Later
// hides the banner for that build only. Off in Settings > Updates, or with preview features hidden.
const UPDATE_WATCH_OFF = "fd.updatewatch.off";
const UPDATE_WATCH_LATER = "fd.updatewatch.later";
const UPDATE_WATCH_MS = 4 * 60 * 60 * 1000;
const updateWatch = { timer: null, notice: null, checkedAt: null, busy: false };

function updateWatchOn() {
  try { return localStorage.getItem(UPDATE_WATCH_OFF) !== "1"; } catch { return true; }
}

// What the banner says about a check_for_update report: null unless the channel has a newer build.
// A PC whose organization rolls out builds hears it's out but gets no install.
function updateNotice(report) {
  const result = updateCheckResult(report);
  if (result.kind !== "newer" && result.kind !== "managed") return null;
  const short = (c) => c.slice(0, 7);
  const channel = report.latest.channel === "preview" ? "Preview" : "Stable";
  return {
    kind: result.kind, commit: report.latest.commit, page: report.latest.page || "",
    title: result.kind === "newer" ? "A new KratosForge build is ready." : `Build ${short(report.latest.commit)} is out.`,
    text: result.kind === "newer"
      ? `Build ${short(report.latest.commit)} is out on ${channel} (you're on ${short(report.commit)}). Restarting saves your open notebook and stops running cells.`
      : "Your organization rolls out KratosForge updates, so ask IT when it reaches you.",
  };
}

function scheduleUpdateWatch() {
  clearTimeout(updateWatch.timer);
  updateWatch.timer = setTimeout(watchForUpdates, UPDATE_WATCH_MS);
}

async function watchForUpdates() {
  scheduleUpdateWatch();
  if (!updateWatchOn() || !previewShown() || !state.commit) return;
  let report;
  try {
    report = await invoke("check_for_update");
  } catch {
    return;  // offline or no Python: the next check tries again, and Check for updates says why
  }
  updateWatch.checkedAt = new Date();
  updateWatch.notice = updateNotice(report);
  const n = updateWatch.notice;
  if (n && !activity.items.some((i) => i.id === `update:${n.commit}`)) {
    logActivity({ id: `update:${n.commit}`, status: "update", notice: true, update: true,
      title: n.kind === "newer" ? `Update ready: build ${n.commit.slice(0, 7)}` : n.title, text: n.text });
  }
  renderUpdateBanner();
}

function updateLater() {
  try { return localStorage.getItem(UPDATE_WATCH_LATER) || ""; } catch { return ""; }
}

function renderUpdateBanner() {
  const root = document.getElementById("update-root");
  if (!root) return;
  const n = updateWatch.notice;
  if (!n || !updateWatchOn() || !previewShown() || n.commit === updateLater()) {
    if (root.childElementCount) { root.replaceChildren(); placeFabricView(); }
    return;
  }
  const later = () => {
    try { localStorage.setItem(UPDATE_WATCH_LATER, n.commit); } catch { /* hidden until the app restarts */ }
    updateWatch.notice = null;
    renderUpdateBanner();
  };
  const text = h("div", { class: "grow" }, h("b", {}, n.title), " ", n.text);
  const actions = [];
  if (n.page) actions.push(btn("Release notes", null, () => openLink(n.page), "tool link small"));
  if (n.kind === "newer") {
    const restart = btn("Restart to update", "arrowDownload", async () => {
      restart.disabled = true;
      try {
        if (await installUpdate(n.commit, (label) => { restart.lastChild.textContent = label; },
          (note) => { text.replaceChildren(h("b", {}, note)); })) return;
        restart.lastChild.textContent = "Restart to update";
      } catch (err) {
        text.replaceChildren(h("b", { class: "error-text" }, `Update to build ${n.commit.slice(0, 7)} failed: ${err}`),
          " You are still on this build. Check for updates in the account menu can try again.");
        restart.lastChild.textContent = "Try again";
      }
      restart.disabled = false;
    }, "tool primary small");
    actions.push(btn("Later", null, later, "tool outline small"), restart);
  } else {
    actions.push(btn("Dismiss", null, later, "tool outline small"));
  }
  root.replaceChildren(h("div", { class: "update-banner", role: "status" }, icon("arrowDownload", 18), text, ...actions));
  placeFabricView();
}

// ---------- What's new ----------

// Whether this PC has started KratosForge before: the build it last announced (or, on its first
// start, quietly marked) is kept in fd.whatsnew.seen. Unreadable storage counts as an earlier start.
function whatsNewSeen() {
  try { return !!localStorage.getItem("fd.whatsnew.seen"); } catch { return true; }
}

// After an update, the release notes of the build now running, once. From the account menu,
// whenever asked. Below the notes, everything that reached main in the 30 days before the build
// (version.json "history", newest first): the 10 newest show, the rest behind Show more.
function showWhatsNew(asked = false) {
  const release = state.release?.commit && state.release.commit === state.commit ? state.release : null;
  const notes = release?.notes || "";
  let seen = "";
  try { seen = localStorage.getItem("fd.whatsnew.seen") || ""; } catch { /* show it */ }
  if (!asked && (!notes || !state.commit || seen === state.commit)) return;
  try { localStorage.setItem("fd.whatsnew.seen", state.commit || ""); } catch { /* shown again next time */ }
  const { lines, items } = whatsNewItems(notes, release?.history);
  const repo = "https://github.com/KratosDataGod/KratosForge";
  const day = (d) => {
    const [y, m, dd] = String(d || "").split("-").map(Number);
    return y ? dateText(new Date(y, m - 1, dd)) : "";
  };
  const item = (i) => h("li", {}, h("span", {}, i.title),
    h("span", { class: "muted-text small" }, day(i.date),
      i.pr ? [i.date ? " · " : "", h("a", { href: "#", class: "learn-more", onclick: (e) => { e.preventDefault(); openLink(`${repo}/pull/${i.pr}`); } }, `#${i.pr}`)] : null));
  const list = h("ul", { class: "whatsnew whatsnew-history" }, items.slice(0, 10).map(item));
  const more = items.length > 10 ? btn(`Show ${items.length - 10} more`, null, () => {
    list.append(...items.slice(10).map(item));
    more.remove();
  }, "tool link small whatsnew-more") : null;
  showDialog("What's new in KratosForge", h("div", { class: "setup" },
    lines.length ? h("ul", { class: "whatsnew" }, lines.map((l) => h("li", {}, l))) : null,
    items.length ? [h("b", {}, "New in the last 30 days"), h("div", { class: "whatsnew-scroll" }, list), more] : null,
    !lines.length && !items.length ? h("p", {}, "No notes for this build.") : null,
    h("p", { class: "muted-text small" }, `Build ${state.build || "unknown"} · ${channelLabel()}. `, learnMore("updates", "About updates"),
      " · ", h("a", { href: "#", class: "learn-more", onclick: (e) => { e.preventDefault(); openLink(repo); } }, "KratosForge on GitHub"))),
  [btn("Got it", null, closeDialog, "tool primary")]);
}

// ---------- The forge splash ----------

// The full-window forge: the emblem strikes the anvil, sparks fly, embers rise behind the
// lettering. The new name and each update use it. Button, Escape or Enter closes it. It follows
// Living Experience when it opens: Professional, Subtle or Windows' reduced motion show it still, and with
// Forge sparks off no sparks fly and no embers rise. Returns the button so the caller can focus it
// once it is on screen.
function forgeSplash({ kicker, tag, body, link, extra, done }) {
  // Sparks leave the anvil once; embers keep rising behind the name. Spread is fixed, not random,
  // so every start looks the same.
  const sparks = Array.from({ length: 14 }, (_, i) => h("span", { class: "splash-spark",
    style: `--a:${-160 + i * (140 / 13)}deg;--d:${90 + (i * 37) % 70}px;--t:${0.5 + (i % 4) * 0.08}s` }));
  const embers = Array.from({ length: 26 }, (_, i) => h("span", { class: "splash-ember",
    style: `--x:${(i * 41) % 100}%;--s:${2 + (i % 3)}px;--dur:${5 + (i * 7) % 6}s;--delay:${-((i * 13) % 50) / 10}s;--drift:${(i % 2 ? 1 : -1) * (10 + (i * 11) % 30)}px` }));
  const enter = btn("Enter the forge", null, done, "splash-go");
  // Decided once, from the chosen level and not the load drop, so a busy start doesn't stop it halfway.
  const still = systemReducesMotion() || chosenMotionLevel() < 2;
  const sparksOn = motionSetting("motion_sparks", true) === true;
  const look = ["overlay splash", still && "splash-still", !sparksOn && "splash-nosparks"];
  const overlay = h("div", { class: look.filter(Boolean).join(" "), role: "dialog", "aria-modal": "true",
    "aria-labelledby": "splash-title", "aria-describedby": "splash-text",
    onkeydown: (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(); }
    } },
    h("div", { class: "splash-embers", "aria-hidden": "true" }, embers),
    h("div", { class: "splash-stage" },
      h("div", { class: "splash-anvil", "aria-hidden": "true" },
        h("span", { class: "splash-ring" }),
        sparks,
        h("img", { class: "splash-emblem", src: "wolf-forge-emblem.png", width: 128, height: 128, alt: "" })),
      h("h1", { id: "splash-title", class: "splash-title" },
        h("span", { class: "splash-old" }, kicker),
        h("img", { class: "splash-letters", src: "kratosforge-lettering.png", width: 800, height: 117, alt: "KratosForge" })),
      h("p", { class: "splash-tag" }, tag),
      body,
      h("div", { class: "splash-actions" }, enter,
        h("a", { href: "#", class: "splash-link", onclick: (e) => { e.preventDefault(); link.run(); } }, link.label)),
      extra || null));
  document.getElementById("dialog-root").replaceChildren(overlay);
  return enter;
}

// ---------- The new name ----------

// Fabric Desktop became KratosForge. The first start after that update shows the forge, once;
// then() runs when it closes (What's new waits behind it). From the command palette, whenever
// asked. Returns whether it showed, so the start can show the update splash instead.
const RENAME_SEEN = "fd.rename.kratosforge.seen";

function showRenameSplash(then = () => {}, asked = false) {
  let seen = false;
  try { seen = localStorage.getItem(RENAME_SEEN) === "1"; } catch { /* show it */ }
  if (seen && !asked) return false;
  try { localStorage.setItem(RENAME_SEEN, "1"); } catch { /* shown again next start */ }
  // A first start on this PC is an install, not an update: someone new never knew the old name and
  // has nothing "where you left it", so it stays quiet, as the update splash does. Every start after
  // the first has fd.whatsnew.seen (showUpdateSplash keeps it).
  if (!asked && !whatsNewSeen()) return false;
  const done = () => { closeDialog(); then(); };
  forgeSplash({
    kicker: [h("s", {}, "Fabric Desktop"), " is now"],
    tag: "Same engine. Same projects. Forged for what's next.",
    body: h("p", { id: "splash-text", class: "splash-text" },
      "Everything you built is where you left it: notebooks, metadata projects, schedules, your sign-in and settings. " +
      "Only the name and the look changed."),
    link: { label: "What changed and what didn't",
      run: () => attempt(() => invoke("open_doc", { page: "kratosforge.md" }), "Could not open the guide") },
    done,
  }).focus();
  return true;
}

// ---------- After an update ----------

// The first start on a new build shows the forge with what's new since the build this PC ran
// before, once; a new install shows nothing. Turned off in Settings > Updates, the plain What's
// new dialog shows instead. Shares What's new's "seen" mark, so only one of them shows. From the
// command palette, whenever asked.
const UPDATE_SPLASH_OFF = "fd.updatesplash.off";

function updateSplashOn() {
  try { return localStorage.getItem(UPDATE_SPLASH_OFF) !== "1"; } catch { return true; }
}

function showUpdateSplash(asked = false) {
  if (!asked && !updateSplashOn()) { showWhatsNew(); return false; }
  const release = state.release?.commit && state.release.commit === state.commit ? state.release : null;
  let seen = "";
  try { seen = localStorage.getItem("fd.whatsnew.seen") || ""; } catch { /* show it */ }
  const { lines, items } = whatsNewItems(release?.notes, release?.history);
  if (!asked && (!state.commit || seen === state.commit || (!lines.length && !items.length))) return false;
  // A first start on this PC is an install, not an update: nothing to announce.
  if (!asked && !seen) {
    try { localStorage.setItem("fd.whatsnew.seen", state.commit); } catch { /* checked again next start */ }
    return false;
  }
  try { localStorage.setItem("fd.whatsnew.seen", state.commit || ""); } catch { /* shown again next time */ }
  const news = updateHighlights(lines, items, seen === state.commit ? "" : seen);
  const shown = news.slice(0, 5);
  const off = h("input", { type: "checkbox", checked: updateSplashOn() ? true : null,
    onchange: (e) => { try { localStorage.setItem(UPDATE_SPLASH_OFF, e.target.checked ? "0" : "1"); } catch { /* kept for this start */ } } });
  forgeSplash({
    kicker: `Updated to build ${state.build || "unknown"}`,
    tag: "Fresh from the forge.",
    body: h("div", { id: "splash-text", class: "splash-text splash-news" },
      shown.length ? h("ul", {}, shown.map((t) => h("li", {}, t))) : h("p", {}, "Fixes and polish. Everything you built is where you left it."),
      news.length > shown.length ? h("p", { class: "splash-more" }, `and ${news.length - shown.length} more`) : null),
    link: { label: "See everything new", run: () => { closeDialog(); showWhatsNew(true); } },
    extra: h("label", { class: "splash-optout" }, off, "Show this after every update"),
    done: closeDialog,
  }).focus();
  return true;
}

// What reached this PC with the update, newest first: the build's own notes, then each change
// since the build it ran before (history down to that commit). Without that build in the month's
// history, the newest change stands in for the list.
function updateHighlights(lines, items, since) {
  const at = since ? items.findIndex((i) => i.commit === since) : -1;
  const fresh = (at >= 0 ? items.slice(0, at) : items.slice(0, 1)).map((i) => i.title.trim());
  return [...new Set([...lines, ...fresh])];
}

// The build's own notes, unless they only repeat the newest history item (on Preview the notes
// are the last pull request's title), and the month's history, newest first.
function whatsNewItems(notes, history) {
  const items = (Array.isArray(history) ? history : []).filter((i) => i && typeof i.title === "string" && i.title.trim());
  let lines = String(notes || "").split(/\r?\n/).map((l) => l.replace(/^[-*]\s*/, "").trim()).filter(Boolean);
  if (lines.length === 1 && items.length && lines[0] === items[0].title.trim()) lines = [];
  return { lines, items };
}

// ---------- Settings page ----------

const MOTION_LEVEL_HELP = ["No decorative effects. Progress, results and errors still show as text and bars.",
  "Quick page and panel transitions, and a short reveal when you earn an achievement. Everyday work stays plain. Recommended.",
  "Adds the wolf on your runs, sparks when work succeeds and the forge strike on deploy.",
  "The same moments with more character: extra sparks, halftone and offset rings."];
const MOTION_FAMILIES = [["motion_wolf", "Wolf animations", "The wolf on run progress, its arrival, the Wolf Run after long work, and the navy wolf on work in Fabric or with a remote."],
  ["motion_sparks", "Forge sparks", "Sparks when work succeeds, the anvil strike after a deployment or promote, the ember when something fails."],
  ["motion_ambient", "Running indicators", "The glow on a running cell, the flow into a running pipeline step, the ring when work starts."]];
// Achievement celebrations (on by default) shows only while Profile (a Preview feature) can
// award something; a switch that does nothing would only confuse.
const MOTION_ACHIEVEMENTS = ["motion_achievements", "Achievement celebrations",
  "A short reveal on the message when Profile awards you an achievement. On unless you turn it off."];
const motionFamilies = () => (previewShown() ? [...MOTION_FAMILIES, MOTION_ACHIEVEMENTS] : MOTION_FAMILIES);

function motionSettingsCard(s, locked) {
  const level = s.motion_level.value;
  const source = (key) => (s[key]?.source === "policy" ? "policy" : null);
  const save = async (changes) => { if (await saveSettings(changes)) render(); };
  const levelRow = (n) => h("label", { class: `choice-row${level === n ? " selected" : ""}` },
    h("input", { type: "radio", name: "motion_level", value: String(n), checked: level === n ? true : null,
      disabled: locked("motion_level") ? true : null, onchange: () => save({ motion_level: n }) }),
    h("span", {}, h("b", {}, `${MOTION_LEVELS[n]}${n === 1 ? " (default)" : ""}`), h("span", { class: "muted-text small" }, MOTION_LEVEL_HELP[n])));
  const toggle = (key, label, on, disabled) => h("label", { class: "switch" },
    h("input", { type: "checkbox", checked: on ? true : null, disabled: disabled || locked(key) ? true : null, "aria-label": label,
      onchange: (e) => save({ [key]: e.target.checked }) }),
    h("span", {}, on ? "On" : "Off"));
  const reduced = reducedMotion() && s.motion_follow_system?.value !== false;
  const choice = (key) => {
    const [title, help, options] = LAYOUT_CHOICES[key];
    const now = layoutChoice(key);
    return settingRow(title, help, h("div", { class: "seg", role: "group", "aria-label": title }, options.map(([value, label]) =>
      h("button", { class: now === value ? "on" : "", "aria-pressed": String(now === value), disabled: locked(key) ? true : null,
        onclick: () => now !== value && save({ [key]: value }) }, label))), source(key));
  };
  const layoutKeys = Object.keys(LAYOUT_CHOICES).filter((key) => key !== "ui_color_mode");
  // Appearance stays open. Layout and Living Experience are set once and rarely changed, so each folds
  // to one line (WR-549).
  return [h("section", { class: "card pad motion-settings" }, h("h2", {}, "Appearance"),
    typeof skinChooser === "function" && previewShown() ? skinChooser(locked) : null,  // skins.js
    previewShown() || source("ui_color_mode") ? choice("ui_color_mode") : null),
  settingsFold("settings.layout", "Layout", s, layoutKeys, [
    h("p", { class: "muted-text small" }, "How much every page shows. Nothing is removed: what you tuck away is one click from where it was."),
    layoutKeys.map(choice)], "layout-settings"),
  settingsFold("settings.living", "Living Experience", s,
    ["motion_level", "motion_follow_system", ...motionFamilies().map(([key]) => key)], [
    h("p", { class: "muted-text small" }, "Quiet while you work, epic when you achieve. Effects only follow real work as it finishes; they never delay a run, take focus or cover your code. ",
      reduced ? h("b", {}, "Still now: Windows asks apps to reduce motion. ") : null, learnMore("motion-and-effects")),
    h("div", { class: "choices motion-levels", role: "radiogroup", "aria-label": "Experience mode" }, [0, 1, 2, 3].map(levelRow)),
    source("motion_level") ? h("div", { class: "setting-source" }, SOURCE_TEXT.policy) : null,
    motionFamilies().map(([key, label, help]) => {
      const from = key === "motion_achievements" ? 1 : 2;  // achievements play from Subtle, the rest from Heroic
      return settingRow(label, level < from ? `${help} ${from === 1 ? "Plays at Subtle and above." : "Plays at Heroic and Legendary."}` : help,
        toggle(key, label, s[key]?.value ?? true, level < from), source(key));
    }),
    settingRow("Respect Windows' reduced-motion setting",
      "When Windows' Animation effects are off, KratosForge shows no motion. Untick to keep the level you chose anyway.",
      toggle("motion_follow_system", "Respect Windows' reduced-motion setting", s.motion_follow_system?.value !== false), source("motion_follow_system")),
    h("div", { class: "row" }, btn("Preview effects", "play", showMotionGallery, "tool outline"))], "living-settings")];
}

// A Settings group folded to its title line, closed until opened and remembered like Home's folds
// (foldable). Folded, its settings aren't drawn. When IT's policy or an environment variable sets one
// of them, the title line says so, so nobody has to open it to find out.
function settingsFold(id, title, s, keys, body, cls = "") {
  const fixed = keys.some((key) => fixedBy(s, key) !== null);
  const box = foldable(id, h("h2", {}, title), body, { start: true, cls: `card pad settings-fold ${cls}`.trim() });
  if (fixed) {
    // Beside the heading, not in it, so the heading stays the group's name; the button is described by it.
    const noteId = `fold-note-${id.replace(/\W/g, "-")}`;
    box.querySelector(":scope > .fold-head").append(h("span", { class: "muted-text small fold-locked", id: noteId }, "Your organization sets some of these"));
    box.querySelector(":scope > .fold-head .fold-toggle").setAttribute("aria-describedby", noteId);
  }
  return box;
}

// Settings > Living Experience > Preview effects: each effect on a sample, at the level and switches
// in force now, and Energy Flow on a real three-step pipeline run on this PC.
function showMotionGallery() {
  const stats = h("p", { class: "muted-text small", "aria-live": "polite" });
  const showStats = () => {
    const d = motionDiagnostics();
    const played = Object.values(d.played).reduce((a, b) => a + b, 0);
    stats.textContent = `Level now: ${d.level} ${MOTION_LEVELS[d.level]}${d.level !== d.chosen ? ` (you chose ${d.chosen})` : ""}. `
      + `${played} ${played === 1 ? "effect" : "effects"} played.`;
  };
  const sample = (label, cls = "ok") => h("span", { class: `motion-sample ${cls}` }, label);
  const row = (name, help, target, play) => h("div", { class: "motion-demo" },
    h("div", {}, h("b", {}, name), h("div", { class: "muted-text small" }, help)), h("div", { class: "motion-target" }, target),
    btn("Play", "play", () => { play(); setTimeout(showStats, 50); }, "tool small"));
  const spark = sample("Succeeded");
  const failed = sample("Failed", "bad");
  const run = h("button", { class: "tool outline small", tabindex: "-1", "aria-hidden": "true" }, "Run all");
  const deployed = sample("Deployed 4 steps.");
  const passed = sample("Ready: no errors or warnings");
  const lane = h("span", { class: "motion-lane" }, "Kernel idle");
  const award = sample("Achievement earned: First Flame");
  const trackHost = h("span", { class: "motion-track" });
  const remoteHost = h("span", { class: "motion-track" });
  const flowHost = h("div", { class: "motion-flow" });
  const flowNote = h("span", { class: "muted-text small" });
  let flowing = false;
  const runPipeline = async () => {
    if (flowing) return;
    flowing = true;
    flowHost.replaceChildren();
    const flow = pipelineFlow(flowHost);
    const started = await attempt(() => rpc("pipeline_run_start", { text: MOTION_SAMPLE_PIPELINE }), "Sample pipeline didn't start");
    if (!started?.ok) { flowing = false; flowNote.textContent = started?.problems?.[0]?.message || ""; return; }
    forgeEvent("pipeline.started", flowHost.closest(".motion-demo")?.querySelector("button"));
    for (;;) {
      const st = await rpc("pipeline_run_status", { run_id: started.run_id, values: false }).catch(() => null);
      if (!st || !flowHost.isConnected) break;
      flow.update(st);
      const ok = st.counts?.succeeded || 0;
      flowNote.textContent = st.state === "running" || st.state === "pending" ? `Running on this PC: ${ok} succeeded so far`
        : `${st.state[0].toUpperCase()}${st.state.slice(1)}: ${ok} of ${st.activities?.length || 0} activities succeeded`;
      if (st.state !== "running" && st.state !== "pending") {
        forgeEvent(st.state === "succeeded" ? "pipeline.succeeded" : "pipeline.failed", flowNote);
        announce(`Sample pipeline ${st.state}`);
        break;
      }
      await new Promise((r) => setTimeout(r, 300));
    }
    flowing = false;
    showStats();
  };
  const body = h("div", { class: "motion-gallery" },
    h("p", { class: "muted-text small" }, "Each effect plays on a sample at the level and switches set now. The samples are not real work, except the pipeline, "
      + "which runs a three-step sample (two short waits and a variable) on this PC and is kept in this PC's local pipeline run history. Nothing goes to Fabric."),
    row("Forge Spark", "A cell, query, save, model build or Git push succeeded.", spark, () => forgeEvent("notebook.cell.succeeded", spark)),
    row("Controlled Failure", "Something failed. The red label is there from the first frame.", failed, () => forgeEvent("notebook.cell.failed", failed)),
    row("Pulse", "Run all started.", run, () => forgeEvent("notebook.run.started", run)),
    row("Wolf track and arrival", "Run all: the wolf sits at the share of cells done (sample: 4 steps).", trackHost, () => {
      if (trackHost.childElementCount) return;
      const t = wolfTrack(() => trackHost, "Sample run", "Step", "on this PC");
      let i = 0;
      t.set(0, 4);
      const tick = setInterval(() => { i += 1; if (i < 4) t.set(i, 4); else { clearInterval(tick); t.set(4, 4); t.arrive(); } }, 450);
    }),
    row("Wolf Run", "A cell that ran 10 s or more succeeded.", lane, () => forgeEvent("notebook.long.succeeded", lane)),
    row("Navy wolf", "Work in Fabric or with a remote that has no measure: the wolf trots in place on an empty track, with no fill or percentage.",
      remoteHost, () => { if (!remoteHost.childElementCount) { remoteHost.append(remoteProgress("Sample run in Fabric")); setTimeout(() => remoteHost.replaceChildren(), 3000); } }),
    row("Anvil Strike", "A deployment, a promote, a pipeline run or a Data mesh run succeeded.", deployed, () => forgeEvent("deploy.succeeded", deployed)),
    row("Cooling spark", "Validate passed, a proof matched, or Fabric confirmed a publish.", passed, () => forgeEvent("validate.passed", passed)),
    previewShown() ? row("Achievement Reveal", "Profile awarded you an achievement. Plays only with Achievement celebrations on.", award,
      () => forgeEvent("achievement.unlocked", award)) : null,
    h("div", { class: "motion-demo" }, h("div", {}, h("b", {}, "Energy Flow"),
      h("div", { class: "muted-text small" }, "A pipeline's activities as they really run: the link into the running step flows, a finished step settles.")),
    h("div", { class: "motion-target" }, flowNote), btn("Run sample on this PC", "play", runPipeline, "tool small")),
    flowHost, stats);
  showStats();
  showDialog("Living Experience", body, [btn("Done", null, closeDialog, "primary")]);
}

// Three activities that only wait and set a variable: nothing is read, written or sent.
const MOTION_SAMPLE_PIPELINE = JSON.stringify({ name: "Motion sample", properties: {
  variables: { shaped: { type: "String" } },
  activities: [
    { name: "Land files", type: "Wait", dependsOn: [], typeProperties: { waitTimeInSeconds: 1 } },
    { name: "Shape", type: "SetVariable", dependsOn: [{ activity: "Land files", dependencyConditions: ["Succeeded"] }],
      typeProperties: { variableName: "shaped", value: "yes" } },
    { name: "Publish", type: "Wait", dependsOn: [{ activity: "Shape", dependencyConditions: ["Succeeded"] }], typeProperties: { waitTimeInSeconds: 1 } },
  ] } });

function settingRow(title, help, control, source) {
  return h("div", { class: "setting" },
    h("div", { class: "setting-text" }, h("b", {}, title), help ? h("div", { class: "muted-text small" }, help) : null,
      source ? h("div", { class: "setting-source" }, SOURCE_TEXT[source] || source) : null),
    h("div", { class: "setting-control" }, control));
}

// With preview features hidden, Notifications still shows the company mail server (platform-notices.js),
// since email incident alerts send through it.
function mailServerOnly() {
  const box = h("div", { class: "pn-settings" }, h("p", { class: "muted-text small" }, "Loading the mail server..."));
  const draw = async () => {
    const s = await rpc("platform_notify_settings", {}).catch((e) => ({ error: e }));
    box.replaceChildren(s.error
      ? h("p", { class: "fail-text small" }, `Couldn't read the mail server settings: ${friendlyError(s.error).text}`)
      : mailServerCard(s.mail_server || { set: false }, draw));
  };
  draw();
  return box;
}

// Living Experience (home-hero.js, Preview): Chris's header art with the page's name on its sky. The
// gears painted on it are decoration: none is a control or stands for a section below.
function settingsPageView(...children) {
  const hero = typeof pageHero === "function" ? pageHero("settings", "Settings") : null;
  return h("div", { class: hero ? "page settings living-head" : "page settings" }, hero || h("h1", {}, "Settings"), ...children);
}

async function renderSettings() {
  setView(settingsPageView(h("p", { class: "muted-text" }, "Loading...")));
  // The organization sign-in goes to is read alongside (reads only: no sign-in, no network).
  // The Mobile companion tab shows only when the engine's developer flag is on (companion.js, MC-006).
  const [s, org, companion] = await Promise.all([loadSettings(), rpc("organization_status").catch(() => null),
    rpc("companion_status").catch(() => null)]);
  if (state.view !== "settings") return;
  if (!s) {
    setView(settingsPageView(h("p", { class: "muted-text" }, "Settings load once the local engine is running.")));
    return;
  }
  // Policy or an environment variable sets it: the field shows the value, read-only, and says which.
  const locked = (key) => fixedBy(s, key) !== null;

  // Account
  const account = h("section", { class: "card pad" }, h("h2", {}, "Account"),
    settingRow(state.user ? `Signed in as ${state.user}` : "Not signed in",
      state.user ? (org?.guest ? `Guest in ${orgName(org.current)}.${org.home_domain ? ` Your home organization is ${org.home_domain}.` : ""}`
        : "") : "Sign in to see your Fabric workspaces and lakehouses.",
      state.user ? btn("Sign out", "signOut", signOut, "tool outline")
        : btn("Sign in", "person", async () => { if (await signIn()) render(); }, "tool primary")),
    organizationRow(org),
    s.client_id.source !== "default" ? settingRow("Admin approval",
      "If sign-in says your organization needs to approve KratosForge, send this link to a Microsoft Entra admin. They open it once for everyone.",
      btn("Copy the link", "copyArrowRight", async () => {
        if (!(await copyText(adminConsentUrl(), "Link"))) toast(adminConsentUrl());
      }, "tool outline")) : null);

  // Updates
  const channel = (value, label, help) => h("label", { class: `choice-row${s.channel.value === value ? " selected" : ""}` },
    h("input", { type: "radio", name: "channel", value, checked: s.channel.value === value ? true : null, disabled: locked("channel") ? true : null,
      onchange: async () => { if (await saveSettings({ channel: value })) { toast(`${label}: takes effect the next time KratosForge starts`); render(); } } }),
    h("span", {}, h("b", {}, label), h("span", { class: "muted-text small" }, help)));
  const updates = h("section", { class: "card pad" }, h("h2", {}, "Updates"),
    h("p", { class: "muted-text small" }, s.auto_update?.value === false
      ? "Your organization rolls out new builds, so KratosForge doesn't update itself. "
      : "KratosForge checks for an update each time it starts and installs it before opening. ",
      `This is build ${state.build || "unknown"}.`),
    h("div", { class: "choices" },
      channel("stable", "Stable", "Builds that have been checked and released. Recommended."),
      channel("preview", "Preview", "Every new build as soon as it's ready. For testers; things may change or break.")),
    s.channel.source === "default" ? null : h("div", { class: "setting-source" }, SOURCE_TEXT[s.channel.source]),
    h("div", { class: "row wrap" }, btn("Check for updates", "sync", checkForUpdates, "tool link small")),
    // The rest is rarely changed, so it folds (WR-549): what's new, the splash and the new-build alert.
    foldable("settings.updates.more", h("span", {}, "More update options"), [
    h("p", { class: "muted-text small" }, learnMore("updates")),
    settingRow("Show the forge after an update", "The first start on a new build shows what's new in a full-window splash. Off: a small What's new window instead.",
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: updateSplashOn() ? true : null,
        onchange: (e) => {
          try { localStorage.setItem(UPDATE_SPLASH_OFF, e.target.checked ? "0" : "1"); } catch { /* kept for this start */ }
          render();
        } }), h("span", {}, updateSplashOn() ? "On" : "Off"))),
    preview("updateBanner", settingRow("Tell me when a new build is out",
      "While KratosForge is open, checks your channel's version file every 4 hours, the same check as at startup; nothing else is sent. "
        + (updateWatch.checkedAt ? `Last checked ${timeText(updateWatch.checkedAt)}.` : "Not checked yet since this start."),
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: updateWatchOn() ? true : null,
        onchange: (e) => {
          try { localStorage.setItem(UPDATE_WATCH_OFF, e.target.checked ? "0" : "1"); } catch { /* kept for this start */ }
          renderUpdateBanner();
          render();
        } }), h("span", {}, updateWatchOn() ? "On" : "Off")))),
    h("div", { class: "row wrap" },
      btn("What's new in this build", "rocket", () => showWhatsNew(true), "tool link small"),
      btn("Show the update splash", "rocket", () => showUpdateSplash(true), "tool link small"))], { start: true, cls: "subfold" }));

  // Appearance > Living Experience (motion.js, docs/forge-animations.md)
  const display = s.motion_level ? motionSettingsCard(s, locked) : null;
  const editor = s.editor_word_wrap ? editorSettingsCard(s, locked) : null;  // editorprefs.js

  // Nothing is in Preview (WR-1375), so there is no switch here. Only the organization's policy can still
  // turn off the features that were (features.js PREVIEW_FEATURES); this says so when it does.
  const previews = previewShown() ? null : h("section", { class: "card pad" }, h("h2", {}, "Turned off by your organization"),
    h("p", { class: "muted-text" }, `Your organization's policy turns these off: ${Object.entries(PREVIEW_FEATURES).filter(([id]) => !PREVIEW_ALWAYS_SHOWN.includes(id)).map(([, name]) => name).join(", ")}. Ask your IT team if you need one of them.`));

  // A limit from Settings: a fixed list, plus the current value when the policy file set another.
  function limitRow(key, title, help, options) {
    const current = Number(s[key].value || 0);
    if (!options.some(([v]) => v === current)) options = [...options, [current, key.endsWith("_gb") ? `${current} GB` : key.endsWith("_minutes") ? `${current} minutes` : String(current)]];
    return settingRow(h("span", {}, title, " ", previewTag()), help,
      h("select", { "aria-label": title, disabled: locked(key) ? true : null,
        onchange: async (e) => { if (await saveSettings({ [key]: Number(e.target.value) })) render(); } },
        options.map(([v, label]) => h("option", { value: v, selected: v === current ? true : null }, label))),
      fixedBy(s, key));
  }

  // Advanced (UX-006): what most people never change, folded until opened once.
  const advanced = advancedSection(s, locked, limitRow);

  // Usage data (FD-137): off unless this person turns it on; telemetry.py in the engine. Hidden for now
  // (USAGE_DATA_SHOWN), except while it's on, as a policy file can set it.
  const usage = await usageSection(s);

  // Notifications
  // Rarely changed once set, so it folds to one line (WR-549).
  const notify = settingsFold("settings.notifications", "Notifications", s, [], [
    settingRow("Incident alerts", "Send late and failed tables to a Teams channel, a Power Automate flow or email. The bell always shows them.",
      btn("Set up", "alert", () => alertsDialog(), "tool outline")),
    previewShown() ? await platformNoticesSection() : mailServerOnly()]);

  // Help and about
  const about = h("section", { class: "card pad" }, h("h2", {}, "Help and about"),
    h("div", { class: "row wrap" },
      btn("User guide", "help", () => invoke("open_doc", { page: "user-guide.md" }).catch(() => {}), "tool outline"),
      btn("Report a problem", "bug", reportProblem, "tool outline"),
      btn("More help", "chevronDown", (e) => showMenu(e.currentTarget, [
        { label: "Keyboard shortcuts", icon: "help", action: shortcutsDialog },
        { label: "Save support bundle", icon: "save", action: saveSupportBundle },
        { label: "Guide for IT admins", icon: "shield", action: () => invoke("open_doc", { page: "permissions.md" }).catch(() => {}) },
      ]), "tool outline", { "aria-haspopup": "menu", "aria-expanded": "false" })),
    h("dl", { class: "about" },
      h("dt", {}, "Build"), h("dd", {}, state.build || "unknown"),
      h("dt", {}, "Engine Python"), h("dd", {}, state.python || "unknown"),
      h("dt", {}, "Organization settings file"), h("dd", { class: "mono" }, s.policy_file),
      policyRecordRows(s.policy_record),
      s.allow_fabric_runs?.value === false ? [h("dt", {}, "Runs in Fabric"),
        h("dd", {}, "Off: your organization keeps work on this PC")] : null,
      s.allow_signed_out_schedules?.value === false ? [h("dt", {}, "Schedules on this PC"),
        h("dd", {}, "Only while you're signed in to Windows: your organization turned off runs while signed out")] : null,
      s.allowed_tenants?.value?.length ? [h("dt", {}, "Sign-in"),
        // The nil GUID alone is the engine's "no tenant" (app_settings.NO_TENANT): the file can't be read.
        h("dd", {}, s.allowed_tenants.value.includes("00000000-0000-0000-0000-000000000000")
          ? "No account, until the problems below are fixed" : "Only your organization's own work accounts")] : null,
      keptInFabricRows(s.keep_in_fabric),
      s.policy_problems?.length ? [h("dt", {}, "Problems in your organization's settings"),
        h("dd", {}, h("ul", { class: "plain" }, s.policy_problems.map((p) => h("li", {}, p))))] : null));

  // Integrations (external AI tools, integrations.js) is a tab: the left rail is full.
  // Connections (connections.js) is a tab too: Databricks and Snowflake connection profiles.
  // Environment (kf-environment.js) is the KratosForge Environment this PC uses (CP-010).
  // Platform parity (platform-parity.js, PAR-004) is a tab as well: the rail stays at 8.
  const tabIds = [["general", "General"], ["connections", "Connections"], ["environment", "Environment"], ["integrations", "Integrations"],
    ["parity", "Platform parity"], ["editions", "Editions"], companion?.available ? ["companion", "Mobile companion"] : null].filter(Boolean);
  const tab = previewShown() && tabIds.some(([id]) => id !== "general" && id === state.settingsTab) ? state.settingsTab : "general";
  const tabs = previewShown() ? h("div", { class: "subtabs", role: "tablist", "aria-label": "Settings" },
    tabIds.map(([id, label]) =>
      h("button", { class: `tab${tab === id ? " active" : ""}`, role: "tab", "aria-selected": String(tab === id), onclick: () => { state.settingsTab = id; render(); } },
        label, id === "general" ? null : previewTag()))) : null;
  const integrations = h("div", { class: "integrations" });
  const connections = h("div", { class: "connections" });
  const environment = h("div", { class: "kf-environment" });
  const parity = h("div", { class: "parity-tab" });
  const companionBox = h("div", { class: "companion" });
  // Editions (editions.js, WR-906/907): My KratosForge, View as and Compare editions. Reads only.
  const editions = h("div", { class: "editions-tab" });
  // The platform is set up in one place, Platform > Settings (UX-009); Settings only points there.
  const platform = previewShown() ? h("section", { class: "card pad platform-link" },
    h("div", { class: "row" }, h("div", { class: "grow" }, h("h2", {}, "Platform ", previewTag()),
      h("p", { class: "muted-text small" }, "The central team's workspace for every project is set up, joined and repaired on Platform > Settings.")),
    btn("Open Platform > Settings", "building", () => goPlatform("settings"), "tool outline"))) : null;
  // Usage and Notifications are read above: whoever moved on to another page meanwhile stays there.
  if (state.view !== "settings") return;
  setView(settingsPageView(pageIntro("How KratosForge signs in, updates and talks to you. ", learnMore("settings")),
    tabs, tab === "integrations" ? integrations : tab === "connections" ? connections : tab === "environment" ? environment
      : tab === "parity" ? parity : tab === "editions" ? editions : tab === "companion" ? companionBox : [account, updates, display, editor, previews, usage, platform, notify, about, advanced].flat().filter(Boolean)));
  if (tab === "integrations") {
    renderIntegrationsTab(integrations);
    return;
  }
  if (tab === "connections") {
    renderConnectionsTab(connections);
    return;
  }
  if (tab === "environment") {
    renderEnvironmentTab(environment);
    return;
  }
  if (tab === "parity") {
    renderParityTab(parity);
    return;
  }
  if (tab === "editions") {
    renderEditionsTab(editions);
    return;
  }
  if (tab === "companion") {
    renderCompanionTab(companionBox);
    return;
  }
  const optimize = previewShown() ? await optimizeSettingsSection() : null;
  // Optimize lakehouses is set once per PC, so it folds to one line like Notifications (WR-549). Its own
  // card becomes the fold's body, under the fold's title.
  if (state.view === "settings" && optimize) {
    // The fold's title names the group; with lakehouses, its h2 sits beside Check all (OPT-007).
    optimize.querySelector(":scope > h2, :scope > .opt-lakehouses-head > h2")?.remove();
    optimize.className = "optimize-settings";
    notify.before(settingsFold("settings.optimize", "Optimize lakehouses", s, [], optimize));
  }
}

// "policy" or "environment" when that sets the value, so Settings shows it read-only and says which
// (SOURCE_TEXT); null when this person can change it.
function fixedBy(s, key) {
  const source = s?.[key]?.source;
  return source === "policy" || source === "environment" ? source : null;
}

// The App (client) ID, notebook process limits and SQL limits: one fold, closed by default (UX-006).
function advancedSection(s, locked, limitRow) {
  const idFixed = locked("client_id");
  const idInput = h("input", { value: idFixed || s.client_id.source === "user" ? s.client_id.value : "", spellcheck: "false",
    "aria-label": "App (client) ID", placeholder: s.client_id.source === "default" ? "Empty: Microsoft's Fabric sign-in" : s.client_id.value,
    readonly: idFixed ? true : null, "aria-readonly": idFixed ? "true" : null });
  const signInGroup = h("div", { class: "advanced-group" }, h("h3", {}, "Sign-in"),
    settingRow("App (client) ID", "Leave it empty: KratosForge signs in through Microsoft's own Fabric sign-in, so nobody has to register an app. Only paste an ID if your organization gave you its own app.",
      h("div", { class: "row" }, idInput,
        idFixed ? null : btn("Save", null, async () => {
          if (await saveSettings({ client_id: idInput.value.trim() })) { toast("Saved. Sign in again to use it."); render(); }
        }, "tool outline")),
      s.client_id.source === "default" ? MICROSOFT_SIGN_IN : s.client_id.source),
    clientIdNote(s.client_id.source) ? h("div", { class: "callout git-warn small", role: "note" },
      h("span", { class: "grow" }, clientIdNote(s.client_id.source)),
      s.client_id.source === "user" ? btn("Use Microsoft's sign-in", null, async () => {
        if (await saveSettings({ client_id: "" })) { toast("Saved. Sign in again to use it."); render(); }
      }, "tool outline small") : null) : null);
  const kernel = s.kernel_process ? h("div", { class: "advanced-group" }, h("h3", {}, "Notebooks"),
    settingRow("Run notebooks in their own process",
      "Cells run in a Python process of their own instead of inside the app's engine. Stop and a crash then end only that process, and the rest of the app keeps working. On by default; you or your organization can turn it off. Variables are cleared when you switch.",
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: s.kernel_process.value ? true : null, disabled: locked("kernel_process") ? true : null,
        onchange: async (e) => { await saveSettings({ kernel_process: e.target.checked }); render(); } }),
      h("span", {}, s.kernel_process.value ? "On" : "Off")),
      fixedBy(s, "kernel_process")),
    s.kernel_process.value && s.cell_time_limit_minutes ? limitRow("cell_time_limit_minutes", "Cell time limit",
      "A cell that runs longer is interrupted. Variables are kept. If it doesn't stop within 30 seconds, its process is ended and variables are cleared. Proofs and side by side use the same limit.",
      [[0, "Off"], [15, "15 minutes"], [60, "1 hour"], [240, "4 hours"], [720, "12 hours"]]) : null,
    s.kernel_process.value && s.kernel_memory_limit_gb ? limitRow("kernel_memory_limit_gb", "Notebook memory limit",
      "The notebook's process is ended if it uses more, so one notebook can't slow the whole PC. Variables are cleared. A new process already uses about 0.8 GB on Windows before any cell runs.",
      [[0, "Off"], [4, "4 GB"], [8, "8 GB"], [16, "16 GB"], [32, "32 GB"]]) : null,
    s.kernel_process.value && s.kernel_max_sessions ? limitRow("kernel_max_sessions", "Notebooks with a session",
      "Each notebook you run gets a process of its own. Opening one more than this stops the least recently used idle one, and its variables are cleared. A running notebook is never stopped.",
      [[2, "2"], [5, "5"], [10, "10"], [20, "20"]]) : null,
    s.kernel_process.value && s.kernel_idle_minutes ? limitRow("kernel_idle_minutes", "Stop idle sessions after",
      "A notebook you haven't run for this long, and don't have open, has its process stopped to give back memory. Its variables are cleared.",
      [[0, "Never"], [20, "20 minutes"], [60, "1 hour"], [240, "4 hours"]]) : null) : null;
  const onelake = s.onelake_writes ? oneLakeWritesSection(s, locked) : null;
  // SQL queries (SQL-003): the limits every SQL page query runs with on this PC.
  const sql = s.sql_page_rows ? sqlSettingsSection(s, locked) : null;
  const keys = Object.keys(s).filter((key) => /^(client_id|kernel_|cell_time_|onelake_|sql_|wh_|find_platforms$)/.test(key));
  return settingsFold("settings.advanced", "Advanced", s, keys, [
    h("p", { class: "muted-text small" }, "Most people never need these: your own app registration, and the limits notebooks and SQL queries run with on this PC. ",
      learnMore("advanced-settings")),
    signInGroup, kernel, onelake, exerciseSandboxSection(), sql,
    // Find (Ctrl+K) on every platform (find-lists.js, PB-149): its own switch, which IT can fix (find_platforms).
    s.find_platforms && previewShown() ? settingRow("Find tables on every platform",
      "Find (Ctrl+K) also lists Databricks, Snowflake and OneLake tables and items that this PC has already read. When it's off, Find shows only pages, notebooks and commands.",
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: s.find_platforms.value !== false ? true : null, disabled: locked("find_platforms") ? true : null,
        "aria-label": "Find tables on every platform",
        onchange: async (e) => { if (await saveSettings({ find_platforms: e.target.checked })) render(); } }),
      h("span", {}, s.find_platforms.value !== false ? "On" : "Off")),
      fixedBy(s, "find_platforms")) : null].filter(Boolean), "advanced");
}

// PB-131: Academy exercise scripts run in a Windows AppContainer, which KratosForge lets read its
// Python on this PC. The row says whether runs use it and how many folders hold that permission, and
// removes the permission (academy_sandbox_remove_grants). The next exercise run adds it back.
function exerciseSandboxSection() {
  const side = h("div", { class: "sandbox-status" }, h("div", { class: "muted-text small" }, "Looking..."));
  const result = h("div", { class: "sandbox-result" });
  const folders = (n) => `${n.toLocaleString()} folder${n === 1 ? "" : "s"}`;
  const load = () => rpc("academy_sandbox_status").then((st) => {
    const on = st.enabled && st.available;
    const why = on ? "" : st.why_not || (st.available ? "Turned off on this PC." : "");
    side.replaceChildren(...[
      h("div", { class: on ? "sandbox-on" : "" }, on ? [icon("ok", 16), " On: exercises run in an AppContainer"]
        : "Off: exercises run in a limited process on this PC"),
      why ? h("div", { class: "muted-text small" }, `Why: ${why}`) : null,
      h("div", { class: "muted-text small" }, st.granted
        ? `Read permission on ${folders(st.granted)} of KratosForge's Python`
        : on ? "No permissions held now. The next exercise adds them back." : "No permissions held."),
      st.granted ? btn("Remove exercise permissions", null, () => remove(st.granted), "tool outline small") : null].filter(Boolean));
  }, (err) => {
    side.replaceChildren(errorPanel(err, { label: "Couldn't read the exercise sandbox status", retry: load }) || "");
  });
  const remove = async (n) => {
    if (!(await confirmDialog("Remove exercise permissions?",
      [`The AppContainer loses its read permission on KratosForge's Python (${folders(n)}). Your files and exercises aren't touched.`,
        h("span", { class: "muted-text small confirm-note" },
          "The next exercise you run adds the permission back. To keep it off, don't run exercises on this PC.")], "Remove"))) return;
    const res = await attempt(() => rpc("academy_sandbox_remove_grants"), "Not removed");
    if (!res) return;
    if (res.why) { toast(res.why, true); return; }
    if (!res.failed.length) {
      result.replaceChildren();
      toast(`Removed the exercise permissions from ${folders(res.removed)}`);
    } else {
      const list = res.failed.join("\n");
      result.replaceChildren(h("div", { class: "callout git-warn small sandbox-failed", role: "alert" },
        h("b", {}, icon("warning", 16), ` Removed from ${folders(res.removed)}. Windows wouldn't change ${res.failed.length}:`),
        h("ul", { class: "mono" }, res.failed.map((p) => h("li", {}, p))),
        h("div", { class: "row wrap" }, h("span", { class: "muted-text" }, "A program may have them open. Close other apps and try again."),
          btn("Try again", null, () => remove(res.failed.length), "tool link small"),
          btn("Copy the list", null, () => copyText(list, "The list"), "tool link small"))));
    }
    load();
  };
  load();
  return h("div", { class: "advanced-group" }, h("h3", {}, "Exercise sandbox"),
    settingRow("Academy exercises",
      "When the AppContainer is on, exercise scripts (except Delta and PySpark ones) run in a Windows AppContainer: no network and no access to your own files. To make that work, KratosForge lets it read its Python on this PC. Removing that permission is safe: the next exercise you run adds it back.",
      side),
    result);
}

// How notebooks on this PC write lakehouse tables (lakehouse.write_table). onelake_writes is only the
// default: each notebook can choose its own under Runs on.
const ONELAKE_WRITES = [["local_first", "Write here, then upload"], ["direct", "Straight to OneLake"]];
function oneLakeWritesSection(s, locked) {
  const choice = (key, title, help, options) => settingRow(title, help,
    h("select", { "aria-label": title, disabled: locked(key) ? true : null,
      onchange: async (e) => { if (await saveSettings({ [key]: e.target.value })) render(); } },
      options.map(([v, label]) => h("option", { value: v, selected: v === s[key].value ? true : null }, label))),
    fixedBy(s, key));
  return h("div", { class: "advanced-group" }, h("h3", {}, "OneLake writes"),
    choice("onelake_writes", "New notebooks write", "Write here, then upload: a cell's table writes are kept on this PC and upload in the background while the cell goes on; the cell ends when they're in OneLake. Straight to OneLake: each write returns once it's uploaded, which suits a fast upload line. Each notebook can choose its own under Runs on.",
      ONELAKE_WRITES),
    choice("onelake_compression", "Compression", "Zstandard files are about a quarter smaller than Snappy, so they upload sooner, and cost the same to write. Fabric's SQL analytics endpoint reads both. Choose Snappy if a Fabric reader you use can't read Zstandard.",
      [["zstd", "Zstandard"], ["snappy", "Snappy"]]),
    settingRow("Skip unchanged tables", "A table overwritten with exactly the rows it already holds isn't uploaded again. KratosForge keeps a fingerprint of the rows in the table's Delta log to tell.",
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: s.onelake_skip_unchanged.value ? true : null, disabled: locked("onelake_skip_unchanged") ? true : null,
        onchange: async (e) => { await saveSettings({ onelake_skip_unchanged: e.target.checked }); render(); } }),
      h("span", {}, s.onelake_skip_unchanged.value ? "On" : "Off")),
      fixedBy(s, "onelake_skip_unchanged")),
    localWritesRow());
}

// The files local writes keep on this PC (local_writes_service.py), with a way to open each folder.
function localWritesRow() {
  const status = h("div", { class: "muted-text small" }, "Looking...");
  const extra = h("div", { class: "local-writes" });
  const open = btn("Open folder", "folderOpen", () => openLocalWrites(), "tool small");  // app.js
  const clear = btn("Delete left-overs", "delete", () => clearLocalWrites(), "tool small", { disabled: true });
  rpc("local_writes").then((w) => {
    status.textContent = localWritesText(w);
    clear.disabled = !w.files && !w.tpch.length;
    extra.replaceChildren(...w.tpch.map((t) => h("div", { class: "row wrap" },
      h("span", { class: "muted-text small grow" }, `TPC-H data left in the temp folder: ${sizeText(t.bytes)}, ${t.folder}`),
      btn("Open", "folderOpen", () => openLocalWrites(t.folder), "tool small"))));
  }).catch(() => { status.textContent = "Couldn't read the folder."; });
  return settingRow("Files on this PC",
    "A write kept on this PC waits here until it has uploaded, then it's deleted, so this is normally empty. Open the folder to look, or Delete left-overs to clear up after a run that was ended mid-upload.",
    h("div", { style: "display:flex;flex-direction:column;gap:6px" }, h("div", { class: "row wrap" }, status, open, clear), extra));
}

async function clearLocalWrites() {
  const w = await attempt(() => rpc("local_writes"), "Couldn't read the folder");
  if (!w) return;
  const total = w.bytes + w.tpch.reduce((n, t) => n + t.bytes, 0);
  const what = [w.files ? `${w.files.toLocaleString()} file${w.files === 1 ? "" : "s"} in ${w.folder}` : "",
    ...w.tpch.map((t) => `TPC-H data in ${t.folder}`)].filter(Boolean);
  if (!(await confirmDialog("Delete left-overs?", `This deletes ${sizeText(total)} from this PC: ${what.join("; ")}. ` +
    "Your tables in OneLake aren't touched. A write that hasn't finished uploading is lost, so it's refused while a notebook is running.",
  "Delete", { danger: true }))) return;
  const res = await attempt(() => rpc("local_writes_clear"), "Not deleted");
  if (!res) return;
  toast(`Deleted ${sizeText(res.bytes)}.${res.in_use.length ? ` ${res.in_use.length} still in use, left: try again when it has finished.` : ""}`);
  render();
}

function localWritesText(w) {
  if (!w.files) return `Empty · ${w.folder}`;
  const up = w.uploading.files ? `, ${w.uploading.files} waiting to upload or left over (${sizeText(w.uploading.bytes)})` : "";
  return `${sizeText(w.bytes)} in ${w.files.toLocaleString()} file${w.files === 1 ? "" : "s"}${up} · ${w.folder}`;
}

// The SQL page's limits. Each is checked by the engine (app_settings.SQL_RANGES); a value set by the
// organization shows as locked.
const SQL_SETTINGS = [
  ["sql_page_rows", "Rows per page", "Rows the results show at a time. Next and Previous move through the rest.", 100, 10000, ""],
  ["sql_time_limit_minutes", "Time limit", "Minutes a query may run before it's stopped. 0 for no limit.", 0, 1440, "minutes"],
  ["sql_memory_limit_percent", "Memory", "Share of this PC's memory one query may use. A bigger result spills to the temp folder.", 10, 90, "% of RAM"],
  ["sql_max_concurrent", "Queries at once", "More wait in a queue until one finishes.", 1, 8, ""],
  ["sql_result_retention_hours", "Keep results", "Hours a finished query's result stays for paging and export. 0 keeps it until the app closes.", 0, 168, "hours"],
];

// UX's wording (WR-449), shown under Temp folder when it isn't on a drive inside this PC.
const TEMP_AWAY = "This folder isn't on a drive inside this PC. Large query results that don't fit in memory are written here, and anyone who can open this location may be able to read them. To keep them private, choose a folder on this PC's own drive.";

function sqlSettingsSection(s, locked) {
  const inputs = {};
  const rows = SQL_SETTINGS.map(([key, title, help, min, max, unit]) => {
    inputs[key] = h("input", { type: "number", min: String(min), max: String(max), step: "1", value: String(s[key].value),
      class: "num", "aria-label": title, readonly: locked(key) ? true : null, "aria-readonly": locked(key) ? "true" : null });
    return settingRow(title, help, h("div", { class: "row" }, inputs[key], unit ? h("span", { class: "muted-text small" }, unit) : null),
      fixedBy(s, key));
  });
  const temp = h("input", { value: s.sql_temp_dir.value || "", spellcheck: "false", "aria-label": "Temp folder",
    placeholder: "Empty: the app's data folder", readonly: locked("sql_temp_dir") ? true : null, "aria-readonly": locked("sql_temp_dir") ? "true" : null });
  // WR-449: a folder that isn't on a drive inside this PC (a share, a mapped or removable drive) gets a
  // warning under the field; it still saves. None when IT sets the folder: the policy note says so.
  const tempNote = h("p", { id: "sql-temp-note", class: "callout git-warn small", hidden: true });
  const tempLive = h("span", { class: "sr-only", "aria-live": "polite" });
  temp.setAttribute("aria-describedby", "sql-temp-note");
  let tempAsked = 0, tempAnnounced = false, tempTimer = null;
  const checkTemp = async (typing) => {
    const mine = ++tempAsked;
    const path = temp.value.trim();
    const res = path && !locked("sql_temp_dir") ? await rpc("folder_on_this_pc", { path }).catch(() => null) : null;
    if (mine !== tempAsked) return; // a newer value was typed meanwhile
    const away = res?.local === false;
    tempNote.hidden = !away;
    tempNote.textContent = away ? TEMP_AWAY : "";
    if (away && typing && !tempAnnounced) { tempLive.textContent = TEMP_AWAY; tempAnnounced = true; }
    if (!away) { tempLive.textContent = ""; tempAnnounced = false; }
  };
  temp.addEventListener("input", () => { clearTimeout(tempTimer); tempTimer = setTimeout(() => checkTemp(true), 300); });
  checkTemp(false);
  rows.push(settingRow("Temp folder", "Where spilled data and results are kept while you page and export. A fast local drive with free space works best.",
    h("div", {}, folderField(temp, "the temp folder"), tempNote, tempLive), fixedBy(s, "sql_temp_dir")));
  // WH-10: off, the Warehouse page only reads; on, each change still asks first (sql_exec.py).
  rows.push(settingRow("Warehouse changes", "Lets the Warehouse page change a warehouse (create, alter, insert, update, delete, run procedures) after you see what it changes and confirm. Off, every warehouse only reads.",
    h("label", { class: "switch" }, h("input", { type: "checkbox", checked: s.sql_warehouse_writes.value ? true : null, disabled: locked("sql_warehouse_writes") ? true : null,
      "aria-label": "Warehouse changes", onchange: async (e) => { await saveSettings({ sql_warehouse_writes: e.target.checked }); render(); } }),
    h("span", {}, s.sql_warehouse_writes.value ? "On" : "Off")),
    fixedBy(s, "sql_warehouse_writes")));
  // Clicking a warehouse's or SQL analytics endpoint's name: the Warehouse page or Fabric's own editor.
  const openIn = s.wh_open_in?.value || "kratosforge";
  const openChoice = (value, title, help) => h("label", { class: "choice" },
    h("input", { type: "radio", name: "wh-open-in", value, checked: openIn === value ? true : null, disabled: locked("wh_open_in") ? true : null,
      onchange: async () => { await saveSettings({ wh_open_in: value }); render(); } }),
    h("span", { class: "main" }, h("span", { class: "n" }, title), h("span", { class: "w" }, help)));
  rows.push(settingRow("Open warehouses in", "What clicking a warehouse's or SQL analytics endpoint's name does in Workspaces and the OneLake catalog. Open in Fabric stays on every row.",
    h("div", { class: "choices", role: "radiogroup", "aria-label": "Open warehouses in" },
      openChoice("kratosforge", "KratosForge", "The Warehouse page: explorer, T-SQL editor, templates, project files, deploy and monitoring. Queries still run in Fabric and use capacity."),
      openChoice("fabric", "Fabric portal", "Fabric's own warehouse editor, in the Fabric portal tab.")),
    fixedBy(s, "wh_open_in")));
  // WH-19: workspaces whose new warehouses get monitoring views without asking (whmonitor.js).
  const auto = s.wh_monitoring_auto?.value || [];
  rows.push(settingRow("Monitoring views without asking", "Workspaces where you said yes, on a build confirm, to monitoring views for new warehouses. The app builds a warehouse's KQL queryset when it opens one there. Remove a workspace and it asks again.",
    auto.length ? h("ul", { class: "wh-mon-auto" }, auto.map((ws) => h("li", {}, h("span", {}, whMonWorkspaceName(ws)),
      locked("wh_monitoring_auto") ? null : btn("Remove", null, async () => {
        await saveSettings({ wh_monitoring_auto: auto.filter((w) => w !== ws) });
        render();
      }, "tool outline small", { "aria-label": `Remove ${whMonWorkspaceName(ws)}` }))))
      : h("span", { class: "muted-text small" }, "None."),
    fixedBy(s, "wh_monitoring_auto")));
  const save = async () => {
    const changes = {};
    for (const [key] of SQL_SETTINGS) {
      if (!locked(key) && inputs[key].value !== String(s[key].value)) changes[key] = inputs[key].value;
    }
    if (!locked("sql_temp_dir") && temp.value.trim() !== (s.sql_temp_dir.value || "")) changes.sql_temp_dir = temp.value.trim();
    if (!Object.keys(changes).length) return;
    if (await saveSettings(changes)) { toast("Saved. New SQL queries use these limits."); render(); }
  };
  const all = [...SQL_SETTINGS.map(([key]) => key), "sql_temp_dir"].every(locked);
  return h("div", { class: "advanced-group" }, h("h3", {}, "SQL queries"),
    h("p", { class: "muted-text small" }, "Each query on the SQL page runs on this PC in a process of its own with these limits, so Stop ends only that query. ",
      h("a", { href: "#", class: "learn-more", onclick: (e) => {
        e.preventDefault();
        attempt(() => invoke("open_doc", { page: "sql-execution.md" }), "Could not open the guide");
      } }, "Learn more")),
    ...rows, all ? null : h("div", { class: "row" }, btn("Save", null, save, "tool outline")));
}

// ---------- Usage data ----------

// The Usage data card is hidden until there's a need for it: this build has nowhere to send usage data.
// Set to true to bring the card back. The engine (telemetry.py), the setting and its off default are
// unchanged. While usage data is on (a policy file can turn it on for everyone) the card shows anyway,
// so nobody sends it without seeing that it's on and what's sent. A policy-set value stays locked (only the
// organization changes it); otherwise the switch can always turn it off.
const USAGE_DATA_SHOWN = false;

const USAGE_WHERE = { kratosbi: "KratosBI's Application Insights", organization: "your organization's Application Insights" };

async function usageSection(s) {
  const u = await rpc("telemetry_status").catch(() => null);
  // Status unreadable while the setting says on: still say it's on, rather than hide it.
  if (!u) return s.telemetry?.value ? h("section", { class: "card pad" }, h("h2", {}, "Usage data ", previewTag()),
    h("p", { class: "muted-text" }, "Usage data is on, but its status couldn't be read. Open Settings again to retry.")) : null;
  if (!USAGE_DATA_SHOWN && !u.on) return null;
  const locked = s.telemetry?.source === "policy";
  const today = u.waiting.find((w) => w.day === u.today);
  const actions = today ? Object.values(today.features).reduce((n, f) => n + f.count, 0) : 0;
  const failures = today ? Object.values(today.features).reduce((n, f) => n + f.errors, 0) : 0;
  const waiting = !u.on ? "Nothing (off)" : u.waiting.length
    ? `${u.waiting.length} day${u.waiting.length === 1 ? "" : "s"}${today ? `; today so far ${actions} action${actions === 1 ? "" : "s"}, ${failures} failed` : ""}`
    : "Nothing yet";
  const toggle = h("label", { class: "switch" }, h("input", { type: "checkbox", checked: u.on ? true : null,
    disabled: locked || (!u.available && !u.on) ? true : null,  // turning it off is always allowed
    onchange: async (e) => { if (await saveSettings({ telemetry: e.target.checked })) { toast(e.target.checked ? "Usage data on" : "Usage data off; nothing waiting is sent"); render(); } } }),
  h("span", {}, u.on ? "On" : "Off"));
  return h("section", { class: "card pad" }, h("h2", {}, "Usage data ", previewTag()),
    settingRow(`Share usage data with ${u.destination === "organization" ? "your organization" : "KratosBI"}`,
      u.available
        ? "Once a day, sends how often each action was used, how often it failed and how long it took, with the build and Windows version. Never your data, code, queries, file, table or workspace names, your account or your organization."
        : "This build of KratosForge has nowhere to send usage data, so it sends nothing.",
      toggle, locked ? "policy" : null),
    h("dl", { class: "about" },
      h("dt", {}, "Goes to"), h("dd", {}, USAGE_WHERE[u.destination] || "Nowhere"),
      h("dt", {}, "Last sent"), h("dd", {}, u.last_sent || "Never"),
      h("dt", {}, "Waiting to send"), h("dd", {}, waiting),
      u.install_id ? [h("dt", {}, "Install ID"), h("dd", { class: "mono" }, `${u.install_id} (random, not tied to you)`)] : null),
    h("div", { class: "row wrap" },
      btn("See what's sent", null, () => usageDialog(u), "tool outline"),
      u.install_id ? btn("New install ID", null, async () => {
        if (await attempt(() => rpc("telemetry_new_install_id"), "Not changed")) { toast("New install ID"); render(); }
      }, "tool outline") : null,
      btn("What's collected, field by field", null, () => invoke("open_doc", { page: "telemetry.md" }).catch(() => {}), "tool link")));
}

function usageDialog(u) {
  const example = { name: "daily_usage", day: u.today, install_id: u.install_id || "(made when it's turned on)",
    build: state.commit?.slice(0, 12) || "dev", channel: state.settings?.channel?.value || "stable", windows: "10.0.26100", python: state.python || "3.12",
    features: { run_sql: { count: 9, errors: 0, seconds: 4.2 } }, errors: {} };
  const text = JSON.stringify(u.waiting.length ? u.waiting : [example], null, 2);
  showDialog("What's sent", h("div", { class: "setup" },
    h("p", {}, u.waiting.length
      ? `This is the exact text waiting to go to ${USAGE_WHERE[u.destination] || "nowhere"}. A day is sent once it's over.`
      : "Nothing is waiting. This is an example of one day, in the exact shape that's sent."),
    h("p", { class: "muted-text small" }, "Actions are the app's own names for them. A failure carries only its kind, never its message."),
    h("textarea", { rows: 16, class: "mono", readonly: true, "aria-label": "Usage data" }, text)),
  [btn("Copy", null, () => copyText(text, "Usage data"), "tool outline"), h("span", { class: "spacer" }),
    btn("Close", null, closeDialog, "tool primary")]);
}

// ---------- Ready to work (Home): can this PC do real work yet? ----------

const READY_MARK = { ok: ["ok", "Ready"], fail: ["error", "Needs attention"], warn: ["warning", "Worth a look"],
  wait: ["info", "Not checked yet"] };

function readinessFix(row, rerun, cls = null) {
  const fixes = {
    sign_in: ["Sign in", async () => { if (await signIn()) render(); }],
    retry: ["Check again", rerun],
    workspaces: ["Open Workspaces", () => go("workspaces")],
    capacity: ["How to get capacity", () => invoke("open_doc", { page: row.doc }).catch(() => {})],
    settings: ["Open Settings", () => go("settings")],
  };
  const fix = fixes[row.fix];
  return fix ? btn(fix[0], null, fix[1], cls || (row.status === "fail" ? "tool primary small" : "tool outline small")) : null;
}

function readinessRow(row, rerun, extra = null) {
  const [mark, label] = READY_MARK[row.status] || READY_MARK.wait;
  return h("li", { class: `ready-row ${row.status}` },
    h("span", { class: "ready-mark", role: "img", "aria-label": label }, icon(mark, 18)),
    h("div", { class: "grow" }, h("b", {}, row.title), h("div", { class: "muted-text small" }, row.text),
      row.status !== "ok" && row.status !== "wait" ? h("div", { class: "row" }, readinessFix(row, rerun)) : null),
    extra);
}

function writeTestDialog(done) {
  const wsSelect = h("select", {}, h("option", { value: "" }, "Loading workspaces..."));
  const lhSelect = h("select", { disabled: true }, h("option", { value: "" }, "Pick a workspace first"));
  const why = h("div", { class: "muted-text small" });
  const start = btn("Write and delete the test file", null, async () => {
    const ws = wsSelect.selectedOptions[0];
    start.disabled = true;
    const result = await attempt(() => rpc("readiness_write_test",
      { workspace_id: ws.value, lakehouse_id: lhSelect.value, workspace_name: ws.textContent }), "Write test");
    closeDialog();
    done(result, { workspace_id: ws.value, lakehouse_id: lhSelect.value, workspace: ws.textContent });  // no result: refused or failed
  }, "tool primary", { disabled: true });
  const canGo = () => { start.disabled = !(wsSelect.value && lhSelect.value); };
  wsSelect.addEventListener("change", async () => {
    lhSelect.disabled = true;
    lhSelect.replaceChildren(h("option", { value: "" }, "Loading lakehouses..."));
    const lakehouses = await attempt(() => rpc("list_lakehouses", { workspace_id: wsSelect.value }), "Lakehouses") || [];
    lhSelect.replaceChildren(...(lakehouses.length ? lakehouses.map((l) => h("option", { value: l.id }, l.displayName))
      : [h("option", { value: "" }, "No lakehouses in this workspace")]));
    lhSelect.disabled = !lakehouses.length;
    canGo();
  });
  lhSelect.addEventListener("change", canGo);
  showDialog("Test a write to OneLake", h("div", { class: "stack" },
    h("p", {}, "This writes one small file to the lakehouse you pick, reads it back and deletes it. No table is touched."),
    h("label", { class: "field" }, "Workspace", wsSelect),
    h("label", { class: "field" }, "Lakehouse", lhSelect),
    h("div", { class: "callout small" }, "Writes Files/_fabric_desktop_check/write-test.txt, then deletes that folder. ",
      "Workspaces whose name says Prod aren't offered."), why),
    [btn("Cancel", null, closeDialog, "tool outline"), start]);
  rpc("list_workspaces").then((spaces) => {
    const usable = spaces.filter((w) => w.capacityId && !/(^|[^a-z])(prod|prd|production)([^a-z]|$)/i.test(w.displayName));
    wsSelect.replaceChildren(h("option", { value: "" }, usable.length ? "Pick a workspace" : "No Dev or Test workspace on a capacity"),
      ...usable.map((w) => h("option", { value: w.id }, w.displayName)));
  }).catch((err) => { why.textContent = friendlyError(err).text; });
}

// A passed write test is remembered for a week, for the same account, tenant and lakehouse, so Home
// doesn't ask for it on every visit (#191). A failed or refused test and signing out forget it.
const WRITE_PASS_DAYS = 7;

function savedWriteRow(saved, user, tenant, now = Date.now()) {
  if (!saved || !user || saved.user !== user || saved.tenant !== tenant || !saved.lakehouse_id) return null;
  const at = Date.parse(saved.at);
  if (Number.isNaN(at) || now - at > WRITE_PASS_DAYS * 86400000 || at > now) return null;
  return { key: "write", title: "Writing to OneLake", status: "ok",
    text: `Test write passed in ${saved.workspace || "a lakehouse"} on ${dateText(at)}. Checked again after ${WRITE_PASS_DAYS} days.` };
}

function rememberWrite(row, target) {
  try {
    if (row?.status === "ok" && target?.lakehouse_id && state.user) {
      localStorage.setItem("fd.ready.write", JSON.stringify({ user: state.user, tenant: state.tenant || null, ...target,
        at: new Date().toISOString() }));
    } else localStorage.removeItem("fd.ready.write");
  } catch { /* not remembered */ }
}

// Whether Home shows Ready to work: until someone hides it.
function readinessShown() {
  try { return localStorage.getItem("fd.ready.hidden") !== "1"; } catch { return true; }
}

// The status strip's one More menu (WR-548): the strip's own actions first, then the page's (more).
function stripMore(own, more = []) {
  const items = [...own, ...more];
  return items.length ? btn("More", "chevronDown", (e) => showMenu(e.currentTarget, items), "tool outline small",
    { "aria-haspopup": "menu", "aria-expanded": "false", "data-menu-key": "home-strip-more" }) : null;
}

// Home's status strip (Home simplicity mockup): one line with the sign-in state and each check's
// mark, then tail (Updated) and one More menu (Show checks, Check again, then more: Refresh and the
// guide). Show checks opens the full list below it.
function readinessCard({ tail = [], more = [] } = {}) {
  if (!readinessShown()) return null;
  const box = h("section", { class: "card pad ready home-strip", "aria-labelledby": "ready-title" });
  let open = null;  // null: open only while a check needs attention or is worth a look; a press of Show or Hide checks decides after that
  let writeRow = null;
  try { writeRow = savedWriteRow(JSON.parse(localStorage.getItem("fd.ready.write") || "null"), state.user, state.tenant || null); } catch { /* ask again */ }
  let lastRows = [];
  // After a write test the list stays open, so its result and Test a write are in view.
  const retest = () => writeTestDialog((r, target) => { rememberWrite(r, target); writeRow = r || null; open = true; draw(lastRows, "just now"); });
  const draw = (rows, checkedAt) => {
    lastRows = rows;
    const all = writeRow ? [...rows, writeRow] : rows;
    const good = all.filter((r) => r.status === "ok").length;
    if (rows.every((r) => r.status === "ok") && writeRow?.status === "ok") {
      box.replaceChildren(h("div", { class: "row wrap" }, icon("ok", 18), h("b", { id: "ready-title" }, "Ready to work."),
        h("span", { class: "muted-text small" }, `Checked ${checkedAt}`), h("span", { class: "grow" }), ...tail,
        stripMore([{ label: "Check again", action: run }, { label: "Test a write again", action: retest }], more)));
      return;
    }
    const capacityOk = rows.find((r) => r.key === "capacity")?.status === "ok";
    const write = writeRow || { key: "write", title: "Writing to OneLake", status: "wait",
      text: capacityOk ? "Not checked. It writes a small test file, so it waits until you ask."
        : "Not checked. It needs a lakehouse you can write to, so it waits for the check above." };
    const tester = btn(writeRow?.status === "ok" ? "Test again" : "Test a write", null, retest,
      "tool outline small", { disabled: capacityOk ? null : true });
    // The line: sign-in first when signed out, then one mark per check, so the list itself can stay shut.
    // (The line under the strip already says notebooks run on this PC either way.)
    const signedOut = rows.find((r) => r.fix === "sign_in" && r.status !== "ok");
    const lead = signedOut
      ? [icon("warning", 18), h("b", { id: "ready-title" }, "Not signed in."), readinessFix(signedOut, run, "tool outline small")]
      : [h("b", { id: "ready-title" }, "Ready to work"), h("span", { class: "muted-text small" }, `${good} of ${rows.length + 1} ready`)];
    const chips = [...rows, write].filter((r) => r !== signedOut).map((r) => {
      const [mark, label] = READY_MARK[r.status] || READY_MARK.wait;
      return h("span", { class: `ready-chip ${r.status}`, title: label },
        h("span", { class: "ready-mark", role: "img", "aria-label": label }, icon(mark, 14)), r.title);
    });
    const shown = open ?? all.some((r) => (r.status === "fail" || r.status === "warn") && r !== signedOut);
    const toggle = { label: shown ? "Hide checks" : "Show checks", action: () => { open = !shown; draw(lastRows, checkedAt); } };
    const line = h("div", { class: "row wrap ready-line" }, ...lead, h("span", { class: "ready-chips row wrap" }, ...chips),
      h("span", { class: "grow" }), ...tail, stripMore([toggle], more));
    if (!shown) { box.replaceChildren(line); return; }
    const tools = h("div", { class: "row" }, h("span", { class: "grow" }), btn("Check again", null, run, "tool outline small"),
      btn("Hide", null, () => { try { localStorage.setItem("fd.ready.hidden", "1"); } catch { /* */ } box.remove(); }, "tool link small"));
    box.replaceChildren(line, tools, withHowItWorks(
      h("ol", {}, rows.map((r) => readinessRow(r === signedOut ? { ...r, fix: null } : r, run)), readinessRow(write, run, tester)),
      howItWorks("home.ready", {
        reads: "Your saved sign-in, the workspaces and capacities Fabric lists for you, your organization's policy file on this PC, and how much room the drive with your data folder has, whether it is a network share, and whether any folder KratosForge keeps files in is in OneDrive. It reads when Home opens and when you press Check again, and no check opens a sign-in window.",
        changes: "Nothing, unless you choose Test a write. That asks you first, then writes one small file, Files/_fabric_desktop_check/write-test.txt, to the lakehouse you pick, reads it back and deletes the folder. Workspaces named Prod are refused, and no table is touched.",
        results: "Only on this PC. A passed write test is remembered here for 7 days for the same account and lakehouse, and is forgotten when a test fails or you sign out. Nothing is sent anywhere.",
        anchor: "ready-to-work",
      })));
  };
  async function run() {
    box.replaceChildren(h("div", { class: "row wrap ready-line" }, h("b", { id: "ready-title" }, "Ready to work"),
      h("span", { class: "muted-text small" }, "Checking..."), h("span", { class: "grow" }), ...tail, stripMore([], more)));
    const rows = await attempt(() => rpc("readiness_check"), "Ready to work");
    if (rows) draw(rows, timeText(new Date()));
  }
  run();
  return box;
}

// ---------- Getting started with KratosForge (Home) ----------

function markDone(step) {
  try { localStorage.setItem(`fd.done.${step}`, "1"); } catch { /* not remembered */ }
}

// The main starting points, one small tile each, in a card that folds to its header line and
// remembers that (fd.fold.home.getstarted). Someone who hid the old Get started card starts folded.
// Three tiles show (WR-548): the hero's New notebook covers running a notebook, and More starting
// points opens the rest in place (not rendered until then). Tiles tick once tried: a lakehouse opened,
// a metadata project. Returns { el, first, mark(project, notebookCount) } so Home ticks them once it
// has read those. It stays open, above Recent notebooks, until this PC has a notebook (fd.done.notebook);
// from then on it starts folded to one line below the list (first: false), and anyone can open it again.
function gettingStarted() {
  let hidden = false;
  try { hidden = localStorage.getItem("fd.getstarted.hidden") === "1"; } catch { /* shown */ }
  const done = (step) => { try { return localStorage.getItem(`fd.done.${step}`) === "1"; } catch { return false; } };
  const first = !done("notebook");
  const points = [
    ["import", "arrowUpload", "Bring your notebooks", "Import from Fabric or Databricks and run them here.", "Import", () => nbfImportDialog()],
    ["lakehouse", "onelake", "Explore OneLake", "Browse lakehouse tables and files, or query them with SQL.", "OneLake catalog", () => go("onelake")],
    ["project", "metadata", "Build medallion tables", "Make a lakehouse for each layer, then describe bronze, silver and gold in Data mesh.", "New lakehouse", () => newLakehouse()],
  ];
  const others = [
    ["mesh", "metadata", "Data mesh", "Describe bronze, silver and gold once, and KratosForge builds and runs them.", "Data mesh", () => go("metadata")],
    ["optimize", "gauge", "Spend less Fabric capacity", "See what uses capacity and what could run on this PC.", "Optimize", () => go("optimize")],
    ["platform", "building", "Set up the platform", "For admins: workspaces, environments, access and governance.", "Platform", () => go("platform")],
  ];
  const tiles = new Map();
  const tile = ([key, ic, title, text, verb, run, also]) => {
    const el = h("div", { class: `gs-tile${key === "lakehouse" && done("lakehouse") ? " done" : ""}` },
      h("div", { class: "row gs-title" }, icon(ic, 16), h("b", { class: "grow" }, title), h("span", { class: "gs-tick", title: "Tried" }, icon("ok", 14))),
      h("div", { class: "muted-text small" }, text),
      h("div", { class: "row gs-acts" }, btn(verb, null, run, "tool link small"), also ? btn(also[0], null, also[1], "tool link small") : null));
    tiles.set(key, el);
    return el;
  };
  // Until this PC has opened a lakehouse, Fabric comes first: a notebook writes no table without one
  // (WR-1181). Picking one signs in first when needed; Home's status strip is the one Sign in button.
  // Pick a lakehouse also opens OneLake, so its row stands in for the Explore OneLake tile until then,
  // which moves under More starting points (Home keeps 10 controls above the fold, WR-548).
  const fabricFirst = !done("lakehouse");
  const shown = fabricFirst ? points.filter(([key]) => key !== "lakehouse") : points;
  if (fabricFirst) others.unshift(points.find(([key]) => key === "lakehouse"));
  const grid = h("div", { class: "gs-grid" }, shown.map(tile));
  const connect = !fabricFirst ? null : h("div", { class: "row wrap gs-connect" },
    h("div", { class: "grow" }, h("b", {}, "Connect to Fabric to write tables"),
      h("div", { class: "muted-text small" },
        "Pick a lakehouse with your work account and notebooks write Delta tables straight to OneLake. Code runs on this PC either way.")),
    btn("Pick a lakehouse", "onelake", async () => { if (await ensureSignedIn()) go("onelake"); }, "tool primary small"));
  const learn = PREVIEW_FEATURES.academy && previewShown()
    ? btn("New to SQL or data work? Try the lessons in Academy", "beaker", () => { if (typeof academyPage === "object") academyPage.open = null; go("academy"); }, "tool link small") : null;
  // The other starting points: hidden (so not counted or tabbed to) until More starting points opens them.
  const rest = h("div", { class: "gs-more", id: "gs-more", hidden: true }, h("div", { class: "gs-grid" }, others.map(tile)),
    h("div", { class: "row wrap gs-foot" }, learn, learnMore("get-started", "Read the user guide")));
  const toggle = btn("More starting points…", null, () => {
    rest.hidden = !rest.hidden;
    toggle.setAttribute("aria-expanded", String(!rest.hidden));
    toggle.lastChild.textContent = rest.hidden ? "More starting points…" : "Fewer starting points";
  }, "tool link small gs-more-toggle", { "aria-expanded": "false", "aria-controls": "gs-more" });
  const el = foldable("home.getstarted",
    h("span", { class: "row gs-head" }, h("h2", {}, "Getting started with KratosForge"),
      h("span", { class: "muted-text small gs-again" }, "Open it again any time.")),
    h("div", { class: "gs-body" }, connect, grid, h("div", { class: "row wrap gs-foot" }, toggle), rest),
    { cls: "card pad get-started", start: hidden || !first });
  const mark = (project, notebookCount) => {
    if (notebookCount > 0) markDone("notebook");  // the next Home folds this card below the list
    tiles.get("project").classList.toggle("done", !!project?.path);
  };
  return { el, first, mark };
}

registerFeature({
  id: "settings",
  rail: { label: "Settings", icon: "settings", order: 100, bottom: true },
  views: { settings: renderSettings },
  commands: [
    { label: "Open Settings", icon: "settings", keywords: "preferences options channel app id", run: () => go("settings") },
    { label: "Sign out", icon: "signOut", keywords: "log out account", run: signOut, when: () => !!state.user },
    { label: "Sign in", icon: "person", keywords: "log in account", run: () => signIn().then((ok) => ok && render()), when: () => !state.user },
    { label: "Report a problem", icon: "bug", keywords: "bug support help feedback", run: reportProblem },
    { label: "What's new", icon: "rocket", keywords: "release notes update changelog", run: () => showWhatsNew(true) },
    { label: "About the new name: KratosForge", icon: "rocket", keywords: "rename fabric desktop kratosforge brand splash", run: () => showRenameSplash(() => {}, true) },
    { label: "Show the update splash", icon: "rocket", keywords: "what's new release notes update forge splash", run: () => showUpdateSplash(true) },
    { label: "Open the user guide", icon: "help", keywords: "help docs documentation", run: () => invoke("open_doc", { page: "user-guide.md" }).catch(() => {}) },
    { label: "Keyboard shortcuts", icon: "help", keywords: "keys hotkeys help accessibility", run: shortcutsDialog },
    // The buttons on Settings that someone would look for by name (WR-519). Each runs what its button runs, so
    // a dialog or confirm the button opens opens here too. Shown when the button is shown.
    { label: "Save support bundle", icon: "save", keywords: "support bundle logs zip diagnostics help it troubleshoot", run: saveSupportBundle },
    { label: "Check for updates", icon: "sync", keywords: "update upgrade new version build install", run: checkForUpdates },
    { label: "Set up incident alerts", icon: "alert", keywords: "alerts notifications teams email power automate flow incidents late failed tables", run: () => alertsDialog() },
    { label: "Guide for IT admins", icon: "shield", keywords: "it admin permissions policy group policy admx deploy", run: () => invoke("open_doc", { page: "permissions.md" }).catch(() => {}) },
    { label: "Switch organization", icon: "building", keywords: "tenant guest organization directory account", run: switchOrganizationDialog,
      when: () => !!state.user && previewShown() },
    { label: "Open the folder of local writes", icon: "folderOpen", keywords: "local writes onelake uploads left-overs folder explorer",
      run: () => openLocalWrites() },
    { label: "Preview motion effects", icon: "play", keywords: "motion animation effects living experience gallery", run: showMotionGallery },
    { label: "Open Settings: Connections", icon: "plugConnected", keywords: "settings connections databricks snowflake connection profiles cli check sign-in",
      run: () => { state.settingsTab = "connections"; go("settings"); }, when: previewShown },
    { label: "Open Settings: Environment", icon: "building", keywords: "settings environment kratosforge workspace this pc fabric",
      run: () => { state.settingsTab = "environment"; go("settings"); }, when: previewShown },
  ],
});
