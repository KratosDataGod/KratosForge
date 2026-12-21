# Mutation testing, batch 609

A re-score of `engines/runtimes.py`, for engines that run in a Python runtime of their own: the locked installs, the worker's environment, the CLI lookup and the worker session. It was last scored in batch 84 at **82.7%** before and **100%** after (150 of a sample of 150 from 162, kinds all), with nothing left. Since that run's `main` (e9097a765, 2026-11-17), three commits changed it: #2944 (product data evening check), #3319 (each governance error names the setting and what IT can do) and #3443 (Windows hardening rounds 7 and 8: quick shutdown, device names, held files). The module still has 162 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 162 mutants, so a sample of 150 was run. It still has no `<`, `<=`, `>` or `>=` comparison, so it has no boundary mutants. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 84's: test_runtimes, test_runtimes_edges, test_programs_from_path_only, test_dbconnect, test_engine_conformance and test_runtimes_mutation. None of them reads `docs/`, `examples/` or `app/`, and they pass in a copy of `sidecar/` on its own. There is no other `test_runtimes*` mutation, re-score or uncapped file on `main`. Four mutants of the worker session's reply check (lines 259 and 269) took about 300 seconds each to fail: the worker's reply is never taken as the answer, so a test waits until its own limit. Their runs failed well inside the 600-second limit, so they are kills, not timeouts. One of them (a swapped `in` on line 269) and two quick kills were checked by hand: each fails its tests.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/runtimes.py` | the 6 files of batch 84 | 150 of 162 (150 + 0) | 150 / 0 | **100%** | 150/150 → 150/150 | none | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/runtimes.py**: none survived, so no new tests were needed. Batch 84's tests still kill every sampled mutant, including those in the code #3319 and #3443 changed.

### Left

None.
