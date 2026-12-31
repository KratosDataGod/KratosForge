// Coverage lane repro: New lakehouse's workspace picker marks a workspace with no
// Fabric capacity, where Fabric can't create a lakehouse, before the person names one. Fabric's GET /workspaces
// gives capacityId only for a workspace on a capacity, and the engine passes it through.
const { test, before, after } = require("node:test");
const assert = require("node:assert");
const { playwright, openApp } = require("./harness.cjs");

const skip = !playwright && "Playwright is not installed";
const ON = { id: "ws-cap", displayName: "Sales Dev", type: "Workspace", capacityId: "cap-1" };
const OFF = { id: "ws-none", displayName: "Team Sandbox", type: "Workspace" };
let workspaces = [OFF, ON];
let app;
const page = () => app.page;
const dialog = () => page().getByRole("dialog");
// the note the select is described by (aria-describedby), as a screen reader reads it with the select
const described = () => dialog().locator("select").evaluate((s) => {
  const id = s.getAttribute("aria-describedby");
  return id ? document.getElementById(id)?.textContent ?? `missing #${id}` : null;
});
const option = (id) => dialog().locator(`option[value=${id}]`).evaluate((o) => ({ text: o.textContent, disabled: o.disabled }));

before(async () => {
  if (skip) return;
  app = await openApp({ mocks: {
    list_workspaces: () => workspaces,
    create_lakehouse: () => { throw new Error("not created in this test"); },
  } });
  await page().waitForFunction(() => typeof newLakehouse === "function");
});
after(async () => { if (app) await app.close(); });

async function openPicker() {
  await page().evaluate(() => { state.user = "ana@contoso.example"; state.workspaces = null; window.__picked = newLakehouse(); });
  await dialog().locator("select").waitFor();
}

test("a workspace without a capacity is listed, marked and can't be chosen", { skip }, async () => {
  await openPicker();
  assert.deepStrictEqual(await option("ws-none"), { text: "Team Sandbox (no capacity)", disabled: true });
  assert.deepStrictEqual(await option("ws-cap"), { text: "Sales Dev", disabled: false }, "a workspace on a capacity is listed as before");
  assert.strictEqual(await dialog().locator("select").inputValue(), "ws-cap", "the first workspace that can hold one is chosen");
  await dialog().getByText("Workspaces marked (no capacity) can't hold a lakehouse yet. Pick another, or assign a capacity to that workspace in Fabric.").waitFor();
  assert.strictEqual(await described(), "Workspaces marked (no capacity) can't hold a lakehouse yet. Pick another, or assign a capacity to that workspace in Fabric.");
  await dialog().getByRole("button", { name: "Next" }).click();
  await dialog().getByText("Name (created in Sales Dev with schemas enabled)").waitFor();  // the name comes next, for Sales Dev
  await dialog().getByRole("button", { name: "Cancel" }).click();
  assert.strictEqual(await page().evaluate(() => window.__picked), undefined);
});

test("with no workspace on a capacity, the picker says so and Next is off", { skip }, async () => {
  workspaces = [OFF];
  await openPicker();
  assert.deepStrictEqual(await option("ws-none"), { text: "Team Sandbox (no capacity)", disabled: true });
  await dialog().getByText("None of your workspaces is on a Fabric capacity, so a lakehouse can't be created yet.", { exact: false }).waitFor();
  assert.strictEqual(await dialog().getByRole("button", { name: "Next" }).isDisabled(), true);
  assert.match(await described(), /^None of your workspaces is on a Fabric capacity/, "the select is described by the note, so Next being off has a reason");
  await dialog().getByRole("button", { name: "Cancel" }).click();
  assert.strictEqual(await page().evaluate(() => window.__picked), undefined);
});

test("every workspace on a capacity: no mark and no note", { skip }, async () => {
  workspaces = [ON, { ...ON, id: "ws-2", displayName: "Finance", capacityId: "cap-2" }];
  await openPicker();
  assert.deepStrictEqual(await dialog().locator("option").allTextContents(), ["Sales Dev", "Finance"]);
  assert.strictEqual(await dialog().locator("p.text").count(), 0);
  assert.strictEqual(await described(), null);
  await dialog().getByRole("button", { name: "Cancel" }).click();
});

test("no page errors", { skip }, async () => {
  assert.deepStrictEqual(app.errors, []);
});
