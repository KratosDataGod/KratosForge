// WR-791: when neither of Microsoft's sign-in apps (Fabric CLI, then Azure CLI) is allowed a warehouse's SQL or Kusto token, the message names
// the feature and the fix. It needs no browser; it sits here because CI runs every file in this folder.
const { test } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "ui", "activity.js"), "utf8");
const ctx = {};
vm.runInNewContext(`${src.match(/function friendlyError\([\s\S]*?\n}\n/)[0]}; this.friendlyError = friendlyError;`, ctx);
const say = (raw) => ctx.friendlyError(raw).text;
const engine = (feature, api) => `SignInError: AADSTS65002: Your organization's own sign-in app is needed for ${feature}. ` +
  `Microsoft's sign-in apps, which KratosForge uses by default, weren't allowed a token for ${api}.`;

test("a refused warehouse query token names warehouse queries and Azure SQL's permission", () => {
  const text = say(engine("warehouse queries", "Azure SQL Database"));
  assert.match(text, /^Warehouse queries need your organization's own sign-in app\./);
  assert.match(text, /Azure SQL Database user_impersonation/);
  assert.match(text, /Everything else keeps working/);
});

test("a refused Monitoring token names warehouse Monitoring and Azure Data Explorer's permission", () => {
  const text = say(engine("warehouse Monitoring", "Azure Data Explorer"));
  assert.match(text, /^Warehouse Monitoring needs your organization's own sign-in app\./);
  assert.match(text, /Azure Data Explorer user_impersonation/);
});

test("the broker's words alone still get the general message", () => {
  assert.match(say("SignInError: broker_error: Status_IncorrectConfiguration, error code 3399614466"), /for this service/);
});
