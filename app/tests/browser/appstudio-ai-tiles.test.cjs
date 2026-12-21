// App Studio > Model connections > Connect an AI (WR-776) against a faked engine and shell: click Claude, its
// key page opens in the shell's sign-in window, the engine finds the copied key, the window closes, a model is
// picked and connected. Mistral waits for "Use the key I copied"; Copilot models list Azure deployments; the
// page never holds a key, only its last four characters. Nothing leaves this test.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const KEY_END = "Wx9z";
const TILE = (id, label, provider, kind, more = {}) => ({ id, label, provider, kind, page: kind === "key" ? `https://${id}.example/keys` : "",
  watch: id !== "mistral", note: `${label} note`, allowed: true, key_hint: "", connections: [], suggested: [], models: [], ...more });
const TILES = () => ({ clipboard_note: "Windows clipboard history (Win+V) may still hold a copied key.", tiles: [
  TILE("claude", "Claude", "anthropic", "key", { suggested: ["claude-sonnet-5-5"] }),
  TILE("chatgpt", "ChatGPT", "openai", "key"),
  TILE("copilot", "Microsoft Copilot models", "azure-openai", "entra"),
  TILE("gemini", "Gemini", "gemini", "key", { allowed: false }),
  TILE("mistral", "Mistral", "mistral", "key"),
  TILE("local", "On this PC", "ollama", "local", { models: ["llama3.3", "phi-4"] })] });
let polls = 0;
let app;
const page = () => app.page;
const calls = (m) => app.calls.filter((c) => c.method === m).map((c) => c.params);
const shell = () => page().evaluate(() => window.__fdShellCalls.map((c) => c.cmd));
const axe = async (where) => { if (axeSource) assert.deepStrictEqual(await axeFindings(page(), "#view"), [], where); };

before(async () => {
  if (skip) return;
  app = await openApp({
    mocks: {
      app_settings: () => ({ show_preview: true }),
      appstudio_home: () => ({ templates: [], projects: [], targets: [] }),
      appstudio_connections: () => ({ policy: { enabled: true, sample_rows: false }, providers: [], connections: [], default: "" }),
      appstudio_ai_tiles: TILES,
      appstudio_ai_key_watch: (p) => {
        if (p.tile) return { watch_id: `w-${p.tile}`, tile: p.tile, page: "", watch: p.tile !== "mistral", state: "watching" };
        if (p.stop) return { watch_id: p.watch_id, state: "stopped" };
        polls += 1;
        if (p.watch_id === "w-mistral" && !p.use_copied) return { watch_id: p.watch_id, state: "watching", message: "", models: [] };
        if (p.watch_id === "w-mistral" || polls >= 2) {
          return { watch_id: p.watch_id, state: "saved", message: "", models: ["claude-sonnet-5-5", "claude-opus-5-5"], hint: KEY_END };
        }
        return { watch_id: p.watch_id, state: "watching", message: "", models: [] };
      },
      appstudio_ai_azure_deployments: () => ({ deployments: [{ resource: "contoso", endpoint: "https://contoso.openai.azure.com", deployment: "gpt5", model: "gpt-5.1" }] }),
      appstudio_ai_connect: (p) => ({ connection: { id: "c1", name: p.tile, key_ref: "credman:KratosForge/appstudio-x" }, test: { model_found: true, models: [p.model] } }),
    },
  });
  await page().evaluate(() => { state.view = "appStudio"; appStudio.connections = true; render(); });
  await page().locator(".as-ai-grid").waitFor();
});

after(async () => { await app?.close(); });

test("the tiles: one per AI, a policy-stopped one can't be clicked, the form is behind By hand", { skip }, async () => {
  const names = await page().locator(".as-ai-tile b").allInnerTexts();
  assert.deepStrictEqual(names, ["Claude", "ChatGPT", "Microsoft Copilot models", "Gemini", "Mistral", "On this PC"]);
  assert.strictEqual(await page().locator("[data-ai-tile=gemini]").isDisabled(), true);
  assert.match(await page().locator("[data-ai-tile=local]").textContent(), /Found Ollama[\s\S]*llama3\.3 · phi-4/);
  assert.strictEqual(await page().locator(".as-conn-form").isVisible(), false, "no form to fill in unless asked for");
  await axe("tiles");
});

test("Claude: its page opens, the copied key is found, the window closes, a model is connected", { skip }, async () => {
  polls = 0;
  await page().locator("[data-ai-tile=claude]").click();
  await page().getByRole("region", { name: "Connecting Claude" }).waitFor();
  assert.match(await page().locator(".as-ai-flow").textContent(), /Claude's own page is open[\s\S]*picks up the key as soon as you copy it[\s\S]*Win\+V/);
  assert.ok((await shell()).includes("ai_sign_in_open"));
  assert.deepStrictEqual(await page().evaluate(() => window.__fdShellCalls.find((c) => c.cmd === "ai_sign_in_open").args), { tile: "claude" });
  await axe("watching");
  await page().getByText(`ending ${KEY_END}`, { exact: false }).waitFor();
  assert.ok((await shell()).includes("ai_sign_in_close"), "the window closes once the key is kept");
  assert.match(await page().locator(".as-ai-flow").textContent(), /Nothing is sent now/);
  await page().locator(".as-ai-flow").getByRole("combobox", { name: "Model" }).selectOption("claude-opus-5-5");
  await axe("pick a model");
  await page().getByRole("button", { name: "Connect and test" }).click();
  await page().locator(".as-ai-flow").waitFor({ state: "detached" });
  assert.deepStrictEqual(calls("appstudio_ai_connect").at(-1), { tile: "claude", model: "claude-opus-5-5" });
  assert.deepStrictEqual(app.errors, []);
});

test("Mistral waits for Use the key I copied; Cancel stops the watch and closes the window", { skip }, async () => {
  await page().locator("[data-ai-tile=mistral]").click();
  await page().getByRole("button", { name: "Use the key I copied" }).click();
  await page().getByText(`ending ${KEY_END}`, { exact: false }).waitFor();
  await page().getByRole("button", { name: "Cancel" }).click();
  await page().locator(".as-ai-flow").waitFor({ state: "detached" });
  await page().locator("[data-ai-tile=chatgpt]").click();
  await page().getByRole("region", { name: "Connecting ChatGPT" }).waitFor();
  await page().evaluate(() => window.__fdEmit("ai-signin", { open: false }));
  await page().locator(".as-ai-flow").waitFor({ state: "detached" });
  assert.ok(calls("appstudio_ai_key_watch").some((p) => p.watch_id === "w-chatgpt" && p.stop), "closing the window stops the watch");
});

test("Copilot models list Azure deployments; On this PC offers Ollama's models", { skip }, async () => {
  await page().locator("[data-ai-tile=copilot]").click();
  await page().locator(".as-ai-flow").getByRole("combobox", { name: "Model" }).waitFor();
  assert.match(await page().locator(".as-ai-flow").getByRole("combobox", { name: "Model" }).textContent(), /gpt5 \(gpt-5\.1\) · contoso/);
  await page().getByRole("button", { name: "Connect and test" }).click();
  await page().locator(".as-ai-flow").waitFor({ state: "detached" });
  assert.deepStrictEqual(calls("appstudio_ai_connect").at(-1),
    { tile: "copilot", model: "gpt-5.1", endpoint: "https://contoso.openai.azure.com", deployment: "gpt5" });
  await page().locator("[data-ai-tile=local]").click();
  await page().getByRole("button", { name: "Connect and test" }).click();
  await page().locator(".as-ai-flow").waitFor({ state: "detached" });
  assert.deepStrictEqual(calls("appstudio_ai_connect").at(-1), { tile: "local", model: "llama3.3" });
  assert.deepStrictEqual(app.errors, []);
});
