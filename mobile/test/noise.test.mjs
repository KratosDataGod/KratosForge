// The phone's Noise against the cacophony vectors the PC uses (sidecar/tests/fixtures/noise_vectors.json).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Handshake, keyPair, NoiseError, XX_PSK3, KK } from "../out/noise.js";

const vectors = JSON.parse(readFileSync(new URL("../../sidecar/tests/fixtures/noise_vectors.json", import.meta.url), "utf8")).vectors;
const hex = (s) => Uint8Array.from(Buffer.from(s, "hex"));
const toHex = (b) => Buffer.from(b).toString("hex");

function sides(v) {
  const opt = (who) => ({
    static: keyPair(hex(v[`${who}_static`])), ephemeral: keyPair(hex(v[`${who}_ephemeral`])),
    remoteStatic: v[`${who}_remote_static`] ? hex(v[`${who}_remote_static`]) : undefined,
    psk: v[`${who}_psks`] ? hex(v[`${who}_psks`][0]) : undefined, prologue: hex(v[`${who}_prologue`]),
  });
  return [new Handshake(v.protocol_name, true, opt("init")), new Handshake(v.protocol_name, false, opt("resp"))];
}

for (const v of vectors) {
  test(`${v.protocol_name} matches the reference byte for byte`, () => {
    const [i, r] = sides(v);
    const n = { [XX_PSK3]: 3, [KK]: 2 }[v.protocol_name];
    v.messages.forEach((m, at) => {
      const handshaking = at < n;
      const [from, to] = at % 2 === 0 ? [i, r] : [r, i];
      let ct;
      if (handshaking) ct = from.write(hex(m.payload));
      else ct = from.session.encrypt(hex(m.payload));
      assert.equal(toHex(ct), m.ciphertext, `message ${at}`);
      const back = handshaking ? to.read(ct) : to.session.decrypt(ct);
      assert.equal(toHex(back), m.payload);
    });
    assert.equal(toHex(i.session.handshakeHash), v.handshake_hash);
    assert.equal(toHex(r.session.handshakeHash), v.handshake_hash);
  });
}

test("a wrong pairing secret fails the handshake", () => {
  const pc = keyPair(), phone = keyPair();
  const i = new Handshake(XX_PSK3, true, { static: phone, psk: new Uint8Array(32).fill(1) });
  const r = new Handshake(XX_PSK3, false, { static: pc, psk: new Uint8Array(32).fill(2) });
  r.read(i.write());
  i.read(r.write());
  assert.throws(() => r.read(i.write()), NoiseError);
});

test("a repeated or changed message fails", () => {
  const a = keyPair(), b = keyPair();
  const i = new Handshake(KK, true, { static: a, remoteStatic: b.publicKey });
  const r = new Handshake(KK, false, { static: b, remoteStatic: a.publicKey });
  r.read(i.write());
  i.read(r.write());
  const m = i.session.encrypt(new TextEncoder().encode("hi"));
  assert.equal(new TextDecoder().decode(r.session.decrypt(m)), "hi");
  assert.throws(() => r.session.decrypt(m), NoiseError);
  const m2 = i.session.encrypt(new Uint8Array([1, 2, 3]));
  m2[0] ^= 1;
  assert.throws(() => r.session.decrypt(m2), NoiseError);
});

test("turns and lengths are enforced", () => {
  const i = new Handshake(XX_PSK3, true, { static: keyPair(), psk: new Uint8Array(32) });
  assert.throws(() => i.read(new Uint8Array(32)), NoiseError);
  const r = new Handshake(XX_PSK3, false, { static: keyPair(), psk: new Uint8Array(32) });
  assert.throws(() => r.read(new Uint8Array(5)), NoiseError);
  assert.throws(() => new Handshake(XX_PSK3, true, { static: keyPair(), psk: new Uint8Array(5) }));
  assert.throws(() => new Handshake(KK, true, { static: keyPair() }));
});
