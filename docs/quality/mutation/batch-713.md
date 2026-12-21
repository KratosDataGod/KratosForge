# Mutation testing, batch 713

A re-score of `localdata/manager.py`, the local data projects' engines: one engine per project, folders added to a project, background queries, their status and cancelling, and how long a finished result is kept. It was first scored in batch 5 at **74.5%** before and **100%** after (point mutants, all 51, none left), and its one boundary mutant in batch 210 at **100%** (1 of 1, no change needed). No commit has changed it since batch 210's `main` (bdf2c177, 2026-11-19), and no open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 54 mutants, fewer than the cap, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batch 210's: test_local_data, test_local_data_calls, test_local_sql_stop, test_localdata_manager_mutation and test_localdata_manager_edges. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The last mutants of the run were each killed after about 35 seconds, close to the time the whole set takes. That is what a late false kill would look like, so six of them (0, 49, 50, 51, 52 and 53) were run again on their own afterwards with `--only`, and each was killed again.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/manager.py` | test_local_data, test_local_data_calls, test_local_sql_stop, test_localdata_manager_mutation, test_localdata_manager_edges | 54 of 54 (53 + 1) | 54 / 0 | **100%** | no change needed | no change needed | 54 / 0 | **100%** | none |

No bugs were found. No new tests were needed: every mutant was killed.

### What the survivors were, and the tests that now kill them

None: no new tests needed.

### Left

None. Batches 5 and 210 left no mutant, so no earlier reason is reused or withdrawn.
