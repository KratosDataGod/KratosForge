// What the phone's screens say about runs and allowed items (src/view.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import * as v from "../out/view.js";

const run = (o) => ({ id: "sql:1", kind: "sql", name: "q", state: "running", started: null, ended: null, seconds: null,
  progress: null, engine: "this_pc", can_cancel: false, message: "", ...o });

test("states, with an unknown one shown as Unknown", () => {
  assert.deepEqual(v.stateOf(run({})), { label: "Running", tone: "run" });
  assert.deepEqual(v.stateOf(run({ state: "failed" })), { label: "Failed", tone: "fail" });
  assert.deepEqual(v.stateOf(run({ state: "weird" })), { label: "Unknown", tone: "warn" });
});

test("progress: a bar only with a total", () => {
  assert.equal(v.fraction(run({})), null);
  assert.equal(v.fraction(run({ progress: { done: 3, total: null, unit: "cells" } })), null);
  assert.equal(v.fraction(run({ progress: { done: 3, total: 7, unit: "activities" } })), 3 / 7);
  assert.equal(v.fraction(run({ progress: { done: 9, total: 7, unit: "activities" } })), 1);
  assert.equal(v.progressText(run({ progress: { done: 2, total: 7, unit: "activities" } })), "Activity 3 of 7");
  assert.equal(v.progressText(run({ progress: { done: 7, total: 7, unit: "cells" } })), "Cell 7 of 7");
  assert.equal(v.progressText(run({ progress: { done: 4, total: null, unit: "statements" } })), "4 statements done");
  assert.equal(v.progressText(run({})), "");
});

test("durations and ages", () => {
  assert.equal(v.duration(null), "");
  assert.equal(v.duration(-1), "");
  assert.equal(v.duration(44.6), "45 s");
  assert.equal(v.duration(252), "4 min");
  assert.equal(v.duration(252, true), "4 min 12 s");
  assert.equal(v.duration(7500), "2 h 5 min");
  assert.equal(v.duration(7200), "2 h");
  assert.equal(v.ago(null, 1000), "never");
  assert.equal(v.ago(990, 1000), "just now");
  assert.equal(v.ago(1000 - 130, 1000), "2 min ago");
  assert.equal(v.ago(10000 - 3 * 3600, 10000), "3 h ago");
});

test("the Jobs list's second line", () => {
  const now = 1_800_000_000;
  assert.match(v.subline(run({ started: now - 60 }), now), /^Started /);
  assert.equal(v.subline(run({ state: "queued" }), now), "Waiting to start");
  assert.match(v.subline(run({ state: "succeeded", started: now - 900, ended: now - 180, seconds: 720 }), now), /^Finished .+ · 12 min$/);
  assert.match(v.subline(run({ state: "failed", ended: now - 200 }), now), /^Failed /);
  assert.equal(v.subline(run({ state: "cancelled" }), now), "Cancelled");
});

test("allowed items say why they can't start", () => {
  assert.equal(v.allowedProblem({ id: "a", name: "A", state: "ready" }), "");
  assert.equal(v.allowedProblem({ id: "a", name: "A", state: "changed" }), "Changed since you allowed it. Allow it again on the PC.");
  assert.equal(v.allowedProblem({ id: "a", name: "A", state: "missing" }), "It isn't on the PC any more.");
  assert.equal(v.errorText({ code: "conflict", message: "Changed since you allowed it." }), "Changed since you allowed it.");
  assert.equal(v.errorText({ code: "denied" }), "Your PC refused (denied).");
  assert.equal(v.engineLabel("fabric"), "Fabric");
  assert.equal(v.engineLabel("this_pc"), "This PC");
});
