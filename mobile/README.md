# KratosForge Mobile (proof of concept)

The phone companion's proof of concept (MC-007, docs/product/mobile-companion-plan.md). A developer
preview that runs in Expo Go on your own phone, against KratosForge on your own PC, over your own
network. Nothing here is released, and nothing uses a cloud service.

## What's here

- `src/`: the protocol core with no React Native in it, tested in Node. `noise.ts` (Noise XXpsk3 and
  KK), `protocol.ts` (QR code, pairing code, hello, signed commands), `client.ts` (pair, reconnect
  directly or through a relay, calls and commands) and `view.ts` (what the screens say about a run).
- `app/`: the six screens (Scan, Home, Jobs, Job details, Run, Settings) for Expo Go, built to the
  approved phone sketch. Keys are software keys in the phone's secure storage (the PoC exception in
  ADR MC-ADR-003). Cancel and Start ask for Face ID, a fingerprint or the passcode first.
- `test/`: Node tests. `interop.test.mjs` and `client.test.mjs` run against the PC's own Python
  (`test/pc_side.py`, `test/pc_live.py`), so both sides stay in step.

## Trying it

On the PC (a developer build of KratosForge):

1. Set the environment variable `KRATOSFORGE_COMPANION_POC=1` and start KratosForge. Settings gets
   a **Mobile companion** tab. Without the variable the tab and every companion call are off.
2. Optional: to try the relay, run one on your network
   (`python -m fabric_desktop.companion.relay --host <a private address on your network> --port 51516`;
   it refuses public addresses, CGNAT/Tailscale 100.64.0.0/10 included, because the PoC relay has no TLS yet) and also set
   `KRATOSFORGE_COMPANION_RELAY=<that address>:51516` before starting KratosForge.
3. In Settings > Mobile companion, turn on **Let phones connect to this PC**. The PC must be on a
   network Windows calls Private or Domain.

On a computer with Node 22 (this folder):

4. `npm ci` then `npm start`. Expo shows a QR code for Expo Go.
5. Open Expo Go on the phone (same network) and scan Expo's code. KratosForge Mobile opens.

Then:

6. On the PC, choose **Pair a phone**. On the phone, scan the PC's code. Check the 6 digits match on
   both, and choose **Allow** on the PC (Monitor only, or Monitor and run allowed items).
7. Home, Jobs and Run now show this PC's runs and allowed schedules.

## Tests

`npm test` builds the core, type-checks the screens and runs the Node tests. Set `KF_PYTHON` to the
sidecar's Python to run the tests against the PC's code (they skip without it).
