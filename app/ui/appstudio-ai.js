// App Studio > Model connections > Connect an AI (Preview, WR-776): the tiles from the approved mockup
// (Chris's card tap 2026-12-04). Click the AI you use and KratosForge takes you through its sign-in:
// a key tile opens the provider's own key page in a KratosForge window, and the key you copy there is
// checked and kept in Windows Credential Manager (appstudio_ai_service.py). Copilot models use your
// Microsoft sign-in; On this PC finds Ollama. Nothing to type. The key never reaches this page: only its
// last four characters.

const asAi = { tile: "", watch: "", state: "", message: "", models: [], hint: "", deployments: null, pick: "", busy: false, timer: 0 };
const AS_AI_POLL_MS = 1000;
const AS_AI_STEPS = ["Sign in", "Make a key for KratosForge", "Pick a model and test"];
let asAiListening = false;

function appStudioAiReset() {
  clearInterval(asAi.timer);
  Object.assign(asAi, { tile: "", watch: "", state: "", message: "", models: [], hint: "", deployments: null, pick: "", busy: false, timer: 0 });
}

// The window closed by the person: stop watching, as Cancel does.
function appStudioAiListen() {
  const listen = window.__TAURI__?.event?.listen;
  if (asAiListening || !listen) return;
  asAiListening = true;
  listen("ai-signin", ({ payload }) => {
    if (payload?.open === false && asAi.watch && asAi.state !== "saved") appStudioAiCancel(false);
  });
}

async function appStudioAiCancel(closeWindow = true) {
  const watch = asAi.watch;
  appStudioAiReset();
  if (watch) rpc("appstudio_ai_key_watch", { watch_id: watch, stop: true }).catch(() => {});
  if (closeWindow && window.__TAURI__?.core) invoke("ai_sign_in_close").catch(() => {});
  render();
}

async function appStudioAiPoll(useCopied = false) {
  if (!asAi.watch) return;
  const got = await rpc("appstudio_ai_key_watch", { watch_id: asAi.watch, use_copied: useCopied }).catch((err) => ({ state: "refused", message: friendlyError(err).text }));
  if (!asAi.watch || got.watch_id && got.watch_id !== asAi.watch) return;
  const changed = got.state !== asAi.state || got.message !== asAi.message;
  Object.assign(asAi, { state: got.state, message: got.message || "", models: got.models || asAi.models, hint: got.hint || asAi.hint });
  if (got.state === "saved" || got.state === "expired") {
    clearInterval(asAi.timer);
    if (window.__TAURI__?.core) invoke("ai_sign_in_close").catch(() => {});
    asAi.pick = asAi.models[0] || "";
  }
  if (changed || useCopied) render();
}

async function appStudioAiStart(tile) {
  appStudioAiReset();
  asAi.tile = tile.id;
  if (tile.kind === "key" && tile.key_hint) {
    // A key is kept already: straight to choosing the model.
    Object.assign(asAi, { state: "saved", hint: tile.key_hint, models: tile.suggested, pick: tile.suggested[0] || "" });
    return render();
  }
  if (tile.kind === "local") {
    Object.assign(asAi, { state: "saved", models: tile.models, pick: tile.models[0] || "" });
    return render();
  }
  if (tile.kind === "entra") {
    asAi.busy = true;
    render();
    const got = await attempt(() => rpc("appstudio_ai_azure_deployments"), "Couldn't list your Azure AI models");
    Object.assign(asAi, { busy: false, state: got ? "saved" : "", deployments: got?.deployments || [] });
    asAi.pick = asAi.deployments.length ? `${asAi.deployments[0].endpoint}|${asAi.deployments[0].deployment}` : "";
    return render();
  }
  const got = await attempt(() => rpc("appstudio_ai_key_watch", { tile: tile.id }), `Couldn't start signing in to ${tile.label}`);
  if (!got) return appStudioAiReset();
  Object.assign(asAi, { watch: got.watch_id, state: "watching" });
  appStudioAiListen();
  if (window.__TAURI__?.core) {
    const opened = await attempt(() => invoke("ai_sign_in_open", { tile: tile.id }).then(() => true), `Couldn't open ${tile.label}'s page`);
    if (!opened) return appStudioAiCancel(false);
  }
  if (got.watch) asAi.timer = setInterval(() => appStudioAiPoll(false), AS_AI_POLL_MS);
  render();
}

async function appStudioAiConnect(tile) {
  const params = { tile: tile.id, model: asAi.pick };
  if (tile.kind === "entra") {
    const d = (asAi.deployments || []).find((x) => `${x.endpoint}|${x.deployment}` === asAi.pick);
    if (!d) return;
    Object.assign(params, { model: d.model, endpoint: d.endpoint, deployment: d.deployment });
  }
  asAi.busy = true;
  render();
  const got = await attempt(() => rpc("appstudio_ai_connect", params), `Couldn't connect ${tile.label}`);
  asAi.busy = false;
  if (!got) return render();
  toast(got.test?.model_found ? `${tile.label} is connected and is your default model. Nothing has been sent to it yet.`
    : `${tile.label} is connected, but its key can't see ${params.model}. Pick another model.`, !got.test?.model_found);
  appStudioAiReset();
  render();
}

function appStudioAiTile(tile, got) {
  const connected = tile.connections.length > 0;
  const chip = connected ? h("span", { class: "as-chip ok" }, "Connected")
    : tile.kind === "local" && tile.models.length ? h("span", { class: "as-chip" }, "Found Ollama")
      : !tile.allowed ? h("span", { class: "as-chip warn" }, "Policy stops it") : null;
  const sub = tile.kind === "key" ? (tile.key_hint ? `Key kept in Credential Manager, ending ${tile.key_hint}` : "Signs in on its own page, then KratosForge keeps the key")
    : tile.kind === "entra" ? "Your Microsoft sign-in. No key."
      : tile.models.length ? tile.models.slice(0, 3).join(" · ") : "Ollama isn't running on this PC";
  return h("button", { type: "button", class: `as-ai-tile${asAi.tile === tile.id ? " selected" : ""}`, "data-ai-tile": tile.id,
    disabled: !tile.allowed || (tile.kind === "local" && !tile.models.length) || asAi.busy,
    "aria-pressed": String(asAi.tile === tile.id), onclick: () => appStudioAiStart(tile) },
  h("span", { class: "as-ai-head" }, h("span", { class: `as-ai-mark as-ai-${tile.id}`, "aria-hidden": "true" }, AS_AI_MARKS[tile.id] || "AI"),
    h("b", {}, tile.label), chip),
  h("span", { class: "small" }, tile.note),
  h("span", { class: "muted-text small" }, sub));
}

const AS_AI_MARKS = { claude: "C", chatgpt: "G", copilot: "M", gemini: "G", mistral: "Mi", local: "PC" };

function appStudioAiSteps(at) {
  return h("ol", { class: "as-ai-steps", "aria-label": "Steps" }, AS_AI_STEPS.map((s, i) =>
    h("li", { class: i < at ? "done" : i === at ? "now" : "", "aria-current": i === at ? "step" : null }, `${i + 1} · ${s}`)));
}

function appStudioAiFlow(got) {
  const tile = got.tiles.find((t) => t.id === asAi.tile);
  if (!tile) return null;
  const cancel = btn("Cancel", null, () => appStudioAiCancel(true), "tool outline");
  const head = h("div", { class: "as-ai-flow-head" }, h("h2", {}, `Connecting ${tile.label}`));
  if (asAi.busy) return h("section", { class: "card pad as-ai-flow", "aria-busy": "true" }, head, h("p", { class: "muted-text" }, "Working…"));
  if (asAi.state === "watching" || asAi.state === "refused") {
    return h("section", { class: "card pad as-ai-flow", "aria-label": `Connecting ${tile.label}` }, head, appStudioAiSteps(1),
      h("p", {}, `${tile.label}'s own page is open in a KratosForge window. Sign in there, create a key named "KratosForge", then click its Copy button.`),
      tile.watch ? h("p", { class: "muted-text small", role: "status" }, "KratosForge picks up the key as soon as you copy it.")
        : btn("Use the key I copied", null, () => appStudioAiPoll(true), "tool primary"),
      asAi.message ? h("p", { class: "callout warn", role: "alert" }, asAi.message) : null,
      h("p", { class: "muted-text small" }, got.clipboard_note),
      h("div", { class: "row" }, cancel));
  }
  if (asAi.state === "expired") {
    return h("section", { class: "card pad as-ai-flow" }, head, h("p", { role: "alert" }, asAi.message),
      h("div", { class: "row" }, btn("Try again", null, () => appStudioAiStart(tile), "tool primary"), cancel));
  }
  const options = tile.kind === "entra"
    ? (asAi.deployments || []).map((d) => [`${d.endpoint}|${d.deployment}`, `${d.deployment} (${d.model}) · ${d.resource}`])
    : asAi.models.map((m) => [m, m]);
  const pick = h("select", { "aria-label": "Model", onchange: (e) => { asAi.pick = e.target.value; } },
    options.map(([v, label]) => h("option", { value: v, selected: v === asAi.pick }, label)));
  return h("section", { class: "card pad as-ai-flow", "aria-label": `Connecting ${tile.label}` }, head, appStudioAiSteps(2),
    asAi.hint ? h("p", { class: "small", role: "status" }, `${tile.label} key kept in Windows Credential Manager, ending ${asAi.hint}. If that isn't the key you meant, click Cancel and start again.`) : null,
    options.length ? h("label", { class: "field" }, h("span", {}, "Model"), pick)
      : h("p", { class: "muted-text" }, tile.kind === "entra" ? "Azure didn't list any model deployments your account can use. Ask your Azure admin for the Cognitive Services OpenAI User role." : "No models were found."),
    h("p", { class: "muted-text small" }, `Your descriptions are sent to ${tile.label} only after you allow app context for this connection. Nothing is sent now.`),
    h("div", { class: "row" }, btn("Connect and test", null, () => appStudioAiConnect(tile), "tool primary", { disabled: !options.length || !asAi.pick }), cancel));
}

// The tiles and the sign-in in progress, for the top of Model connections.
function appStudioAiSection(got) {
  const section = h("section", { class: "as-ai", "aria-label": "Connect an AI" },
    h("h2", {}, "Connect an AI"),
    h("p", { class: "muted-text small" }, "Click the AI you use. KratosForge opens its sign-in and keeps what it needs in Windows Credential Manager. Nothing to type."),
    h("div", { class: "as-ai-grid" }, got.tiles.map((t) => appStudioAiTile(t, got))));
  const flow = appStudioAiFlow(got);
  return flow ? [section, flow] : [section];
}
