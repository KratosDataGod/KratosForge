# Mutation testing, batch 721

This batch scores one module for the first time: `companion/service.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The mobile companion on the PC, put together (MC-005/MC-006 wiring): the PC's Noise and relay keys sealed with DPAPI in the data folder, pairing a phone from the QR code and waiting for the person to allow it, storing it as a client for 90 days, the listener's handler for a phone's first message, a paired phone's reconnect with Noise KK, and ending one phone's connections or all of them (`companion/service.py`).

Its only change on `main` is #3491 (the mobile companion proof of concept, behind a developer flag). No earlier page scored it. The tests that cover it are test_companion_service, test_companion_golden, test_companion_relay_link, test_companion_page and one test in test_academy_sandbox (`test_the_engines_sealed_files_sit_directly_in_the_folders_the_appcontainer_checks`, the only one there that uses this module). The rest of test_academy_sandbox was left out: it runs learner code in a sandbox for about 60 seconds and never reaches this module. The phones in these tests are Python on real sockets on 127.0.0.1; no phone relay is reached.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 82 mutants, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was deselected. The "after" figure is a run of the 21 survivors again (`--only`) with the new file added. Its kills all took about 7 seconds, because the new file runs last; two of them (lines 168 and 208) were applied by hand to a copy of `sidecar/`, and each failed a real assertion in the new file.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `companion/service.py` | test_companion_service, test_companion_golden, test_companion_relay_link, test_companion_page, test_academy_sandbox (one test) (+ test_companion_service_mutation_b) | 82 of 82 (79 + 3) | 61 / 21 | **74.4%** | 61/79 → 79/79 | 0/3 → 3/3 | 82 / 0 | **100.0%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The PC's keys: nothing tested `load_keys`, since tests hand keys in. With a stand-in for DPAPI, the keys are made once, kept sealed with the module's purpose, and read back the same; a damaged file gives None and is left as it is; where DPAPI isn't there, there are no keys and no file.
- The first message's frame: three bytes (`P`, a zero length, one byte) is the shortest hello. An empty message, one or two bytes, a kind other than `P` or `K`, a name shorter than its length or a name that isn't ASCII each close the connection with "not a companion hello". The tests only checked that the connection closed, which an IndexError also does.
- Allowing a phone hands back the stored client, which ends exactly 90 days (90 × 86,400 seconds) after the PC's clock, with the grant asked for.
- A phone is usable until just before its end, and not at exactly its end (the boundary mutant).
- Ending one phone's connections ends only that phone's; an unknown phone ends none; ending all ends every phone's.
- When a phone has two connections and one ends, the other is still listed and still answers; when both end, the phone isn't listed.
- A pairing waits 120 + 5 seconds for the person, polled until exactly then and not after (the module's own clock is replaced). A request that is paired but whose phone wasn't stored tells the phone nothing, and ends quietly instead of with a TypeError.
- These tests are in `test_companion_service_mutation_b.py`.

### Left

None.
