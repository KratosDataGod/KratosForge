// The phone's side of the companion channel's Noise protocol (MC-007), byte for byte the same as
// the PC's (sidecar/fabric_desktop/companion/noise.py) and checked against the same cacophony test
// vectors (sidecar/tests/fixtures/noise_vectors.json):
//
//   Noise_XXpsk3_25519_ChaChaPoly_SHA256  pairing: the PSK is the QR code's one-time secret
//   Noise_KK_25519_ChaChaPoly_SHA256      reconnecting: both sides know each other's key
//
// Built on @noble (audited, no native code), so it runs the same in Expo Go and in Node's tests.

import { chacha20poly1305 } from "@noble/ciphers/chacha.js";
import { x25519 } from "@noble/curves/ed25519.js";
import { hmac } from "@noble/hashes/hmac.js";
import { sha256 } from "@noble/hashes/sha2.js";

export const DHLEN = 32;
export const HASHLEN = 32;
export const TAGLEN = 16;
export const MAX_MESSAGE = 65535;
export const XX_PSK3 = "Noise_XXpsk3_25519_ChaChaPoly_SHA256";
export const KK = "Noise_KK_25519_ChaChaPoly_SHA256";
const MAX_NONCE = (1n << 64n) - 1n;

type Pattern = { messages: string[][]; pre: [string[], string[]] };
const PATTERNS: Record<string, Pattern> = {
  [XX_PSK3]: { messages: [["e"], ["e", "ee", "s", "es"], ["s", "se", "psk"]], pre: [[], []] },
  [KK]: { messages: [["e", "es", "ss"], ["e", "ee", "se"]], pre: [["s"], ["s"]] },
};

export class NoiseError extends Error {}

export interface KeyPair {
  privateKey: Uint8Array;
  publicKey: Uint8Array;
}

export function keyPair(privateKey?: Uint8Array): KeyPair {
  const priv = privateKey ?? x25519.utils.randomSecretKey();
  if (priv.length !== DHLEN) throw new Error("A Curve25519 private key is 32 bytes");
  return { privateKey: priv, publicKey: x25519.getPublicKey(priv) };
}

export function concat(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}

function dh(pair: KeyPair, publicKey: Uint8Array): Uint8Array {
  try {
    const out = x25519.getSharedSecret(pair.privateKey, publicKey);
    if (out.every((b) => b === 0)) throw new Error("zero");
    return out;
  } catch {
    throw new NoiseError("The other side sent an unusable key");
  }
}

export function hkdf(ck: Uint8Array, ikm: Uint8Array, outputs: 2 | 3): Uint8Array[] {
  const temp = hmac(sha256, ck, ikm);
  const o1 = hmac(sha256, temp, Uint8Array.of(1));
  const o2 = hmac(sha256, temp, concat(o1, Uint8Array.of(2)));
  if (outputs === 2) return [o1, o2];
  return [o1, o2, hmac(sha256, temp, concat(o2, Uint8Array.of(3)))];
}

function nonce(n: bigint): Uint8Array {
  const out = new Uint8Array(12);
  new DataView(out.buffer).setBigUint64(4, n, true);
  return out;
}

export class CipherState {
  constructor(public k: Uint8Array | null = null, public n: bigint = 0n) {}

  hasKey(): boolean {
    return this.k !== null;
  }

  encrypt(ad: Uint8Array, plaintext: Uint8Array): Uint8Array {
    if (this.k === null) return plaintext;
    if (this.n >= MAX_NONCE) throw new NoiseError("This session has sent all the messages it may; connect again");
    const out = chacha20poly1305(this.k, nonce(this.n), ad).encrypt(plaintext);
    this.n += 1n;
    return out;
  }

  decrypt(ad: Uint8Array, ciphertext: Uint8Array): Uint8Array {
    if (this.k === null) return ciphertext;
    if (this.n >= MAX_NONCE) throw new NoiseError("This session has received all the messages it may; connect again");
    let out: Uint8Array;
    try {
      out = chacha20poly1305(this.k, nonce(this.n), ad).decrypt(ciphertext);
    } catch {
      throw new NoiseError("A message failed its check: changed, repeated, reordered or for another session");
    }
    this.n += 1n; // only after a message checks
    return out;
  }
}

class SymmetricState {
  h: Uint8Array;
  ck: Uint8Array;
  cipher = new CipherState();

  constructor(protocol: string) {
    const name = new TextEncoder().encode(protocol);
    if (name.length <= HASHLEN) {
      this.h = new Uint8Array(HASHLEN);
      this.h.set(name);
    } else {
      this.h = sha256(name);
    }
    this.ck = this.h;
  }

  mixKey(ikm: Uint8Array): void {
    const [ck, temp] = hkdf(this.ck, ikm, 2);
    this.ck = ck;
    this.cipher = new CipherState(temp.slice(0, 32));
  }

  mixHash(data: Uint8Array): void {
    this.h = sha256(concat(this.h, data));
  }

  mixKeyAndHash(ikm: Uint8Array): void {
    const [ck, tempH, tempK] = hkdf(this.ck, ikm, 3);
    this.ck = ck;
    this.mixHash(tempH);
    this.cipher = new CipherState(tempK.slice(0, 32));
  }

  encryptAndHash(plaintext: Uint8Array): Uint8Array {
    const out = this.cipher.encrypt(this.h, plaintext);
    this.mixHash(out);
    return out;
  }

  decryptAndHash(ciphertext: Uint8Array): Uint8Array {
    const out = this.cipher.decrypt(this.h, ciphertext);
    this.mixHash(ciphertext);
    return out;
  }

  split(): [CipherState, CipherState] {
    const [k1, k2] = hkdf(this.ck, new Uint8Array(0), 2);
    return [new CipherState(k1.slice(0, 32)), new CipherState(k2.slice(0, 32))];
  }
}

export class Session {
  constructor(public send: CipherState, public receive: CipherState, public handshakeHash: Uint8Array,
              public remoteStatic: Uint8Array) {}

  encrypt(plaintext: Uint8Array, ad: Uint8Array = new Uint8Array(0)): Uint8Array {
    if (plaintext.length + TAGLEN > MAX_MESSAGE) throw new NoiseError("A Noise message is at most 65,535 bytes");
    return this.send.encrypt(ad, plaintext);
  }

  decrypt(ciphertext: Uint8Array, ad: Uint8Array = new Uint8Array(0)): Uint8Array {
    if (ciphertext.length > MAX_MESSAGE || ciphertext.length < TAGLEN) throw new NoiseError("A message has the wrong length");
    return this.receive.decrypt(ad, ciphertext);
  }
}

export interface HandshakeOptions {
  static: KeyPair;
  remoteStatic?: Uint8Array;
  psk?: Uint8Array;
  prologue?: Uint8Array;
  ephemeral?: KeyPair; // test vectors only
}

export class Handshake {
  private s: KeyPair;
  private e: KeyPair | null;
  private rs: Uint8Array | null;
  private re: Uint8Array | null = null;
  private psk: Uint8Array | null;
  private messages: string[][];
  private turn = 0;
  private state: SymmetricState;
  session: Session | null = null;

  constructor(public protocol: string, public initiator: boolean, opts: HandshakeOptions) {
    const pattern = PATTERNS[protocol];
    if (!pattern) throw new Error(`Unknown Noise protocol ${protocol}`);
    if (pattern.pre[0].length && !opts.remoteStatic) throw new Error("A KK handshake needs the other side's static key");
    if (protocol.includes("psk") && opts.psk?.length !== 32) throw new Error("The pairing secret is 32 bytes");
    this.s = opts.static;
    this.e = opts.ephemeral ?? null;
    this.rs = opts.remoteStatic ?? null;
    this.psk = opts.psk ?? null;
    this.messages = pattern.messages;
    this.state = new SymmetricState(protocol);
    this.state.mixHash(opts.prologue ?? new Uint8Array(0));
    for (const [ownerIsInitiator, tokens] of [[true, pattern.pre[0]], [false, pattern.pre[1]]] as const) {
      for (const token of tokens) {
        if (token === "s") this.state.mixHash(ownerIsInitiator === initiator ? this.s.publicKey : this.rs!);
      }
    }
  }

  get myTurn(): boolean {
    return (this.turn % 2 === 0) === this.initiator;
  }

  get done(): boolean {
    return this.session !== null;
  }

  private dhToken(token: string): Uint8Array {
    const { e, s, re, rs } = this;
    let pair: KeyPair | null;
    let pub: Uint8Array | null;
    if (token === "ee") [pair, pub] = [e, re];
    else if (token === "ss") [pair, pub] = [s, rs];
    else if (token === "es") [pair, pub] = this.initiator ? [e, rs] : [s, re];
    else [pair, pub] = this.initiator ? [s, re] : [e, rs];
    if (!pair || !pub) throw new NoiseError("The handshake is missing a key");
    return dh(pair, pub);
  }

  write(payload: Uint8Array = new Uint8Array(0)): Uint8Array {
    if (this.done || !this.myTurn) throw new NoiseError("It isn't this side's turn to send a handshake message");
    const out: Uint8Array[] = [];
    for (const token of this.messages[this.turn]) {
      if (token === "e") {
        this.e ??= keyPair();
        out.push(this.e.publicKey);
        this.state.mixHash(this.e.publicKey);
        if (this.psk) this.state.mixKey(this.e.publicKey);
      } else if (token === "s") {
        out.push(this.state.encryptAndHash(this.s.publicKey));
      } else if (token === "psk") {
        this.state.mixKeyAndHash(this.psk!);
      } else {
        this.state.mixKey(this.dhToken(token));
      }
    }
    out.push(this.state.encryptAndHash(payload));
    const message = concat(...out);
    if (message.length > MAX_MESSAGE) throw new NoiseError("A Noise message is at most 65,535 bytes");
    this.next();
    return message;
  }

  read(message: Uint8Array): Uint8Array {
    if (this.done || this.myTurn) throw new NoiseError("It isn't the other side's turn to send a handshake message");
    if (message.length > MAX_MESSAGE) throw new NoiseError("A Noise message is at most 65,535 bytes");
    let rest = message;
    for (const token of this.messages[this.turn]) {
      if (token === "e") {
        if (rest.length < DHLEN) throw new NoiseError("A handshake message is too short");
        this.re = rest.slice(0, DHLEN);
        rest = rest.slice(DHLEN);
        this.state.mixHash(this.re);
        if (this.psk) this.state.mixKey(this.re);
      } else if (token === "s") {
        const size = DHLEN + (this.state.cipher.hasKey() ? TAGLEN : 0);
        if (rest.length < size) throw new NoiseError("A handshake message is too short");
        this.rs = this.state.decryptAndHash(rest.slice(0, size));
        rest = rest.slice(size);
      } else if (token === "psk") {
        this.state.mixKeyAndHash(this.psk!);
      } else {
        this.state.mixKey(this.dhToken(token));
      }
    }
    const payload = this.state.decryptAndHash(rest);
    this.next();
    return payload;
  }

  private next(): void {
    this.turn += 1;
    if (this.turn === this.messages.length) {
      const [c1, c2] = this.state.split();
      const [send, receive] = this.initiator ? [c1, c2] : [c2, c1];
      this.session = new Session(send, receive, this.state.h, this.rs!);
    }
  }
}
