// The phone's client (src/client.ts) against the PC's real companion service over real WebSockets
// (Node's own WebSocket, as React Native's is used in the app): pair from the QR code, reconnect with
// KK directly and through the relay, read the runs, cancel one with a signed command, and get refused
// once the PC removes the phone. Skipped when the sidecar's Python can't be found.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import * as c from "../out/client.js";

const sidecar = fileURLToPath(new URL("../../sidecar", import.meta.url));
const python = process.env.KF_PYTHON || "python3";
const usable = typeof WebSocket === "function"
  && spawnSync(python, ["-c", "import fabric_desktop.companion.service"], { cwd: sidecar }).status === 0;
const skip = !usable && "the sidecar's Python or Node's WebSocket isn't here";

test("routes: the PC's own addresses and a relay, nothing else", () => {
  assert.deepEqual(c.route("192.168.1.20:50123"), { kind: "lan", url: "ws://192.168.1.20:50123/v1/companion", routingId: "" });
  assert.deepEqual(c.route("[fd00::5]:7"), { kind: "lan", url: "ws://[fd00::5]:7/v1/companion", routingId: "" });
  const rid = "a".repeat(64);
  assert.deepEqual(c.route(`relay://relay.lan:51516/${rid}`), { kind: "relay", url: "ws://relay.lan:51516/v1/relay", routingId: rid });
  for (const bad of ["example.com:80", "1.2.3.4", "1.2.3.4:0", "1.2.3.4:70000", "relay://x:1/abc", "wss://1.2.3.4:1", "1.2.3.4:1/../x"]) {
    assert.equal(c.route(bad), null, bad);
  }
});

test("pair, reconnect directly and through the relay, cancel, then refused once removed", { skip }, async () => {
  const pc = spawn(python, [fileURLToPath(new URL("./pc_live.py", import.meta.url))], { cwd: sidecar, env: { ...process.env, PYTHONPATH: sidecar } });
  const lines = createInterface({ input: pc.stdout })[Symbol.asyncIterator]();
  const next = async () => JSON.parse((await lines.next()).value);
  const dial = c.wsDialer(WebSocket);
  try {
    const { qr, relay, lan } = await next();
    let shown = "";
    const paired = await c.pair(dial, qr, "Test phone", "android", (code) => { shown = code; });
    assert.match(shown, /^\d{6}$/);
    assert.equal(paired.grant, "monitor_and_run");
    assert.deepEqual(paired.addresses, [lan, relay]);
    assert.ok(paired.expiresAt > Date.now() / 1000 + 89 * 86400);

    // Saved and loaded, as the app does across launches.
    const again = c.loadPaired(c.savePaired(paired));
    const direct = await c.connect(dial, again);
    assert.equal(direct.via, "lan");
    const status = await direct.call("companion_get_pc_status");
    assert.equal(status.ok, true);
    assert.equal(status.result.active_runs, 1);
    const runs = await direct.call("companion_list_runs");
    assert.deepEqual(runs.result.runs.map((r) => [r.id, r.state, r.can_cancel]), [["sql:ex_1", "running", true]]);
    const unsigned = await direct.call("companion_cancel_run", { id: "sql:ex_1" });
    assert.equal(unsigned.ok, false); // a command needs the signature
    const cancel = await direct.command("companion_cancel_run", { id: "sql:ex_1" });
    assert.equal(cancel.ok, true, JSON.stringify(cancel));
    direct.close();

    // Through the relay only. The PC tells the relay about a new phone within its recheck (5 s).
    let viaRelay = null;
    for (let i = 0; i < 12 && !viaRelay; i++) {
      viaRelay = await c.connect(dial, { ...again, addresses: [relay] }).catch((err) => {
        assert.equal(err.code, "relay", err.message);
        return new Promise((ok) => setTimeout(() => ok(null), 1000));
      });
    }
    assert.equal(viaRelay.via, "relay");
    assert.equal((await viaRelay.call("companion_list_runs")).result.runs[0].state, "cancelled");
    viaRelay.close();

    // Removed on the PC: refused.
    pc.stdin.write("remove\n");
    assert.deepEqual(await next(), { removed: true });
    await assert.rejects(c.connect(dial, { ...again, addresses: [lan] }), (err) => err.code === "refused");
  } finally {
    pc.stdin.end();
    pc.kill();
  }
});

test("an expired code isn't tried", async () => {
  const qr = "kfpair:1?id=pr_1&pc=" + "A".repeat(43) + "&k=" + "B".repeat(43) + "&x=100&a=127.0.0.1%3A1";
  await assert.rejects(c.pair(() => { throw new Error("dialled"); }, qr, "x", "ios", () => {}), (err) => err.code === "expired");
});
