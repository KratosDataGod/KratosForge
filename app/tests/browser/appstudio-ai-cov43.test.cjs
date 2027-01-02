// App Studio > Model connections > Connect an AI (appstudio-ai.js): the two paths the tile tests don't walk. A
// key tile whose key is kept already goes straight to choosing a model and names only the key's last four
// characters; a sign-in whose key page timed out says so and offers Try again, which starts the watch afresh.
// The engine and shell are fakes: nothing leaves this test.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const TILE = (id, label, more = {}) => ({ id, label, provider: id, kind: "key", page: `https://${id}.example/keys`, watch: true,
  note: `${label} note`, allowed: true, key_hint: "", connections: [], suggested: [], models: [], ...more });
const EXPIRED = "Claude's key page was open for 15 minutes without a key being copied. Try again when you're ready.";
let app;
const page = () => app.page;
const calls = (m) => app.calls.filter((c) => c.method === m).map((c) => c.params);
const flow = () => page().locator(".as-ai-flow");

before(async () => {
  if (skip) return;
  app = await openApp({
    mocks: {
      app_settings: () => ({ show_preview: true }),
      appstudio_home: () => ({ templates: [], projects: [], targets: [] }),
      appstudio_connections: () => ({ policy: { enabled: true, sample_rows: false }, providers: [], connections: [], default: "" }),
      appstudio_ai_tiles: () => ({ clipboard_note: "Windows clipboard history (Win+V) may still hold a copied key.", tiles: [
        TILE("claude", "Claude"),
        TILE("chatgpt", "ChatGPT", { key_hint: "Qr7t", suggested: ["gpt-5.1", "gpt-5.1-mini"] })] }),
      appstudio_ai_key_watch: (p) => {
        if (p.tile) return { watch_id: `w-${p.tile}-${calls("appstudio_ai_key_watch").filter((c) => c.tile).length}`, tile: p.tile, watch: true, state: "watching" };
        if (p.stop) return { watch_id: p.watch_id, state: "stopped" };
        return { watch_id: p.watch_id, state: "expired", message: EXPIRED, models: [] };
      },
      appstudio_ai_connect: (p) => ({ connection: { id: "c1", name: p.tile }, test: { model_found: true, models: [p.model] } }),
    },
  });
  await page().evaluate(() => { state.view = "appStudio"; appStudio.connections = true; render(); });
  await page().locator(".as-ai-grid").waitFor();
});
after(async () => { await app?.close(); });

test("a key kept already: no sign-in, straight to the model, naming only the key's last four characters", { skip }, async () => {
  app.calls.length = 0;
  assert.match(await page().locator("[data-ai-tile=chatgpt]").textContent(), /Key kept in Credential Manager, ending Qr7t/);
  await page().locator("[data-ai-tile=chatgpt]").click();
  const model = flow().getByRole("combobox", { name: "Model" });
  await model.waitFor();
  assert.deepStrictEqual(await model.locator("option").allTextContents(), ["gpt-5.1", "gpt-5.1-mini"]);
  assert.strictEqual(await flow().locator('[role="status"]').textContent(),
    "ChatGPT key kept in Windows Credential Manager, ending Qr7t. If that isn't the key you meant, click Cancel and start again.");
  assert.strictEqual(await flow().locator('.as-ai-steps [aria-current="step"]').textContent(), "3 · Pick a model and test");
  assert.deepStrictEqual(calls("appstudio_ai_key_watch"), [], "a kept key starts no watch");
  await model.selectOption("gpt-5.1-mini");
  await page().getByRole("button", { name: "Connect and test" }).click();
  await flow().waitFor({ state: "detached" });
  assert.deepStrictEqual(calls("appstudio_ai_connect"), [{ tile: "chatgpt", model: "gpt-5.1-mini" }]);
});

test("a key page that timed out says so; Try again starts a new watch, Cancel stops it", { skip }, async () => {
  app.calls.length = 0;
  await page().locator("[data-ai-tile=claude]").click();
  const alert = flow().locator('[role="alert"]');
  await alert.waitFor({ timeout: 5000 });
  assert.strictEqual(await alert.textContent(), EXPIRED);
  assert.deepStrictEqual(await flow().locator("button").allTextContents(), ["Try again", "Cancel"]);
  const polls = calls("appstudio_ai_key_watch").filter((c) => c.watch_id && !c.stop).length;
  await page().waitForTimeout(1500);
  assert.strictEqual(calls("appstudio_ai_key_watch").filter((c) => c.watch_id && !c.stop).length, polls, "an expired watch is polled no more");
  await flow().getByRole("button", { name: "Try again" }).click();
  await page().waitForFunction(() => asAi.watch === "w-claude-2");
  await flow().getByRole("button", { name: "Cancel" }).click();
  await flow().waitFor({ state: "detached" });
  assert.deepStrictEqual(calls("appstudio_ai_key_watch").filter((c) => c.tile), [{ tile: "claude" }, { tile: "claude" }]);
  assert.deepStrictEqual(calls("appstudio_ai_key_watch").filter((c) => c.stop), [{ watch_id: "w-claude-2", stop: true }]);
});

test("no page errors", { skip }, () => {
  assert.deepStrictEqual(app.errors, []);
});
