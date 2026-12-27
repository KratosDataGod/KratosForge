// What the phone says to the PC besides Noise itself (MC-007): reading the pairing QR, the
// pairing prologue and code, the hello the phone sends at pairing, and the signed command
// statement. Each matches sidecar/fabric_desktop/companion/{pairing,channel}.py, and the
// shared golden values in sidecar/tests/fixtures/companion_golden.json pin both sides.

import { p256 } from "@noble/curves/nist.js";
import { sha256 } from "@noble/hashes/sha2.js";
import { concat } from "./noise.js";

const enc = new TextEncoder();
export const MAX_ADDRESSES = 8;

export function b64(data: Uint8Array): string {
  let s = "";
  for (const b of data) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function unb64(text: string, size?: number): Uint8Array {
  if (typeof text !== "string" || text.length > 200 || !/^[A-Za-z0-9_-]*$/.test(text)) {
    throw new Error("A key or secret isn't base64url");
  }
  const bin = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4));
  const out = Uint8Array.from(bin, (c) => c.charCodeAt(0));
  if (size !== undefined && out.length !== size) throw new Error("A key or secret has the wrong length");
  return out;
}

export interface PairingCode {
  id: string;
  pc: Uint8Array;
  k: Uint8Array;
  x: number;
  a: string[];
}

export function parseQr(text: string): PairingCode {
  if (typeof text !== "string" || text.length > 2048 || !text.startsWith("kfpair:1?")) {
    throw new Error("That isn't a KratosForge pairing code");
  }
  const q = new URLSearchParams(text.slice("kfpair:1?".length));
  const keys = [...q.keys()].sort();
  if (keys.join(",") !== "a,id,k,pc,x") throw new Error("The pairing code is missing a part, or has an extra one");
  const x = Number(q.get("x"));
  if (!Number.isInteger(x)) throw new Error("The pairing code's expiry isn't a number");
  return { id: q.get("id")!, pc: unb64(q.get("pc")!, 32), k: unb64(q.get("k")!, 32), x,
           a: q.get("a")!.split(",").filter(Boolean).slice(0, MAX_ADDRESSES) };
}

export function prologue(requestId: string, pcPublic: Uint8Array): Uint8Array {
  return concat(enc.encode("kfpair:1|" + requestId + "|"), pcPublic);
}

export function pairingCode(handshakeHash: Uint8Array): string {
  const d = sha256(concat(enc.encode("kf-pairing-code|"), handshakeHash));
  const n = new DataView(d.buffer, d.byteOffset, 8).getBigUint64(0, false) % 1_000_000n;
  return n.toString().padStart(6, "0");
}

export function deviceStatement(noisePublic: Uint8Array, requestId: string): Uint8Array {
  return concat(enc.encode("kf-device|1|" + requestId + "|"), noisePublic);
}

/** What the operational key signs for a command: each part length-prefixed (channel.statement). */
export function statement(handshakeHash: Uint8Array, requestId: string, call: string, target: string,
                          preset = ""): Uint8Array {
  const parts = [handshakeHash, enc.encode(requestId), enc.encode(call), enc.encode(target), enc.encode(preset)];
  const out: Uint8Array[] = [enc.encode("kfop:1")];
  for (const p of parts) {
    if (p.length > 0xffff) throw new Error("A command part is too long");
    out.push(Uint8Array.of(p.length >> 8, p.length & 0xff), p);
  }
  return concat(...out);
}

/** A P-256 key pair. In the PoC the keys are software keys (ADR MC-ADR-003's PoC exception). */
export interface DeviceKey {
  secretKey: Uint8Array;
  publicKey: Uint8Array; // uncompressed, 65 bytes, as the PC reads it
}

export function deviceKey(secretKey?: Uint8Array): DeviceKey {
  const sk = secretKey ?? p256.utils.randomSecretKey();
  return { secretKey: sk, publicKey: p256.getPublicKey(sk, false) };
}

/** ECDSA P-256 over SHA-256, DER encoded, as the PC's cryptography verifies it. */
export function sign(key: DeviceKey, message: Uint8Array): Uint8Array {
  return p256.sign(message, key.secretKey, { format: "der", prehash: true });
}

export function hello(name: string, platform: "ios" | "android", monitor: DeviceKey, operational: DeviceKey,
                      noisePublic: Uint8Array, requestId: string): Uint8Array {
  const body = { name, platform, monitor_key: b64(monitor.publicKey), operational_key: b64(operational.publicKey),
                 signature: b64(sign(monitor, deviceStatement(noisePublic, requestId))) };
  return enc.encode(JSON.stringify(body));
}

let counter = 0;
/** A request id for a command: random, so a retry of the same tap reuses it and a new tap doesn't. */
export function newRequestId(): string {
  counter += 1;
  return "r" + b64(crypto.getRandomValues(new Uint8Array(12))) + counter.toString(36);
}

export interface Command {
  n: number;
  call: string;
  args: Record<string, unknown>;
  request_id?: string;
  sig?: string;
  preset?: string;
}

export function command(n: number, call: string, args: Record<string, unknown>, handshakeHash: Uint8Array,
                        operational: DeviceKey, requestId: string): Command {
  const target = typeof args.id === "string" ? args.id : typeof args.item_id === "string" ? args.item_id : "";
  const sig = b64(sign(operational, statement(handshakeHash, requestId, call, target)));
  return { n, call, args, request_id: requestId, sig };
}

/** The prologue of the KK handshake a paired phone reconnects with (service.py). */
export function reconnectPrologue(deviceId: string): Uint8Array {
  return enc.encode("kfcompanion:1|" + deviceId);
}

/** A connection's first message: "P" to pair (with the request id) or "K" to reconnect (with the
 * device id), then the first Noise handshake message (service.py _framed). */
export function firstMessage(kind: "P" | "K", id: string, noiseMessage: Uint8Array): Uint8Array {
  const name = enc.encode(id);
  if (name.length > 255 || !/^[\x20-\x7e]*$/.test(id)) throw new Error("An id is at most 255 ASCII characters");
  return concat(enc.encode(kind), Uint8Array.of(name.length), name, noiseMessage);
}
