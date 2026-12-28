// Settings > SQL > Temp folder (WR-449): a folder that isn't on a drive inside this PC gets a warning
// under the field, read with it by a screen reader and announced once while the person types; it clears
// for a folder on this PC, and IT's folder (set by policy) gets none. folder_on_this_pc is mocked: a share
// or Z: is away, anything else is on this PC (see harness.cjs for how to run it).
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const AWAY = /isn't on a drive inside this PC/;

let app;
const page = () => app.page;
const asked = () => app.calls.filter((c) => c.method === "folder_on_this_pc").map((c) => c.params.path);

before(async () => {
  if (skip) return;
  app = await openApp({
    mocks: {
      folder_on_this_pc: ({ path }) => ({ local: !(path.startsWith("\\\\") || /^z:/i.test(path)) }),
    },
  });
  app.errors.length = 0;
});

after(async () => { await app?.close(); });

const show = (value, isLocked = false) => page().evaluate(([v, l]) => {
  document.getElementById("temp-settings")?.remove();
  const s = { ...state.settings, sql_temp_dir: { value: v }, sql_warehouse_writes: { value: true }, wh_monitoring_auto: { value: [] } };
  for (const [key] of SQL_SETTINGS) s[key] = { value: 1 };
  const box = document.createElement("div");
  box.id = "temp-settings";
  box.append(sqlSettingsSection(s, (key) => l && key === "sql_temp_dir"));
  document.body.append(box);
}, [value, isLocked]);
const note = () => page().locator("#sql-temp-note");
const live = () => page().locator("#temp-settings [aria-live=polite]");
const field = () => page().getByRole("textbox", { name: "Temp folder" });

test("a saved share folder shows the warning, linked to the field, without announcing it", { skip }, async () => {
  await show("\\\\files\\team\\spill");
  await page().waitForFunction(() => !document.getElementById("sql-temp-note").hidden);
  assert.match(await note().textContent(), AWAY);
  assert.match(await note().getAttribute("class"), /git-warn/, "the warning style, not an error");
  assert.strictEqual(await field().getAttribute("aria-describedby"), "sql-temp-note");
  assert.strictEqual(await live().textContent(), "", "nothing announced for what was already saved");
  assert.deepStrictEqual(app.errors, []);
});

test("typing a folder away announces the warning once, and a folder on this PC clears it", { skip }, async () => {
  await show("C:\\Temp\\kf");
  await page().waitForFunction(() => document.getElementById("sql-temp-note").hidden);
  await field().fill("Z:\\spill");
  await page().waitForFunction(() => !document.getElementById("sql-temp-note").hidden);
  assert.match(await live().textContent(), AWAY);
  await field().fill("Z:\\spill\\more");
  await page().waitForTimeout(500);
  assert.match(await live().textContent(), AWAY, "still the one announcement, not a new one");
  await field().fill("D:\\local");
  await page().waitForFunction(() => document.getElementById("sql-temp-note").hidden);
  assert.strictEqual(await note().textContent(), "");
  assert.strictEqual(await live().textContent(), "");
  assert.ok(asked().includes("D:\\local"));
  assert.deepStrictEqual(app.errors, []);
});

test("IT's folder, set by policy, gets no warning and isn't checked", { skip }, async () => {
  const before = asked().length;
  await show("\\\\files\\it\\spill", true);
  await page().waitForTimeout(300);
  assert.strictEqual(await note().isHidden(), true);
  assert.strictEqual(asked().length, before);
  assert.deepStrictEqual(app.errors, []);
});
