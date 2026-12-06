# Mutation testing, batch 639

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The blind relay for the mobile companion: it lets a PC and that PC's paired phones reach each other away from home, and forwards their Noise messages without reading them (`companion/relay.py`, MC-008).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 204 of 204 mutants ran (193 point + 11 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_companion_relay and test_companion_relay_link, about 3 s a session. Every test uses real sockets on 127.0.0.1 only. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used.

One mutant's run timed out (index 160, the `raise Refused("closed")` at line 128 removed). It was run again on its own with a 1,200 s limit and failed a test there, so it counts as killed. Four other kills, picked at random (50, 29, 95 and 186), were run again by hand without `-x`, and each failed real tests.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/relay.py` | test_companion_relay, test_companion_relay_link (+ test_companion_relay_mutation) | 204 of 204 (193 + 11) | 129 / 75 | **63.2%** | 128/193 → 188/193 | 1/11 → 10/11 | 198 / 6 | **97.1%** | 6 equivalent |

The "before" kills include the one timeout (index 160), checked as above.

### What the survivors were, and the tests that now kill them

- **companion/relay.py**:
  - Each limit at its real value, not one a test sets: 30 connections a minute from one address (counted by address, not by port), 10 a minute per phone key, 64 connections waiting to sign in, 1,000 PCs, 16 phones per PC and 64 keys in a phone list.
  - The rate window is 60 seconds: a connection exactly a minute old still counts.
  - A frame of exactly 65,544 bytes is forwarded, and one byte more is refused as `too_large` and the phone is closed.
  - A hello is read up to 8,192 bytes, and an upgrade request of up to 8 KB is read.
  - A PC frame needs its 9-byte header (9 bytes is an empty message), and a frame of an unknown kind ends the link.
  - A new phone list keeps the phones still on it. A close for a channel that isn't there does nothing. A phone whose channel is gone sends nothing more.
  - `unb64` refuses text that isn't short ASCII base64 or isn't the size asked for. A phone list is lowercase SHA-256 hex. A phone names its PC by a 64-character id.
  - A frame that breaks the WebSocket rules is refused as `invalid`; a ping is answered, and a close ends the wait.
  - Channels are numbered from 1, the counters count PCs, phones, refusals and bytes each way, and a peer that signed in no longer counts as waiting.
  - The command line needs a host, never listens on every address, listens on port 51516 by default, and prints the counts every 60 seconds.
  - → `test_companion_relay_mutation.py`.

The relay tests' own `Client.closed()` counts 2 s of silence as closed, so several existing tests passed with the drop or close they check removed. The new tests use a stricter check that only an ended connection passes.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `companion/relay.py` | 196 | `if len(table) > 4096` negated | Equivalent: `_rate` never leaves a table entry empty (it either appends to it or returns `False` because it is full), so the clean-up that follows deletes nothing whenever it runs. See "Bugs found". |
| `companion/relay.py` | 196 | `>` → `<=` | Equivalent, for the same reason. |
| `companion/relay.py` | 196 | `4096` → `4097` | Equivalent, for the same reason. |
| `companion/relay.py` | 196 | `>` → `>=` (boundary) | Equivalent, for the same reason. |
| `companion/relay.py` | 202 | `ws.MAX_HEADER + 64` → `+ 65` | Equivalent: the reader's limit only decides where a header longer than 8,192 bytes is refused. Past that, `ws.parse_upgrade` refuses it anyway, and both write the same `ws.REFUSED`. |
| `companion/relay.py` | 126 | `read(65536)` → `read(65537)` | Equivalent: it is how much one read asks for. The bytes go into the buffer, and frames are cut from it the same way. |

## Bugs found

- **The relay's rate tables never shrink.** `Relay._rate` keeps one entry per address (`_ips`) and per phone key (`_keys`). Past 4,096 entries it is meant to drop the empty ones, but no entry is ever empty: old times are removed only when that same key connects again, and then a new time is added. So every address or phone key seen once stays for as long as the relay runs, and a relay reachable from many addresses grows without limit. `test_the_rate_tables_keep_every_address_ever_seen` pins today's behaviour with a comment. It has no issue id yet; it was passed to the lead.

  **Fixed on main by #3683** (after this batch was scored): the relay now uses `companion/ratelimit.RateTable`, which holds at most `RATE_KEYS` keys and forgets quiet ones. `_rate` is gone, so the four `len(table) > 4096` equivalents above no longer exist. The pinning test became `test_the_rate_tables_hold_4096_keys_and_forget_quiet_ones`, and the other `_rate` tests now call the table. The score above is for main aa25ca38e.

A smaller note, not counted as a bug: a PC hello with the all-zero Ed25519 key and an all-zero signature is sometimes accepted, because that key is a small-order point. It only lets someone sign in as a PC nobody else uses, so it reaches no one's phones.
