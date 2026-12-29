# Mutation testing, batch 648

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- What Settings > Mobile companion calls: hidden and refused without the developer flag, the switch that starts and stops the listener and the relay link, pairing from the page, the person's answer, removing a phone, Disconnect all phones, and which schedules a phone may run (`companion_service.py`, MC-006).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 109 of 109 mutants ran (107 point + 2 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_companion_page and test_fail_closed_actions, about 5 s a session. The page tests use real sockets on 127.0.0.1 only, and the new tests put a stand-in in place of the relay link, so nothing connects to a relay. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Three kills, picked at random (4, 88 and 30), and two of the last (101 and 103), were run again by hand without `-x`, and each failed real tests.

The first "after" run was stopped part way for a pause in the work, so it was thrown away and made again from the start. That run left one survivor (55, below); a test was added for it, and it was run again on its own with the whole set and killed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion_service.py` | test_companion_page, test_fail_closed_actions (+ test_companion_service_mutation) | 109 of 109 (107 + 2) | 80 / 29 | **73.4%** | 79/107 → 107/107 | 1/2 → 2/2 | 109 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **companion_service.py**:
  - Without the flag the service refuses in its own words. A status that can't start (no safe place for the keys) still says the companion is available; a ready one says available and ready.
  - The relay link is made with the relay's host and port, the phones' keys and the switch, and is started; the status says whether a relay is set and connected; the pairing code names the relay with the link's routing id; shutdown stops the link.
  - A relay set after the switch was turned on, or unset while a link still runs, isn't put in the code.
  - A paired phone's monitor key (65 bytes) is given to the link; a phone with no keys is passed over.
  - Stopping drops the phones, and a state with no service stops too. Shutdown stops what runs and makes nothing when nothing was started.
  - A failed start turns the switch off and passes the error on.
  - Pairing needs a running listener even when the switch is on, is refused when no address can be reached, and a pairing refusal is given in its own words.
  - An unknown grant is refused by name, before anything else is asked, even without the flag. Cancelling gives the status. An allow the list refuses is given in its own words.
  - A relay port is 1 to 65,535.
  - → `test_companion_service_mutation.py`.

### Left

None.
