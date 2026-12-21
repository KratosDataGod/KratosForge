// Query history on the Warehouse page (sqlhistory.js), what the other tests leave unchecked: what is
// kept of a run's SQL (cut at 20,000 characters) and of an error (120 characters), entries that aren't
// runs, the shared budget at exactly its limit, which run goes first when the budget is over, a full
// storage given up on at once, the 500 tries at a full storage, and the History list's filter, timing,
// affected count, Clear history's red button and wording, and its icons.
// Everything is in this PC's storage; nothing runs.
// Mutation batch 786 (docs/quality/mutation/batch-786.md).
const { test, before, after, beforeEach } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
let app;
const page = () => app.page;
const wh = (id) => ({ kind: "warehouse", workspace_id: "ws1", workspace_name: "Sales Dev", item_id: id, name: `WH_${id}` });
const WH = wh("zz");

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {} });
});
after(async () => { await app?.close(); });
beforeEach(async () => {
  if (skip) return;
  await page().evaluate(() => {
    closeDialog(); toastClose();
    document.getElementById("hist-host")?.remove();
    sqlPage.whHistoryFilter = "";
    Object.keys(localStorage).filter((k) => k.startsWith(SQL_HISTORY_PREFIX)).forEach((k) => localStorage.removeItem(k));
  });
  app.errors.length = 0;
});

test("a run's SQL is kept whole up to 20,000 characters, and cut after", { skip }, async () => {
  const out = await page().evaluate((w) => {
    sqlHistoryAdd(w, { sql: "a".repeat(20000), at: 1, state: "completed" });
    sqlHistoryAdd(w, { sql: "b".repeat(20001), at: 2, state: "completed" });
    return sqlHistory(w).map((e) => ({ ...e, sql: `${e.sql[0]}${e.sql.length}` }));
  }, WH);
  assert.deepStrictEqual(out, [{ sql: "b20000", at: 2, state: "completed", cut: true }, { sql: "a20000", at: 1, state: "completed" }]);
});

test("an error keeps its first 120 characters; entries that aren't runs are skipped", { skip }, async () => {
  const out = await page().evaluate((w) => {
    localStorage.setItem(sqlHistoryKey(w), JSON.stringify([null, { sql: 5 }, { sql: "SELECT 1", at: 1 }]));
    return [sqlHistoryError("x".repeat(200)).length, sqlHistory(w).map((e) => e.sql)];
  }, WH);
  assert.deepStrictEqual(out, [120, ["SELECT 1"]]);
});

// Another warehouse's one run, padded so all history comes to `total` characters once `entry` is added here.
const atBudget = (total) => page().evaluate(([w, other, total]) => {
  const entry = { sql: "SELECT 1", at: 5, state: "completed" };
  const pad = (n) => [{ sql: "x".repeat(n), at: 0, state: "completed" }];
  const fixed = JSON.stringify([entry]).length + JSON.stringify(pad(0)).length;
  localStorage.setItem(sqlHistoryKey(other), JSON.stringify(pad(total - fixed)));
  sqlHistoryAdd(w, entry);
  return localStorage.getItem(sqlHistoryKey(other)) !== null;
}, [WH, wh("oo"), total]);

test("history at exactly 500,000 characters keeps every run; one more drops the oldest", { skip }, async () => {
  assert.strictEqual(await atBudget(500000), true);
  await page().evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith(SQL_HISTORY_PREFIX)).forEach((k) => localStorage.removeItem(k)));
  assert.strictEqual(await atBudget(500001), false);
});

test("over the budget, a warehouse's own older runs go, down to its newest", { skip }, async () => {
  const out = await page().evaluate((w) => {
    localStorage.setItem(sqlHistoryKey(w), JSON.stringify([{ sql: "x".repeat(490000), at: 1, state: "completed" }]));
    sqlHistoryAdd(w, { sql: "y".repeat(20000), at: 2, state: "completed" });
    return sqlHistory(w).map((e) => e.at);
  }, WH);
  assert.deepStrictEqual(out, [2]);
});

test("over the budget, the run with the oldest time goes first, a run with no time counting as oldest", { skip }, async () => {
  // Both ways round, so the order the storage lists its keys in doesn't matter.
  for (const [big, small] of [["a1", "b1"], ["b1", "a1"]]) {
    const kept = await page().evaluate(([w, big, small]) => {
      Object.keys(localStorage).filter((k) => k.startsWith(SQL_HISTORY_PREFIX)).forEach((k) => localStorage.removeItem(k));
      localStorage.setItem(sqlHistoryKey(big), JSON.stringify([{ sql: "x".repeat(485000), at: 0, state: "completed" }]));
      localStorage.setItem(sqlHistoryKey(small), JSON.stringify([{ sql: "SELECT 2", at: 0.5, state: "completed" }]));
      sqlHistoryAdd(w, { sql: "y".repeat(20000), at: 9, state: "completed" });
      return [localStorage.getItem(sqlHistoryKey(big)) !== null, sqlHistory(small).map((e) => e.sql)];
    }, [WH, wh(big), wh(small)]);
    assert.deepStrictEqual(kept, [false, ["SELECT 2"]], `${big} holds the run with time 0`);
  }
});

// Makes the storage say it is full for the first `fails` writes of history, counting every write.
const fullFor = (fails, others) => page().evaluate(([w, other, fails, others]) => {
  if (others) localStorage.setItem(sqlHistoryKey(other), JSON.stringify(Array.from({ length: others }, (_, k) => ({ sql: "S", at: others - k, state: "completed" }))));
  const set = Storage.prototype.setItem;
  let writes = 0;
  Storage.prototype.setItem = function (k, v) {
    if (k.startsWith(SQL_HISTORY_PREFIX) && writes++ < fails) { const e = new Error("full"); e.name = "QuotaExceededError"; throw e; }
    return set.call(this, k, v);
  };
  try { sqlHistoryAdd(w, { sql: "SELECT new", at: 1000, state: "completed" }); } finally { Storage.prototype.setItem = set; }
  return { writes, here: sqlHistory(w).map((e) => e.sql) };
}, [WH, wh("oo"), fails, others]);

test("a full storage with no older run to drop is given up on at once", { skip }, async () => {
  assert.deepStrictEqual(await fullFor(1000, 0), { writes: 1, here: [] });
});

test("a full storage is tried 500 times, dropping a run each time", { skip }, async () => {
  assert.deepStrictEqual((await fullFor(499, 600)).here, ["SELECT new"]);
  await page().evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith(SQL_HISTORY_PREFIX)).forEach((k) => localStorage.removeItem(k)));
  assert.deepStrictEqual(await fullFor(500, 600), { writes: 500, here: [] });
});

const showHistory = (entries, filter = "") => page().evaluate(([w, entries, filter]) => {
  localStorage.setItem(sqlHistoryKey(w), JSON.stringify(entries));
  sqlPage.whHistoryFilter = filter;
  const view = whHistory(w, { open: () => {}, insight: () => {} });
  const host = document.createElement("div");
  host.id = "hist-host";
  host.append(view.el);
  document.body.append(host);
}, [WH, entries, filter]);

test("the History list keeps its filter, and shows a run's time and a change's affected rows", { skip }, async () => {
  const now = Date.now();
  await showHistory([
    { sql: "UPDATE t SET a = 1", at: now, state: "completed", change: true, affected: 5, seconds: 2, rows: 0 },
    { sql: "SELECT 1", at: now, state: "completed", rows: 1 },
  ], "update");
  assert.strictEqual(await page().locator("#hist-host .wh-filter").inputValue(), "update");
  const rows = page().locator("#hist-host .wh-h-row");
  assert.strictEqual(await rows.count(), 1);
  const took2 = await page().evaluate(() => took(2));
  const meta = await rows.first().locator(".wh-h-meta").innerText();
  assert.ok(meta.includes(` · ${took2} · `), meta);
  assert.ok(meta.endsWith(" · Change, 5 affected"), meta);
  await page().locator("#hist-host .wh-filter").fill("");
  await rows.nth(1).waitFor();
  assert.ok(!(await rows.nth(1).locator(".wh-h-meta").innerText()).includes(took2));
});

test("Clear history asks in red, naming one run; the insights carry 14 pixel icons", { skip }, async () => {
  await showHistory([{ sql: "SELECT 1", at: Date.now(), state: "completed", rows: 1 }]);
  const bb = await page().locator("#hist-host").getByRole("button", { name: "Long running" }).locator("svg").boundingBox();
  assert.strictEqual(bb.width, 14);
  await page().locator("#hist-host").getByRole("button", { name: "Clear history" }).click();
  const d = page().getByRole("dialog", { name: "Clear history" });
  await d.waitFor();
  assert.match(await d.innerText(), /Remove the 1 run kept for WH_zz on this PC\?/);
  assert.match(await d.getByRole("button", { name: "Clear" }).getAttribute("class"), /danger-solid/);
  await d.getByRole("button", { name: "Cancel" }).click();
});
