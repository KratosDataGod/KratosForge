// Settings > Mobile companion (companion.js, MC-006), a developer preview, against a fake engine: the tab
// shows only when the engine's developer flag is on; the switch; Pair a phone draws the QR code in the
// page and counts down; a phone waiting to pair opens the Allow dialog with the code to compare and
// Monitor only chosen; Remove and Disconnect all phones confirm first; Allow from phone switches.
// axe covers dialogs: companion.js:companionAsk
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp, axeSource, axeFindings } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const noAxe = skip || (!axeSource && "axe-core is not installed");  // the cases that run axe
const NOW = Math.floor(Date.now() / 1000);
const QR = "kfpair:1?id=pr_0123456789abcdef&pc=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA&k=BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB&x=1790000000&a=192.168.1.20%3A50123";

let app;
let world;
const page = () => app.page;

function fresh() {
  return {
    available: true, ready: true, on: false, waiting: [],
    phones: [{ id: "dv_1", name: "Chris's iPhone", platform: "ios", paired_at: NOW - 86400 * 2, expires_at: NOW + 86400 * 88,
      last_used_at: NOW - 120, grant: "monitor", connected: false }],
    schedules: [
      { id: "s_pl", label: "Pipeline: Daily sales load", kind: "pipeline", allowed: true, state: "ready" },
      { id: "s_nb", label: "Refresh customer dims", kind: "notebook", allowed: true, state: "changed" },
      { id: "s_wk", label: "Weekly archive", kind: "notebook", allowed: false, state: "" }],
  };
}

function status() {
  if (!world.available) return { available: false };
  return { available: true, ready: world.ready, problem: world.ready ? "" : "This PC can't keep the companion's keys safely.",
    on: world.on, listening: world.on ? ["192.168.1.20"] : [], port: world.on ? 50123 : null, relay: { set: false, connected: false },
    phones: world.phones, waiting: world.waiting, schedules: world.schedules, schedules_problem: "" };
}

before(async () => {
  if (skip) return;
  app = await openApp({
    viewport: { width: 1280, height: 1000 },
    engine: ["app_settings"],
    mocks: {
      companion_status: () => status(),
      companion_set_on: (p) => { world.on = !!p.on; return status(); },
      companion_pair: () => ({ id: "pr_0123456789abcdef", qr: QR, expires_in: 120 }),
      companion_cancel_pair: () => status(),
      companion_decide: (p) => {
        world.waiting = [];
        if (p.approve) world.phones = [...world.phones, { id: "dv_2", name: "Pixel 8", platform: "android", paired_at: NOW,
          expires_at: NOW + 86400 * 90, last_used_at: null, grant: p.grant, connected: false }];
        return status();
      },
      companion_remove: (p) => { world.phones = world.phones.filter((x) => x.id !== p.device_id); return status(); },
      companion_disconnect_all: () => { world.on = false; return status(); },
      companion_allow: (p) => {
        world.schedules = world.schedules.map((s) => s.id === p.schedule_id ? { ...s, allowed: p.allowed, state: p.allowed ? "ready" : "" } : s);
        return status();
      },
    },
  });
  await page().waitForFunction(() => typeof go === "function" && typeof renderCompanionTab === "function" && !!document.querySelector(".rail-item"));
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });
beforeEach(async () => {
  world = fresh();
  if (!app) return;
  app.calls.length = 0;
  await page().evaluate(() => { closeDialog(); comp.pairing = null; comp.asked.clear(); clearTimeout(comp.timer); });
});

async function openTab() {
  await page().evaluate(() => { go("home"); state.settingsTab = "companion"; go("settings"); });
  await page().locator(".companion .card").first().waitFor({ timeout: 10000 });
}
const box = () => page().locator(".companion");
async function waitCall(method) {
  for (let i = 0; i < 200 && !app.calls.some((c) => c.method === method); i++) await page().waitForTimeout(25);
  return app.calls.find((c) => c.method === method);
}

test("without the developer flag there is no Mobile companion tab", { skip }, async () => {
  world.available = false;
  await page().evaluate(() => { go("home"); state.settingsTab = "companion"; go("settings"); });
  await page().locator('.page.settings [role="tab"]').first().waitFor();
  const tabs = await page().locator('.page.settings [role="tab"]').allTextContents();
  assert.ok(!tabs.some((t) => /Mobile companion/.test(t)), tabs.join("|"));
  assert.match(await page().locator('.page.settings [role="tab"][aria-selected="true"]').textContent(), /^General/);
});

test("off: one switch, Pair a phone can't be used, phones listed", { skip: noAxe }, async () => {
  await openTab();
  assert.match(await page().locator('.page.settings [role="tab"][aria-selected="true"]').textContent(), /^Mobile companion/);
  const text = await box().textContent();
  assert.match(text, /Mobile companion.*Preview.*Developer build only/);
  assert.match(text, /Let phones connect to this PC.*Off\. No phone can reach this PC\./);
  assert.ok(await box().getByRole("button", { name: "Pair a phone" }).isDisabled());
  assert.match(text, /Chris's iPhone.*iOS.*Monitor only/);
  assert.ok(await box().getByRole("button", { name: "Disconnect all phones" }).isDisabled());
  assert.deepStrictEqual(await axeFindings(page(), "#view .companion"), []);
});

test("turning it on, pairing draws the QR code in the page, and Cancel takes it away", { skip: noAxe }, async () => {
  await openTab();
  await box().getByRole("checkbox", { name: "Let phones connect to this PC" }).check();
  assert.deepStrictEqual((await waitCall("companion_set_on")).params, { on: true });
  await box().getByText(/Listening on 192\.168\.1\.20, port 50123\./).waitFor();
  await box().getByRole("button", { name: "Pair a phone" }).click();
  const qr = box().getByRole("img", { name: "Pairing code as a QR code" });
  await qr.waitFor();
  assert.match(await qr.locator("path").getAttribute("d"), /^M\d+ \d+h1v1h-1z/);
  assert.match(await box().textContent(), /Open KratosForge Mobile, tap Pair a PC, then scan this code\..*This code works for (1 min|2 min)/);
  // The code's text is only drawn: it isn't in the page as text or in an attribute.
  assert.ok(!(await page().content()).includes("kfpair:"));
  assert.deepStrictEqual(await axeFindings(page(), "#view .companion"), []);
  await box().getByRole("button", { name: "Cancel" }).click();
  assert.deepStrictEqual((await waitCall("companion_cancel_pair")).params, { request_id: "pr_0123456789abcdef" });
  await box().getByRole("button", { name: "Pair a phone" }).waitFor();
  assert.strictEqual(await qr.count(), 0);
});

test("a phone waiting to pair opens the Allow dialog with its code, Monitor only chosen", { skip: noAxe }, async () => {
  world.on = true;
  world.waiting = [{ id: "pr_0123456789abcdef", name: "Pixel 8", platform: "android", code: "482913", expires_in: 100 }];
  await openTab();
  const dialog = page().getByRole("dialog", { name: "Let Pixel 8 connect to this PC?" });
  await dialog.waitFor();
  assert.match(await dialog.textContent(), /Android\. Check this matches the code on your phone\.482 913.*What the phone may do.*The pairing ends in 90 days/);
  assert.ok(await dialog.getByRole("radio", { name: /Monitor only/ }).isChecked());
  assert.deepStrictEqual(await axeFindings(page(), ".dialog"), []);
  await dialog.getByRole("radio", { name: "Monitor and run allowed items" }).check();
  await dialog.getByRole("button", { name: "Allow" }).click();
  assert.deepStrictEqual((await waitCall("companion_decide")).params,
    { request_id: "pr_0123456789abcdef", approve: true, grant: "monitor_and_run" });
  await box().getByText("Pixel 8").waitFor();
  assert.match(await box().textContent(), /Pixel 8.*Android.*Never.*Monitor and run allowed items/);
});

test("Deny sends a denial and stores nothing", { skip }, async () => {
  world.on = true;
  world.waiting = [{ id: "pr_aaaaaaaaaaaaaaaa", name: "Pixel 8", platform: "android", code: "111222", expires_in: 100 }];
  await openTab();
  await page().getByRole("dialog").getByRole("button", { name: "Deny" }).click();
  assert.deepStrictEqual((await waitCall("companion_decide")).params, { request_id: "pr_aaaaaaaaaaaaaaaa", approve: false, grant: "monitor" });
  assert.ok(!(await box().textContent()).includes("Pixel 8"));
});

test("Remove confirms first, then removes the phone", { skip }, async () => {
  world.on = true;
  await openTab();
  await box().getByRole("button", { name: "Remove" }).click();
  const dialog = page().getByRole("dialog", { name: "Remove Chris's iPhone?" });
  await dialog.getByRole("button", { name: "Cancel" }).click();
  assert.ok(!app.calls.some((c) => c.method === "companion_remove"));
  await box().getByRole("button", { name: "Remove" }).click();
  await page().getByRole("dialog", { name: "Remove Chris's iPhone?" }).getByRole("button", { name: "Remove" }).click();
  assert.deepStrictEqual((await waitCall("companion_remove")).params, { device_id: "dv_1" });
  await box().getByText("No phones are paired with this PC.").waitFor();
});

test("Disconnect all phones confirms, then phones are off", { skip }, async () => {
  world.on = true;
  await openTab();
  await box().getByRole("button", { name: "Disconnect all phones" }).click();
  const dialog = page().getByRole("dialog", { name: "Disconnect all phones?" });
  assert.match(await dialog.textContent(), /The phone loses its connection now, and Let phones connect to this PC turns off\. They stay paired/);
  await dialog.getByRole("button", { name: "Disconnect all phones" }).click();
  await waitCall("companion_disconnect_all");
  await box().getByText("Off. No phone can reach this PC.").waitFor();
});

test("Allow from phone: switches, the changed tag and Allow again", { skip }, async () => {
  world.on = true;
  await openTab();
  const text = await box().textContent();
  assert.match(text, /Pipeline: Daily sales load.*Pipeline.*Allowed.*Refresh customer dims.*Notebook.*Changed since you allowed it.*Weekly archive/);
  await box().getByRole("button", { name: "Allow again" }).click();
  assert.deepStrictEqual((await waitCall("companion_allow")).params, { schedule_id: "s_nb", allowed: true });
  app.calls.length = 0;
  await box().getByRole("checkbox", { name: "Allow Weekly archive from phone" }).check();
  assert.deepStrictEqual((await waitCall("companion_allow")).params, { schedule_id: "s_wk", allowed: true });
  assert.deepStrictEqual(app.errors, []);
});

test("without keys the page says why and offers nothing", { skip }, async () => {
  world.ready = false;
  await openTab();
  assert.match(await box().textContent(), /can't keep the companion's keys safely/);
  assert.strictEqual(await box().getByRole("checkbox").count(), 0);
});
