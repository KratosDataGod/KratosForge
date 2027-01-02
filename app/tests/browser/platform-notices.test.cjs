// Platform notices (Preview) against the real engine: routes set in Settings > Notifications,
// and the bell's Platform filter listing what's still open (see harness.cjs for how to run it).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { playwright, openApp, SETTINGS_FOLDS_OPEN } = require("./harness.cjs");

let app;
const SHOTS = process.env.SCREENSHOT_DIR;
const skip = !playwright && "Playwright is not installed";
const page = () => app.page;
const HOOK = "https://127.0.0.1:9/webhookb2/abc?sig=SECRET123";  // refused at once: Teams "didn't answer"
const event = (kind, id, title, extra = {}) => ({ kind, id, title, at: "2026-10-21T08:00:00+00:00", domain: "finance", env: "prod",
  detail: kind.startsWith("shortcut.") ? "Its target folder no longer exists" : "Because I need the Q3 numbers",
  to: { roles: ["platform_admin"] }, open: kind.startsWith("shortcut.") ? { view: "shortcuts", tab: "health" } : { view: "platform", tab: "requests" }, ...extra });

before(async () => {
  if (skip) return;
  app = await openApp({
    storage: SETTINGS_FOLDS_OPEN,
    engine: ["app_settings", "save_app_settings", "platform_notify", "platform_notify_settings", "platform_notify_save", "platform_notify_open", "mail_server_save", "mail_server_forget"],
    mocks: { readiness_check: () => [], platform_domains: () => [{ id: "finance", name: "Finance" }, { id: "sales", name: "Sales" }] },
  });
  await page().waitForFunction(() => typeof platformNoticesSection === "function" && !!state.settings);
  app.errors.length = 0;
});
after(async () => { if (app) await app.close(); });

test("adding a route shows only its host, and editing keeps the address", { skip }, async () => {
  await page().evaluate(() => go("settings"));
  await page().getByRole("button", { name: "Add a route" }).click();
  await page().fill("#pn-name", "Data platform admins");
  await page().fill("#pn-url", HOOK);
  await page().getByLabel("Request waiting on someone").check();
  await page().getByRole("button", { name: "Save", exact: true }).click();
  await page().waitForSelector(".pn-routes");
  const text = await page().textContent(".pn-settings");
  assert.ok(text.includes("Data platform admins") && text.includes("127.0.0.1") && text.includes("Teams webhook") && text.includes("address hidden"));
  assert.ok(!text.includes("SECRET123"));
  await page().locator(".pn-routes").getByRole("button", { name: "Edit" }).click();
  assert.strictEqual(await page().inputValue("#pn-url"), "");
  assert.ok(await page().locator("#pn-name").isDisabled());
  await page().getByLabel("Finance").check();
  await page().getByRole("button", { name: "Save", exact: true }).click();
  await page().waitForFunction(() => document.querySelector(".pn-routes")?.textContent.includes("finance"));
  const saved = await page().evaluate(() => rpc("platform_notify_settings", {}));
  assert.deepStrictEqual(saved.routes[0], { name: "Data platform admins", kinds: ["request.waiting"], domains: ["finance"], url_set: true, kind: "teams", host: "127.0.0.1" });
});

test("quiet hours and exemptions save from the section", { skip }, async () => {
  await page().fill("#pn-quiet", "20:00-07:00");
  await page().press("#pn-quiet", "Tab");
  await page().waitForFunction(async () => (await rpc("platform_notify_settings", {})).quiet === "20:00-07:00");
  await page().getByLabel("Warnings (governance marks these)").check();
  await page().waitForFunction(async () => (await rpc("platform_notify_settings", {})).quiet_exempt.includes("warn"));
  await page().fill("#pn-quiet", "");
  await page().press("#pn-quiet", "Tab");
  await page().waitForFunction(async () => (await rpc("platform_notify_settings", {})).quiet === "");
});

test("with nothing waiting, the section shows no stray text after quiet hours", { skip }, async () => {
  await page().evaluate(() => go("settings"));
  await page().waitForSelector(".pn-settings .pn-quiet");
  const stray = await page().evaluate(() => {
    const box = document.querySelector(".pn-settings");
    return { waiting: !!box.querySelector(".pn-waiting-line"),
      texts: [...box.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => n.textContent) };
  });
  assert.deepStrictEqual(stray, { waiting: false, texts: [] });
  assert.ok(!/\bnull\b|\bundefined\b/.test(await page().textContent(".pn-settings")));
});

test("the bell lists open notices, never a request's reason, and the ones Teams didn't take", { skip }, async () => {
  await page().evaluate(([a, b]) => rpc("platform_notify", { events: [a, b] }), [
    event("request.waiting", "r1", "Access to LH_Gold_Sales"),
    event("shortcut.broken", "s1", "Customers_Silver"),
  ]);
  await page().evaluate(() => go("settings"));
  await page().waitForFunction(() => document.querySelector(".pn-waiting-line"));
  if (SHOTS) await page().locator(".pn-settings").screenshot({ path: path.join(SHOTS, "platform-notices-settings.png") });
  await page().evaluate(() => toggleTray(true));
  await page().getByRole("button", { name: /^Platform \d/ }).click();
  const tray = await page().textContent(".tray");
  for (const part of ["Platform 1", "Access to LH_Gold_Sales", "waits on platform admins", "Open in Data mesh > Requests",
    "1 notice hasn't reached Teams", "Teams didn't answer. It waits on this PC", "Details", "as far as this PC's notices know"]) assert.ok(tray.includes(part), part);
  assert.ok(!tray.includes("Q3") && !tray.includes("SECRET123"));
  assert.ok(!tray.includes("Customers_Silver"), "no route takes shortcut notices, so it wasn't posted");
  if (SHOTS) await page().locator(".tray").screenshot({ path: path.join(SHOTS, "platform-notices-bell.png") });
  await page().getByRole("button", { name: "Open in Data mesh > Requests" }).click();
  assert.strictEqual(await page().evaluate(() => [state.view, state.meta.tab].join(":")), "metadata:requests");
});

test("an email route sends through the company mail server, whose password never comes back", { skip }, async () => {
  await page().evaluate(() => go("settings"));
  await page().locator(".pn-mail").getByRole("button", { name: "Set up" }).click();
  await page().fill("#ms-host", "smtp.contoso.com");
  await page().fill("#ms-sender", "kratosforge@contoso.com");
  await page().getByRole("button", { name: "Save", exact: true }).click();
  await page().waitForFunction(() => document.querySelector(".pn-mail")?.textContent.includes("smtp.contoso.com:587"));
  assert.ok((await page().textContent(".pn-mail")).includes("STARTTLS required"));
  await page().getByRole("button", { name: "Add a route" }).click();
  await page().fill("#pn-name", "admins-mail");
  await page().getByRole("radio", { name: /^Email/ }).check();
  assert.ok(await page().locator("#pn-url").isHidden());
  await page().fill("#pn-to", "ana@contoso.com; li@contoso.com");
  assert.ok((await page().textContent(".pn-route .note-box")).includes("Mail goes through smtp.contoso.com"));
  if (SHOTS) await page().locator(".dialog").screenshot({ path: path.join(SHOTS, "platform-notices-email-route.png") });
  await page().getByRole("button", { name: "Save", exact: true }).click();
  await page().waitForFunction(() => document.querySelector(".pn-routes")?.textContent.includes("admins-mail"));
  const row = await page().textContent(".pn-routes");
  assert.ok(row.includes("Email") && row.includes("2 people, through smtp.contoso.com") && !row.includes("ana@contoso.com"));
  const saved = await page().evaluate(() => rpc("platform_notify_settings", {}));
  assert.ok(!JSON.stringify(saved).includes("ana@contoso.com"));
  assert.strictEqual(saved.routes.find((r) => r.name === "admins-mail").kind, "email");
  if (SHOTS) await page().locator(".pn-settings").screenshot({ path: path.join(SHOTS, "platform-notices-email-settings.png") });
  await page().evaluate(async (s) => {  // back to one route and no mail server, for the next test
    await rpc("platform_notify_save", { routes: s.routes.filter((r) => r.name !== "admins-mail").map((r) => ({ name: r.name, kinds: r.kinds, domains: r.domains })),
      quiet: s.quiet, quiet_exempt: s.quiet_exempt });
    await rpc("mail_server_forget", {});
    go("settings");
  }, saved);
  await page().waitForFunction(() => document.querySelector(".pn-mail")?.textContent.includes("Not set"));
});

test("removing a route asks first", { skip }, async () => {
  await page().evaluate(() => go("settings"));
  await page().locator(".pn-routes").getByRole("button", { name: "Edit" }).click();
  await page().getByRole("button", { name: "Remove route" }).click();
  await page().getByRole("button", { name: "Remove", exact: true }).click();
  await page().waitForFunction(async () => (await rpc("platform_notify_settings", {})).routes.length === 0);
});

test("no page errors", { skip }, () => assert.deepStrictEqual(app.errors, []));
