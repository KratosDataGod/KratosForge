// The phone's side of a connection to the PC (MC-007): pairing from the QR code, reconnecting a
// paired phone with Noise KK (directly, or through a relay the person runs), and calls and signed
// commands over the session. No React Native here: the app hands in a WebSocket class, and the
// tests run the same code in Node against the PC's own Python (test/client.test.mjs).

import { concat, Handshake, KK, keyPair, NoiseError, XX_PSK3, type KeyPair, type Session } from "./noise.js";
import * as p from "./protocol.js";

const enc = new TextEncoder();
const dec = new TextDecoder();

export const LAN_PATH = "/v1/companion";
export const RELAY_PATH = "/v1/relay";
export const CONNECT_MS = 4000;
export const ANSWER_MS = 15000;
export const DECISION_MS = 150000; // the PC's pairing request lasts 120 s; a little longer than that

export class CompanionError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

/** One WebSocket, as the client uses it: binary messages in order. */
export interface Pipe {
  send(data: Uint8Array): void;
  recv(timeoutMs: number): Promise<Uint8Array>;
  close(): void;
}

export type Dialer = (url: string) => Promise<Pipe>;

interface WebSocketLike {
  binaryType: string;
  onopen: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: unknown }) => void) | null;
  onclose: ((ev: unknown) => void) | null;
  onerror: ((ev: unknown) => void) | null;
  send(data: ArrayBufferLike | Uint8Array): void;
  close(): void;
}

/** A Dialer over a WebSocket class: Node 22's global WebSocket, or React Native's. */
export function wsDialer(WS: new (url: string) => WebSocketLike, connectMs = CONNECT_MS): Dialer {
  return (url) => new Promise((resolve, reject) => {
    const ws = new WS(url);
    ws.binaryType = "arraybuffer";
    const inbox: Uint8Array[] = [];
    let waiting: { resolve: (b: Uint8Array) => void; reject: (e: Error) => void } | null = null;
    let closed = false;
    const timer = setTimeout(() => { ws.close(); reject(new CompanionError("unreachable", "Couldn't reach the PC.")); }, connectMs);
    const end = () => {
      closed = true;
      waiting?.reject(new CompanionError("closed", "The PC ended the connection."));
      waiting = null;
    };
    ws.onmessage = (ev) => {
      if (!(ev.data instanceof ArrayBuffer)) return; // the PC sends binary only
      const data = new Uint8Array(ev.data);
      if (waiting) {
        const w = waiting;
        waiting = null;
        w.resolve(data);
      } else inbox.push(data);
    };
    ws.onclose = () => { clearTimeout(timer); end(); reject(new CompanionError("unreachable", "Couldn't reach the PC.")); };
    ws.onerror = () => undefined; // onclose follows
    ws.onopen = () => {
      clearTimeout(timer);
      resolve({
        send: (data) => { if (!closed) ws.send(data); },
        recv: (ms) => new Promise((ok, fail) => {
          const next = inbox.shift();
          if (next) return ok(next);
          if (closed) return fail(new CompanionError("closed", "The PC ended the connection."));
          const t = setTimeout(() => { waiting = null; fail(new CompanionError("timeout", "The PC didn't answer in time.")); }, ms);
          waiting = { resolve: (b) => { clearTimeout(t); ok(b); }, reject: (e) => { clearTimeout(t); fail(e); } };
        }),
        close: () => { closed = true; ws.close(); },
      });
    };
  });
}

/** Where a QR address points: the PC itself ("192.168.1.20:50123", "[fd00::5]:50123") or a relay
 * the person runs ("relay://192.168.1.5:51516/<routing id>"). */
export interface Route {
  kind: "lan" | "relay";
  url: string;
  routingId: string;
}

export function route(address: string): Route | null {
  const relay = /^relay:\/\/(\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+):(\d{1,5})\/([0-9a-f]{64})$/.exec(address);
  if (relay) return { kind: "relay", url: `ws://${relay[1]}:${relay[2]}${RELAY_PATH}`, routingId: relay[3] };
  const lan = /^(\[[0-9a-fA-F:]+\]|\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})$/.exec(address);
  if (lan && Number(lan[2]) > 0 && Number(lan[2]) < 65536) return { kind: "lan", url: `ws://${lan[1]}:${lan[2]}${LAN_PATH}`, routingId: "" };
  return null;
}

/** What the phone keeps after pairing (the app stores it in the device's secure storage). */
export interface Paired {
  deviceId: string;
  grant: "monitor" | "monitor_and_run";
  expiresAt: number;
  pairedAt: number;
  name: string;
  pc: Uint8Array;
  addresses: string[];
  noise: KeyPair;
  monitor: p.DeviceKey;
  operational: p.DeviceKey;
}

export function savePaired(x: Paired): string {
  return JSON.stringify({ v: 1, deviceId: x.deviceId, grant: x.grant, expiresAt: x.expiresAt, pairedAt: x.pairedAt, name: x.name,
    pc: p.b64(x.pc), addresses: x.addresses, noise: p.b64(x.noise.privateKey), monitor: p.b64(x.monitor.secretKey),
    operational: p.b64(x.operational.secretKey) });
}

export function loadPaired(text: string): Paired {
  const o = JSON.parse(text);
  if (o?.v !== 1) throw new Error("This phone's pairing was saved by another version");
  return { deviceId: String(o.deviceId), grant: o.grant === "monitor_and_run" ? "monitor_and_run" : "monitor",
    expiresAt: Number(o.expiresAt), pairedAt: Number(o.pairedAt), name: String(o.name), pc: p.unb64(o.pc, 32),
    addresses: (Array.isArray(o.addresses) ? o.addresses : []).map(String).slice(0, p.MAX_ADDRESSES),
    noise: keyPair(p.unb64(o.noise, 32)), monitor: p.deviceKey(p.unb64(o.monitor, 32)),
    operational: p.deviceKey(p.unb64(o.operational, 32)) };
}

function json(data: Uint8Array): Record<string, unknown> {
  const v = JSON.parse(dec.decode(data));
  if (!v || typeof v !== "object" || Array.isArray(v)) throw new CompanionError("invalid", "The PC sent something unexpected.");
  return v;
}

async function dialAny(dial: Dialer, routes: Route[]): Promise<{ pipe: Pipe; route: Route }> {
  let last: unknown = null;
  for (const r of routes) {
    try {
      return { pipe: await dial(r.url), route: r };
    } catch (err) {
      last = err;
    }
  }
  throw last instanceof CompanionError ? last : new CompanionError("unreachable", "Couldn't reach the PC on this network.");
}

/** Pair from the QR code's text. `onCode` gets the 6 digits to compare with the PC as soon as the
 * handshake is done; this resolves once the person allows the phone on the PC. */
export async function pair(dial: Dialer, qrText: string, name: string, platform: "ios" | "android",
                           onCode: (code: string) => void, now: () => number = () => Date.now() / 1000): Promise<Paired> {
  const qr = p.parseQr(qrText);
  if (qr.x <= now()) throw new CompanionError("expired", "This code expired. Show a new one on your PC.");
  const routes = qr.a.map(route).filter((r): r is Route => r?.kind === "lan"); // pairing is on the same network only
  if (!routes.length) throw new CompanionError("unreachable", "This code has no address on your network.");
  const noise = keyPair();
  const monitor = p.deviceKey();
  const operational = p.deviceKey();
  const { pipe } = await dialAny(dial, routes);
  try {
    const hs = new Handshake(XX_PSK3, true, { static: noise, psk: qr.k, prologue: p.prologue(qr.id, qr.pc) });
    pipe.send(p.firstMessage("P", qr.id, hs.write()));
    hs.read(await pipe.recv(ANSWER_MS));
    pipe.send(hs.write(p.hello(name, platform, monitor, operational, noise.publicKey, qr.id)));
    const session = hs.session!;
    if (!equal(session.remoteStatic, qr.pc)) throw new CompanionError("invalid", "That isn't the PC in the code.");
    onCode(p.pairingCode(session.handshakeHash));
    let told: Record<string, unknown>;
    try {
      told = json(session.decrypt(await pipe.recv(DECISION_MS)));
    } catch (err) {
      if (err instanceof CompanionError && err.code === "closed") throw new CompanionError("denied", "The PC didn't allow this phone.");
      throw err;
    }
    if (told.t !== "paired" || typeof told.device_id !== "string") throw new CompanionError("invalid", "The PC sent something unexpected.");
    return { deviceId: told.device_id, grant: told.grant === "monitor_and_run" ? "monitor_and_run" : "monitor",
      expiresAt: Number(told.expires_at), pairedAt: now(), name, pc: qr.pc, addresses: qr.a, noise, monitor, operational };
  } catch (err) {
    if (err instanceof NoiseError) throw new CompanionError("handshake", "Pairing failed. Show a new code on your PC and try again.");
    throw err;
  } finally {
    pipe.close();
  }
}

function equal(a: Uint8Array, b: Uint8Array): boolean {
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

/** The relay's sign-in for a phone (relay.py): sign the challenge with the monitor key. */
export function relayHello(challenge: Uint8Array, routingId: string, monitor: p.DeviceKey): Uint8Array {
  const sig = p.sign(monitor, concat(enc.encode(`kfrelay:phone|${routingId}|`), challenge));
  return enc.encode(JSON.stringify({ role: "phone", pc: routingId, key: p.b64(monitor.publicKey), sig: p.b64(sig) }));
}

/** Reconnect a paired phone: each address in turn, the PC's own first, then a relay. */
export async function connect(dial: Dialer, paired: Paired): Promise<Connection> {
  const routes = paired.addresses.map(route).filter((r): r is Route => r !== null)
    .sort((a, b) => (a.kind === b.kind ? 0 : a.kind === "lan" ? -1 : 1));
  let last: unknown = new CompanionError("unreachable", "Couldn't reach your PC.");
  for (const r of routes) {
    let pipe: Pipe | null = null;
    try {
      pipe = await dial(r.url);
      if (r.kind === "relay") {
        const challenge = json(await pipe.recv(ANSWER_MS));
        if (challenge.t !== "challenge" || typeof challenge.c !== "string") throw new CompanionError("invalid", "The relay sent something unexpected.");
        pipe.send(relayHello(p.unb64(challenge.c, 32), r.routingId, paired.monitor));
        const ready = json(await pipe.recv(ANSWER_MS));
        if (ready.t !== "ready") throw new CompanionError("relay", `The relay refused: ${String(ready.code || "unknown")}.`);
      }
      const hs = new Handshake(KK, true, { static: paired.noise, remoteStatic: paired.pc, prologue: p.reconnectPrologue(paired.deviceId) });
      pipe.send(p.firstMessage("K", paired.deviceId, hs.write()));
      hs.read(await pipe.recv(ANSWER_MS));
      return new Connection(pipe, hs.session!, paired, r.kind);
    } catch (err) {
      pipe?.close();
      last = err instanceof NoiseError ? new CompanionError("handshake", "The PC didn't accept this phone.") : err;
      if (err instanceof CompanionError && err.code === "closed") {
        last = new CompanionError("refused", "Your PC didn't accept this phone. It may have been removed, or the pairing ended.");
      }
    }
  }
  throw last;
}

export interface Answer {
  ok: boolean;
  result?: Record<string, unknown>;
  error?: { code: string; message: string };
}

export class Connection {
  private n = 0;
  private queue: Promise<unknown> = Promise.resolve();
  closed = false;

  constructor(private pipe: Pipe, private session: Session, private paired: Paired, public via: "lan" | "relay") {}

  /** A read. One request at a time, in order; the PC answers each with the same n. */
  call(name: string, args: Record<string, unknown> = {}): Promise<Answer> {
    return this.send({ call: name, args });
  }

  /** A command (cancel, start): signed with the operational key over this session's handshake
   * hash. Pass the same requestId to retry the same tap; the PC does it at most once. */
  command(name: string, args: Record<string, unknown>, requestId: string = p.newRequestId()): Promise<Answer> {
    const c = p.command(0, name, args, this.session.handshakeHash, this.paired.operational, requestId);
    return this.send({ call: name, args, request_id: c.request_id, sig: c.sig });
  }

  private send(body: Record<string, unknown>): Promise<Answer> {
    const go = async (): Promise<Answer> => {
      if (this.closed) throw new CompanionError("closed", "Not connected to your PC.");
      const n = ++this.n;
      this.pipe.send(this.session.encrypt(enc.encode(JSON.stringify({ n, ...body }))));
      try {
        const answer = json(this.session.decrypt(await this.pipe.recv(ANSWER_MS)));
        if (answer.n !== n) throw new CompanionError("invalid", "The PC's answer was out of order.");
        return answer as unknown as Answer;
      } catch (err) {
        this.close();
        throw err instanceof NoiseError ? new CompanionError("invalid", "The connection was tampered with, so it was closed.") : err;
      }
    };
    const next = this.queue.then(go, go);
    this.queue = next.catch(() => undefined);
    return next;
  }

  close(): void {
    this.closed = true;
    this.pipe.close();
  }
}
