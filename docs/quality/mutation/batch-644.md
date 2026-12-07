# Mutation testing, batch 644

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The PC's link to a companion relay: one outbound WebSocket that signs the relay's challenge, keeps the list of paired phones current there, and serves each phone the relay connects like a phone on the LAN (`companion/relay_link.py`, MC-008).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 160 of 160 mutants ran (151 point + 9 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_companion_relay_link, about 3 s a session; it is the only test file that uses the module. Its tests run a real relay, listener and link on 127.0.0.1. It doesn't read `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Three kills, picked at random (139, 46 and 66), were run again by hand without `-x`, and each failed real tests.

The new tests use a scripted relay on 127.0.0.1, so each test says exactly what the relay sends. One mutant (index 124, the `raise Closed("relay closed")` when the relay hangs up removed) makes the link read the closed socket forever without giving its event loop back, and it used over 4 GB in a minute. The test for it runs the link on a thread of its own and checks it ended within 2 s, so that mutant now fails in about 10 s and stays under 600 MB.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/relay_link.py` | test_companion_relay_link (+ test_companion_relay_link_mutation) | 160 of 160 (151 + 9) | 86 / 74 | **53.8%** | 85/151 → 150/151 | 1/9 → 9/9 | 159 / 1 | **99.4%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **companion/relay_link.py**:
  - Server frames: a frame needs two bytes and an empty one is two; reserved bits, a missing FIN or a mask are refused; any opcode with FIN and no mask is read. Long frames (126 to 70,000 bytes, both extended lengths) are read whole and not before, an extended length of nothing is complete at its header, and a frame may be as large as a WebSocket message and no larger, the length's top byte included.
  - A phone's connection isn't signed in at first and holds 64 messages. Sixteen phones may sign in through the relay, and signing in again changes nothing.
  - Before signing in, a wait ends when the handshake time is used up; a signed-in phone isn't held to it. A wait with no time given is the deadline before signing in and the idle time after. A phone that left ends the wait.
  - Sending needs the relay, and a phone list that can't be read lets nobody in.
  - Signing in: the link signs the challenge with its key and names its phones. A refused upgrade, a close from the relay (even with more behind it), a relay that hangs up and a relay that won't have this PC each end the session in their own words. The session ends when the link is turned off.
  - A changed phone list is sent on channel 0, and the list is checked every `RECHECK` seconds even while phones keep the link busy, and not more often.
  - A frame from the relay needs its 9-byte header.
  - A phone is served and its end is told to the relay; an `open` for a phone already open is refused; a phone the relay closed isn't closed again; at most 32 phones are open at once; a phone flooding the PC is dropped.
  - The thread is a daemon, start and stop wait 10 s, and stop before the loop is ready does nothing.
  - Retries back off 1, 2, 5, 15 and 30 s, and a good session starts again from 1 s. A turned-off link waits without connecting. Stopping cancels phones still being served and waits 2 s for them, and stopping with none left is fine.
  - → `test_companion_relay_link_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `companion/relay_link.py` | 192 | `reader.read(65536)` → `read(65537)` | Equivalent: it is how much one read asks for. The bytes go into the buffer, and frames are cut from it the same way. |
