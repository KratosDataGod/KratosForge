# Mutation testing, batch 643

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Pairing a phone with this PC by QR code: the one-time request and its code, the phone's handshake messages, the 6-digit code both screens show, and the person's answer (`companion/pairing.py`, MC-002).

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` as it is there, and `--cap 100000 --seed 7 --kinds all`, so all 144 of 144 mutants ran (138 point + 6 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second plugin refused any connection to an address other than this machine and logged it. Both plugins are small and not committed. The log stayed empty.

The set is test_companion_golden, test_companion_page, test_companion_pairing, test_companion_relay_link and test_companion_service, about 5 s a session. None of them reads `docs/`, `examples/` or `app/`. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. No `-k` filter was used, and no mutant's run timed out. Three kills, picked at random (35, 43 and 14), were run again by hand without `-x`, and each failed real tests.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/pairing.py` | test_companion_golden, test_companion_page, test_companion_pairing, test_companion_relay_link, test_companion_service (+ test_companion_pairing_mutation) | 144 of 144 (138 + 6) | 123 / 21 | **85.4%** | 122/138 → 138/138 | 1/6 → 6/6 | 144 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **companion/pairing.py**:
  - The limits have their documented values (120 s, 3 waiting, 8 addresses), and a code carries at most eight addresses, both when it is made and when it is read.
  - `unb64` refuses text that isn't short ASCII base64 in its own words, reads up to 200 characters, and says when a key has the wrong length.
  - A code is text of at most 2,048 characters that starts with `kfpair:1?`, and a code with a broken part is refused.
  - A code expires at exactly two minutes.
  - An ended request is kept for four minutes so the page can say what became of it, then forgotten.
  - Request and device ids have 16 hex digits.
  - Cancelling or asking for an unknown request does nothing, and cancelling one already answered leaves it as it is.
  - A phone's hello is read up to 4,096 bytes; one byte more is "didn't say who it is".
  - The time left to answer never goes below nothing.
  - → `test_companion_pairing_mutation.py`.

### Left

None.
