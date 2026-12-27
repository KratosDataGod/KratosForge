# Mutation testing, batch 642

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- The companion listener: it binds each private address the PC has, on one port, and keeps connections that haven't finished their handshake short, few and slow to retry (`companion/listener.py`, MC-003).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 112 of 112 mutants ran (107 point + 5 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_companion_listener, test_companion_page, test_companion_relay_link and test_companion_service, about 5 s a session. Every test uses real sockets on 127.0.0.1 only. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used. Three kills, picked at random (41, 111 and 98), were run again by hand without `-x`, and each failed real tests.

Two mutants' runs timed out in the "before" run, both at line 172 (`if self._stopping is not None` negated, and `is not` → `is`): `stop()` then never stops the loop and waits 10 s for the thread in every test. Each was run again on its own with a 1,200 s limit and failed a test there, so both count as killed. In the "after" run they timed out again, and were run again the same way with the new tests, with mutant 83 (see below): all three were killed. The container restarted while the first timeout reruns were going; they were made again from the start.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/listener.py` | test_companion_listener, test_companion_page, test_companion_relay_link, test_companion_service (+ test_companion_listener_mutation) | 112 of 112 (107 + 5) | 78 / 34 | **69.6%** | 75/107 → 102/107 | 3/5 → 4/5 | 106 / 6 | **94.6%** | 6 equivalent |

The "before" kills include the two timeouts, checked as above.

### What the survivors were, and the tests that now kill them

- **companion/listener.py**:
  - Each limit at its real value, not one a test sets: 5 connections a minute from one address (counted by address, not by port), 32 connections waiting to sign in and 16 phones signed in.
  - The rate answer is `False` when full, and a connection exactly a minute old still counts.
  - A listener asks for any free port unless given one, and an upgrade request of up to 8 KB is read.
  - Signing in marks the connection, once.
  - Before signing in, a wait ends when the handshake time (`PRE_AUTH`) is used up, even if a longer wait was asked; a new connection still gets its message. A signed-in connection isn't held to that time.
  - A bad frame ends the connection with the frame's own reason, a close is answered with a close and ends it, and a pong is passed over.
  - Allowing loopback (for tests) doesn't allow public addresses.
  - The listener's thread is a daemon. Starting waits up to 10 s for it, and stopping waits up to 10 s for the thread and 2 s for handlers and servers.
  - Stopping cancels handlers still waiting and waits for them, and stopping with none to cancel is fine. Stop and disconnect without a running loop do nothing.
  - `run_in` gives back the coroutine's result and waits up to 10 s.
  - → `test_companion_listener_mutation.py`.

Mutant 83 (the `raise Closed(...)` for a bad frame removed) still survived the first "after" run: the test then waited for a frame that never came and ended with "timed out", which is also `Closed`. The test now checks the reason, and the rerun above killed it.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `companion/listener.py` | 251 | `if len(self._attempts) > 1024` negated | Equivalent: `_allow` never leaves a table entry empty (it either appends to it or returns `False` because it is full), so the clean-up that follows deletes nothing whenever it runs. See "Bugs found". |
| `companion/listener.py` | 251 | `>` → `<=` | Equivalent, for the same reason. |
| `companion/listener.py` | 251 | `1024` → `1025` | Equivalent, for the same reason. |
| `companion/listener.py` | 251 | `>` → `>=` (boundary) | Equivalent, for the same reason. |
| `companion/listener.py` | 229 | `ws.MAX_HEADER + 64` → `+ 65` | Equivalent: the reader's limit only decides where a header longer than 8,192 bytes is refused. Past that, `ws.parse_upgrade` refuses it anyway, and both write the same `ws.REFUSED`. |
| `companion/listener.py` | 83 | `read(65536)` → `read(65537)` | Equivalent: it is how much one read asks for. The bytes go into the buffer, and frames are cut from it the same way. |

## Bugs found

- **The listener's rate table never shrinks.** It is the same pattern as the relay's (batch 639). `Listener._allow` keeps one entry per address. Past 1,024 entries it is meant to forget the quiet ones ("so the table stays small"), but no entry is ever empty: old times are removed only when that same address connects again, and then a new time is added. So every address seen once stays while the listener runs. On a private network this is small, but the comment's promise isn't kept. `test_the_rate_table_keeps_every_address_ever_seen` pins today's behaviour with a comment. It has no issue id yet; it was passed to the lead.

  **Fixed on main by #3683** (after this batch was scored): the listener now uses `companion/ratelimit.RateTable`, which holds at most 1,024 addresses and forgets quiet ones. The four `len(self._attempts) > 1024` equivalents above no longer exist. The pinning test became `test_the_rate_table_holds_1024_addresses_and_forgets_quiet_ones`. The score above is for main aa25ca38e.
