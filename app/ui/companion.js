// Settings > Mobile companion (MC-006): a developer preview, shown only when the engine says the
// developer flag is set (companion_status answers available: true; sidecar companion_service.py).
// One switch lets paired phones reach this PC; Pair a phone draws a QR code here for 120 seconds
// (qr.js, in the page only: it is never saved, logged or copied); a phone that scans it waits for
// the person to Allow it here, comparing a 6-digit code. Paired phones can be removed one by one or
// all disconnected at once. Allow from phone picks the notebook and pipeline schedules a phone may run.
// Sketch: /mnt/project-files/ux/mobile-companion-settings/mockup.html (approved 2026-11-30).

const COMPANION_PLATFORM = { ios: "iOS", android: "Android" };
const COMPANION_GRANT = { monitor: "Monitor only", monitor_and_run: "Monitor and run allowed items" };
const COMPANION_POLL_MS = 2000;
const comp = { pairing: null, asked: new Set(), timer: null };

function companionDay(seconds) {
  return seconds ? dateText(seconds * 1000) : "";
}

// "482913" -> "482 913", the way the phone shows it.
function companionCode(code) {
  return String(code || "").replace(/^(\d{3})(\d{3})$/, "$1 $2");
}

function companionSeconds(left) {
  const m = Math.floor(left / 60);
  const s = left % 60;
  return m ? `${m} min ${s} s` : `${s} s`;
}

async function renderCompanionTab(box) {
  clearTimeout(comp.timer);
  if (!box.childElementCount) box.replaceChildren(loading());
  const status = await rpc("companion_status").catch((err) => ({ error: friendlyError(err).text }));
  if (!box.isConnected) return;
  if (status.error || !status.available) {
    box.replaceChildren(h("p", { class: "muted-text" }, status.error
      ? `The mobile companion loads once the local engine is running. ${status.error}` : "The mobile companion isn't turned on in this build."));
    return;
  }
  const refresh = () => renderCompanionTab(box);
  const intro = h("section", { class: "card pad" },
    h("div", { class: "row" }, h("h2", {}, "Mobile companion"), previewTag(), h("span", { class: "pill-s neu" }, "Developer build only")),
    h("p", { class: "muted-text small" }, "Check runs and start allowed schedules on this PC from your phone. For this preview, a phone connects to this PC over your network, directly or through a relay you run on it."));
  if (!status.ready) {
    box.replaceChildren(intro, h("section", { class: "card pad" }, h("p", { class: "fail-text" }, status.problem)));
    return;
  }
  if (comp.pairing && (!status.on || Date.now() >= comp.pairing.ends)) comp.pairing = null;
  box.replaceChildren(intro, companionSwitchCard(status, refresh), companionPairCard(status, refresh),
    companionPhonesCard(status, refresh), companionAllowedCard(status, refresh));
  for (const w of status.waiting || []) {
    if (comp.asked.has(w.id)) continue;
    comp.asked.add(w.id);
    if (comp.pairing?.id === w.id) comp.pairing = null;  // scanned: the QR code goes away
    companionAsk(w, refresh);
    break;  // one question at a time; the next poll brings the next
  }
  // While phones can connect, look again every few seconds: a phone scanning the code, connecting or leaving.
  if (status.on || comp.pairing) comp.timer = setTimeout(() => { if (box.isConnected) refresh(); }, COMPANION_POLL_MS);
}

function companionSwitchCard(status, refresh) {
  const toggle = h("label", { class: "switch" },
    h("input", { type: "checkbox", checked: status.on ? true : null, "aria-label": "Let phones connect to this PC",
      onchange: async (e) => {
        const res = await attempt(() => rpc("companion_set_on", { on: e.target.checked }), "Not changed");
        if (res) toast(res.on ? "Paired phones can connect to this PC" : "Phones can't reach this PC now");
        refresh();
      } }), h("span", {}, status.on ? "On" : "Off"));
  const where = status.on ? [status.listening.length
    ? `Listening on ${status.listening.join(", ")}, port ${status.port}.`
    : "Not listening, because this PC isn't on a network Windows calls Private or Domain. To fix it, set this network to Private in Windows Settings > Network & internet.",
  status.relay.set ? (status.relay.connected ? " Connected to your relay." : " Not connected to your relay yet.") : ""].join("") : "";
  return h("section", { class: "card pad" },
    settingRow("Let phones connect to this PC",
      status.on ? `Paired phones can see this PC's runs. ${where}` : "Off. No phone can reach this PC.", toggle));
}

function companionPairCard(status, refresh) {
  const p = comp.pairing;
  if (p) {
    const left = h("p", { class: "muted-text small" });
    const tick = () => {
      const s = Math.max(0, Math.round((p.ends - Date.now()) / 1000));
      left.textContent = s ? `This code works for ${companionSeconds(s)} more.` : "This code expired.";
      if (s && left.isConnected) setTimeout(tick, 1000);
    };
    tick();
    return h("section", { class: "card pad" }, h("h2", {}, "Pair a phone"),
      h("div", { class: "row companion-pair" }, qrSvg(p.qr, 200, "Pairing code as a QR code"),
        h("div", {}, h("p", {}, "Open KratosForge Mobile, tap ", h("b", {}, "Pair a PC"), ", then scan this code."), left,
          btn("Cancel", null, async () => {
            comp.pairing = null;
            await rpc("companion_cancel_pair", { request_id: p.id }).catch(() => null);
            refresh();
          }, "tool outline"))));
  }
  const pair = btn("Pair a phone", null, async () => {
    const req = await attempt(() => rpc("companion_pair"), "Can't pair now");
    if (!req) return;
    comp.pairing = { id: req.id, qr: req.qr, ends: Date.now() + req.expires_in * 1000 };
    refresh();
  }, "tool primary");
  if (!status.on) pair.disabled = true;
  return h("section", { class: "card pad" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Pair a phone"), pair),
    h("p", { class: "muted-text small" }, "Shows a code your phone scans. You approve each phone on this PC."));
}

function companionAsk(w, refresh) {
  let grant = "monitor";
  const choice = (value, label, help) => h("label", { class: "radio-row" },
    h("input", { type: "radio", name: "companion-grant", value, checked: value === "monitor" ? true : null,
      onchange: () => { grant = value; } }), " ", label, help ? h("span", { class: "muted-text small" }, ` (${help})`) : null);
  const answer = async (approve) => {
    closeDialog();
    const res = await attempt(() => rpc("companion_decide", { request_id: w.id, approve, grant }), approve ? "Not allowed" : "Not denied");
    if (res && approve) toast(`${w.name} can connect to this PC`);
    refresh();
  };
  showDialog(`Let ${w.name} connect to this PC?`, h("div", {},
    h("p", { class: "text" }, `${COMPANION_PLATFORM[w.platform] || "A phone"}. Check this matches the code on your phone.`),
    h("p", { class: "companion-code mono" }, companionCode(w.code)),
    h("fieldset", { class: "plain" }, h("legend", { class: "muted-text small" }, "What the phone may do"),
      choice("monitor", "Monitor only", "see runs and results"), choice("monitor_and_run", "Monitor and run allowed items")),
    h("p", { class: "muted-text small" }, "The pairing ends in 90 days. You can remove the phone any time.")),
  [btn("Deny", null, () => answer(false), "tool outline"), btn("Allow", null, () => answer(true), "tool primary")]);
}

function companionPhonesCard(status, refresh) {
  if (!status.on && !status.phones.length) {
    return h("section", { class: "card pad" }, h("h2", {}, "Paired phones"),
      h("p", { class: "muted-text small" }, "Turn on Let phones connect to this PC to pair one."));
  }
  if (!status.phones.length) {
    return h("section", { class: "card pad" }, h("h2", {}, "Paired phones"),
      h("p", { class: "muted-text small" }, "No phones are paired with this PC."));
  }
  const rows = status.phones.map((p) => h("tr", {},
    h("td", {}, h("b", {}, p.name), " ", h("span", { class: "muted-text small" }, COMPANION_PLATFORM[p.platform] || "")),
    h("td", { class: "nowrap" }, companionDay(p.paired_at)),
    h("td", { class: "nowrap" }, companionDay(p.expires_at)),
    h("td", { class: "nowrap" }, p.connected ? "Connected now" : p.last_used_at ? relTime(p.last_used_at * 1000) : "Never"),
    h("td", {}, COMPANION_GRANT[p.grant] || p.grant),
    h("td", { class: "nowrap" }, btn("Remove", null, async () => {
      if (!(await confirmDialog(`Remove ${p.name}?`, "It loses its connection now and can't connect again. To use it again, pair it again.", "Remove", { danger: true }))) return;
      if (await attempt(() => rpc("companion_remove", { device_id: p.id }), "Not removed")) toast(`${p.name} removed`);
      refresh();
    }, "tool link small danger"))));
  const disconnect = btn("Disconnect all phones", null, async () => {
    const n = status.phones.length;
    if (!(await confirmDialog("Disconnect all phones?", `${n === 1 ? "The phone loses its" : n === 2 ? "Both phones lose their" : `All ${n} phones lose their`} connection now, and Let phones connect to this PC turns off. They stay paired, so they reconnect without pairing when you turn it back on. To stop a phone for good, remove it.`, "Disconnect all phones"))) return;
    if (await attempt(() => rpc("companion_disconnect_all"), "Not disconnected")) toast("Phones disconnected. They can't reach this PC now.");
    refresh();
  }, "tool outline");
  if (!status.on) disconnect.disabled = true;
  return h("section", { class: "card pad" }, h("h2", {}, "Paired phones"),
    h("table", { class: "list" },
      h("thead", {}, h("tr", {}, h("th", {}, "Phone"), h("th", {}, "Paired"), h("th", {}, "Ends"), h("th", {}, "Last seen"), h("th", {}, "Can"), h("th", {}, ""))),
      h("tbody", {}, rows)),
    h("div", { class: "row" }, h("span", { class: "grow" }), disconnect));
}

function companionAllowedCard(status, refresh) {
  const card = (...body) => h("section", { class: "card pad" }, h("h2", {}, "Allowed from phone"), ...body);
  if (!status.on && !status.phones.length) return card(h("p", { class: "muted-text small" }, "Nothing can run from a phone while phones can't connect."));
  if (status.schedules_problem) return card(h("p", { class: "fail-text small" }, status.schedules_problem));
  if (!status.schedules.length) return card(h("p", { class: "muted-text small" }, "No notebook or pipeline schedules on this PC yet. Schedules you add show here."));
  const set = async (s, allowed) => {
    const res = await attempt(() => rpc("companion_allow", { schedule_id: s.id, allowed }), "Not changed");
    if (res) toast(allowed ? `${s.label} can be run from a phone` : `${s.label} can't be run from a phone now`);
    refresh();
  };
  const rows = status.schedules.map((s) => h("tr", {},
    h("td", {}, s.label),
    h("td", {}, s.kind === "pipeline" ? "Pipeline" : "Notebook"),
    h("td", {}, h("div", { class: "row" },
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: s.allowed ? true : null, "aria-label": `Allow ${s.label} from phone`,
        onchange: (e) => set(s, e.target.checked) })),
      s.allowed && s.state === "ready" ? h("span", { class: "pill-s pass" }, "Allowed") : null,
      s.allowed && s.state === "changed" ? [h("span", { class: "pill-s wrn" }, "Changed since you allowed it"),
        btn("Allow again", null, () => set(s, true), "tool outline small")] : null,
      s.allowed && s.state === "missing" ? h("span", { class: "pill-s wrn" }, "Not found") : null))));
  return card(h("table", { class: "list" },
    h("thead", {}, h("tr", {}, h("th", {}, "Schedule"), h("th", {}, "Kind"), h("th", {}, "Allow from phone"))),
    h("tbody", {}, rows)),
  h("p", { class: "muted-text small" }, "Only notebook and pipeline schedules on this PC are listed. A phone can run an allowed one, and only when it was paired with Monitor and run allowed items."));
}
