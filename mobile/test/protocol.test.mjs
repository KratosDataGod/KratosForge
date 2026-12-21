// The phone's pairing and command bytes against the golden values the PC's tests also check
// (sidecar/tests/fixtures/companion_golden.json, sidecar/tests/test_companion_golden.py).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as p from "../out/protocol.js";
import { keyPair } from "../out/noise.js";

const G = JSON.parse(readFileSync(new URL("../../sidecar/tests/fixtures/companion_golden.json", import.meta.url), "utf8"));
const hex = (s) => Uint8Array.from(Buffer.from(s, "hex"));
const toHex = (b) => Buffer.from(b).toString("hex");
const hh = hex(G.handshake_hash);

test("prologue, code, device statement and command statement match the PC", () => {
  assert.equal(toHex(p.prologue(G.request_id, hex(G.pc_public))), G.prologue);
  assert.equal(p.pairingCode(hh), G.code);
  assert.equal(toHex(p.deviceStatement(hex(G.pc_public), G.request_id)), G.device_statement);
  const c = G.command;
  assert.equal(toHex(p.statement(hh, c.request_id, c.call, c.target, c.preset)), c.statement);
});

test("the signatures the PC verifies are still what this code makes", () => {
  const monitor = p.deviceKey(hex(G.phone.monitor_secret));
  const operational = p.deviceKey(hex(G.phone.operational_secret));
  const noise = keyPair(hex(G.phone.noise_secret));
  assert.equal(new TextDecoder().decode(p.hello("Golden phone", "ios", monitor, operational, noise.publicKey, G.request_id)),
               G.phone.hello);
  assert.equal(p.command(1, G.command.call, { id: G.command.target }, hh, operational, G.command.request_id).sig,
               G.phone.command_sig);
});

test("reconnect prologue and first message match the PC", () => {
  assert.equal(toHex(p.reconnectPrologue("cp_0123456789")), G.reconnect_prologue);
  assert.equal(toHex(p.firstMessage("K", "cp_0123456789", Uint8Array.of(0, 1, 2))), G.first_message);
  assert.throws(() => p.firstMessage("P", "x".repeat(256), new Uint8Array(0)));
});

test("the QR the PC makes reads back", () => {
  const q = p.parseQr(G.qr);
  assert.equal(q.id, G.request_id);
  assert.equal(toHex(q.pc), G.pc_public);
  assert.deepEqual(q.a, ["192.168.1.20:51515", "[fd12::20]:51515"]);
  assert.equal(q.x, 1800000000);
});

test("codes that aren't KratosForge pairing codes are refused", () => {
  for (const bad of ["", "https://evil.example", "kfpair:2?id=x", G.qr.replace("&x=1800000000", ""),
                     G.qr + "&extra=1", G.qr.replace(/pc=[^&]+/, "pc=AAAA"), G.qr.replace(/x=\d+/, "x=soon"),
                     "kfpair:1?" + "a".repeat(3000)]) {
    assert.throws(() => p.parseQr(bad), undefined, bad);
  }
});

test("base64url round trip and refusals", () => {
  const data = Uint8Array.from({ length: 40 }, (_, i) => i * 7);
  assert.deepEqual(p.unb64(p.b64(data)), data);
  assert.throws(() => p.unb64("a+b/"));
  assert.throws(() => p.unb64(p.b64(data), 32));
});

test("request ids are fresh and fit the PC's pattern", () => {
  const ids = new Set(Array.from({ length: 100 }, () => p.newRequestId()));
  assert.equal(ids.size, 100);
  for (const id of ids) assert.match(id, /^[A-Za-z0-9_-]{8,64}$/);
});
