// A real pairing and one signed command between this code and the PC's own Python
// (test/pc_side.py). Skipped when the sidecar's Python can't be found.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { Handshake, keyPair, XX_PSK3 } from "../out/noise.js";
import * as p from "../out/protocol.js";

const sidecar = fileURLToPath(new URL("../../sidecar", import.meta.url));
const python = process.env.KF_PYTHON || "python3";
const usable = spawnSync(python, ["-c", "import fabric_desktop.companion.pairing"], { cwd: sidecar }).status === 0;

test("pairs with the PC and the PC verifies a signed command", { skip: !usable && "the sidecar's Python isn't here" }, async () => {
  const pc = spawn(python, [fileURLToPath(new URL("./pc_side.py", import.meta.url))], { cwd: sidecar, env: { ...process.env, PYTHONPATH: sidecar } });
  const lines = createInterface({ input: pc.stdout })[Symbol.asyncIterator]();
  const next = async () => (await lines.next()).value;
  const send = (b) => pc.stdin.write(Buffer.from(b).toString("hex") + "\n");
  try {
    const qr = p.parseQr(await next());
    const noise = keyPair(), monitor = p.deviceKey(), operational = p.deviceKey();
    const hs = new Handshake(XX_PSK3, true, { static: noise, psk: qr.k, prologue: p.prologue(qr.id, qr.pc) });
    send(hs.write());
    hs.read(Uint8Array.from(Buffer.from(await next(), "hex")));
    send(hs.write(p.hello("Test phone", "android", monitor, operational, noise.publicKey, qr.id)));
    assert.equal(await next(), p.pairingCode(hs.session.handshakeHash)); // both screens show the same code
    assert.deepEqual(hs.session.remoteStatic, qr.pc); // and it is the PC from the QR
    const cmd = p.command(7, "companion_cancel_run", { id: "sql:ex_1" }, hs.session.handshakeHash, operational, p.newRequestId());
    send(hs.session.encrypt(new TextEncoder().encode(JSON.stringify(cmd))));
    const answer = JSON.parse(new TextDecoder().decode(hs.session.decrypt(Uint8Array.from(Buffer.from(await next(), "hex")))));
    assert.deepEqual([answer.n, answer.verified, answer.name], [7, true, "Test phone"]);
  } finally {
    pc.kill();
  }
});
