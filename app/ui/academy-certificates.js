// Academy > Portfolio > Certificates (Preview, WR-1242; mockup approved by Chris 2026-12-28). A completion
// certificate shows a learner finished a KratosForge Academy path: every hands-on exercise passed and one
// practice exam at 70% or more. The engine (academy_certificate_service.py) reads progress on this PC and
// checks certificate files offline. Getting a certificate needs KratosForge's certificate service, which
// isn't set up yet, and the engine says so without going online. Training stays free in every edition.

const certificatesView = { result: null };

const CERTIFICATE_RESULT = {
  service_unavailable: ["warn", "Certificates aren't issued yet", () => "KratosForge's certificate service isn't set up yet. Your completion is saved."],
  bad_name: ["bad", "Type the name for the certificate", () => "Use 1 to 80 letters, spaces or other printable characters."],
  not_complete: ["warn", "The path isn't finished yet", () => "Finish both steps below, then get your certificate."],
  path_not_ready: ["warn", "This path doesn't give certificates yet", () => "Certificates start once the path is out of Experimental."],
  ok: ["ok", "Genuine certificate", (c) => `Issued by KratosForge Academy to ${c.name} on ${dateText(c.completed_on)} for the ${c.path_title} path.`],
  bad_signature: ["bad", "This certificate file has been changed", () => "What it says can't be trusted. Ask the person for the original file."],
  untrusted_key: ["bad", "This certificate wasn't issued by KratosForge", () => "Ask the person for the certificate file from KratosForge Academy."],
  malformed: ["bad", "This isn't a KratosForge certificate file", () => "Ask the person for the certificate file from KratosForge Academy. It's a small .json file."],
  unknown_format: ["bad", "This isn't a KratosForge certificate file", () => "Ask the person for the certificate file from KratosForge Academy. It's a small .json file."],
  bad_payload: ["bad", "This certificate file can't be read", () => "It may come from a newer KratosForge. Update KratosForge, then try again."],
};

// Draws the Certificates cards at the top of the Portfolio tab. after: { focus, say } as in Settings > Editions.
async function renderCertificates(body, pack, after = null) {
  const data = await rpc("academy_certificates", { pack }).catch(() => null);
  if (!data || !body.isConnected) return;
  const refresh = (next) => { body.querySelectorAll(".certificates").forEach((el) => el.remove()); renderCertificates(body, pack, next); };
  body.prepend(...certificateCards(data, refresh));
  if (after && after.focus) { const el = document.getElementById(after.focus); if (el) el.focus(); }
  // A bad result is a fresh role=alert, which is read as it appears; announce only the others.
  if (after && after.say) { const el = document.getElementById(after.say); if (el && el.getAttribute("role") !== "alert") announce(el.textContent); }
}

function certificateMessage(id, last) {
  if (!last || !CERTIFICATE_RESULT[last.result]) return null;
  const [kind, title, text] = CERTIFICATE_RESULT[last.result];
  return h("div", { class: `license-msg ${kind}`, id, role: kind === "bad" ? "alert" : "status" },
    h("b", {}, title), " ", text(last.certificate || {}),
    last.result === "ok" ? h("p", { class: "muted-text small" }, CERTIFICATE_DISCLAIMER) : null);
}

const CERTIFICATE_DISCLAIMER = "This is a KratosForge Academy completion certificate. It isn't a Microsoft, Databricks or Snowflake "
  + "certification and isn't endorsed by them. Exercises were checked by the KratosForge app on the learner's PC; the practice exam was not proctored.";

function certificateRequirement(done, title, cls, value, max, doneText, notText) {
  return h("li", { class: "certificate-req" },
    h("span", { class: `certificate-mark ${done ? "done" : ""}`, "aria-hidden": "true" }, done ? "✓" : "○"),
    h("div", { class: "grow" }, h("span", {}, title, " ", academyPill(cls)),
      h("div", { class: "certificate-bar", "aria-hidden": "true" }, h("i", { style: `width:${Math.max(0, Math.min(100, (100 * value) / max))}%` })),
      h("span", { class: "muted-text small" }, done ? `Done: ${doneText}` : `Not yet: ${notText}`)));
}

function certificateCards(data, refresh) {
  const req = data.requirements;
  const last = certificatesView.result && certificatesView.result.pack === data.pack ? certificatesView.result : null;
  const ask = last && last.where === "get" ? last : null;
  const checked = last && last.where === "check" ? last : null;
  const badName = ask && ask.result === "bad_name";
  const name = h("input", { id: "certificate-name", autocomplete: "name", maxlength: 80, spellcheck: false,
    "aria-invalid": badName ? "true" : null, "aria-describedby": badName ? "certificate-msg" : null });
  const act = async (where, method, params, focus) => {
    const res = await attempt(() => rpc(method, params), where === "get" ? "Certificate not requested" : "Certificate not checked");
    if (!res) return;
    certificatesView.result = { ...res, where, pack: data.pack };
    refresh({ focus, say: where === "get" ? "certificate-msg" : "certificate-check-msg" });
  };
  const file = h("input", { type: "file", id: "certificate-file", accept: ".json,application/json", hidden: true, "aria-label": "Certificate file",
    onchange: async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 16 * 1024) { certificatesView.result = { result: "malformed", where: "check", pack: data.pack }; refresh({ focus: "certificate-open", say: "certificate-check-msg" }); return; }
      act("check", "academy_certificate_check", { content: await f.text() }, "certificate-open");
    } });
  const notReady = !data.gives_certificates
    ? h("div", { class: "license-msg warn", role: "note" }, h("b", {}, "This path doesn't give certificates yet"),
      ` The ${data.title} path is Experimental. Certificates start once it's out of Experimental. Your progress is kept.`)
    : null;
  const progressCard = h("section", { class: "card pad certificates", "aria-labelledby": "certificates-heading" },
    h("div", { class: "row" }, h("h2", { id: "certificates-heading", class: "grow", tabindex: "-1" }, "Certificates"), previewTag()),
    h("p", { class: "muted-text small" }, "A completion certificate shows you finished a KratosForge Academy path. Training itself stays free. Certificates are planned for Academy Plus."),
    certificateMessage("certificate-msg", ask), notReady,
    h("h3", {}, `${data.title} path`),
    h("p", { class: "muted-text small" }, "To get a certificate for this path:"),
    h("ul", { class: "plain certificate-reqs" },
      certificateRequirement(req.exercises_done, "Pass every hands-on exercise on the path", "local_verified", req.exercises_passed, req.exercises_total || 1,
        `${req.exercises_passed} of ${req.exercises_total}`, `${req.exercises_passed} of ${req.exercises_total}`),
      certificateRequirement(req.exam_done, `Score ${req.exam_pass}% or more on one practice exam`, "simulated", req.best_exam_percent || 0, 100,
        `Best ${req.best_exam_percent}%`, req.best_exam_percent == null ? "Not taken yet" : `Best ${req.best_exam_percent}%`)),
    data.complete && data.gives_certificates ? h("div", { class: "certificate-get" },
      h("h3", {}, "Get your certificate"),
      h("p", { class: "muted-text small" }, "KratosForge's certificate service signs it once, so anyone can check it later without going online. It receives only what's printed on the certificate (the name below, the path, the date and your score) and an anonymous ID, never your email address."),
      h("label", { for: "certificate-name", class: "muted-text small" }, "Name on the certificate"),
      h("div", { class: "row wrap" }, name, btn("Get certificate", null, () => act("get", "academy_certificate_request", { pack: data.pack, name: name.value }, "certificate-name"), "tool primary")),
      h("p", { class: "muted-text small" }, "You can't change the name after it's signed. Get a new certificate if you need to.")) : null);
  const keptCards = data.kept.map((c) => h("section", { class: "card pad certificates" },
    h("div", { class: "certificate", role: "group", "aria-label": `Certificate ${c.certificate_id}` },
      h("div", { class: "muted-text small" }, "KratosForge Academy · Certificate of completion"),
      h("div", { class: "certificate-who" }, c.name),
      h("div", {}, `completed the ${c.path_title} path`),
      h("div", { class: "muted-text small" }, `${dateText(c.completed_on)} · Practice exam best score ${c.best_exam_percent}% · ${c.exercises_passed} of ${c.exercises_total} hands-on exercises checked on this PC`),
      h("p", { class: "muted-text small" }, `Certificate ${c.certificate_id}. ${CERTIFICATE_DISCLAIMER}`)),
    h("div", { class: "row wrap" },
      btn("Save certificate file", null, async () => {
        const out = await attempt(() => rpc("academy_certificate_save", { certificate_id: c.certificate_id }), "Certificate not saved");
        if (out) toast(`Saved to ${out.path}`);
      }, "tool primary", { "data-fkey": `save-${c.certificate_id}` }),
      btn("Copy certificate ID", null, async () => {
        if (!(await copyText(c.certificate_id, "Certificate ID"))) toast("Couldn't copy. Select the ID and copy it instead.", true, { quiet: true });
      }, "tool", { "data-fkey": `copy-${c.certificate_id}` })),
    h("p", { class: "muted-text small" }, "The certificate file is a small signed .json file. Send it so anyone can check it in KratosForge.")));
  const checkCard = h("section", { class: "card pad certificates", "aria-labelledby": "certificate-check-heading" },
    h("h2", { id: "certificate-check-heading" }, "Check a certificate"),
    h("p", { class: "muted-text small" }, "Open a certificate file someone sent you. KratosForge checks it on this PC, without going online."),
    file, btn("Open certificate file…", null, () => file.click(), "tool", { id: "certificate-open" }),
    certificateMessage("certificate-check-msg", checked));
  const howCard = h("section", { class: "card pad certificates" }, h("h2", {}, "How certificates work"),
    h("ul", { class: "muted-text small" },
      h("li", {}, "Certificates are planned for Academy Plus. All training, practice and exams stay free in every edition."),
      h("li", {}, "A path gives certificates only once it's out of Experimental. Today that's the DP-700 path."),
      h("li", {}, "Your progress is kept on this PC. Getting a certificate needs the internet once. After that it works offline."),
      h("li", {}, "A certificate is signed the same way as a KratosForge license, so a changed file is caught."),
      h("li", {}, "A certificate says what was checked, which is the hands-on exercises the app checked and a practice exam that wasn't proctored."),
      h("li", {}, "Certificates never claim a Microsoft, Databricks or Snowflake certification.")));
  return [progressCard, ...keptCards, checkCard, howCard];
}
