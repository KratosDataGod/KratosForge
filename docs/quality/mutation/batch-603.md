# Mutation testing, batch 603

A re-score of `prod_writes_service.py`, which makes a notebook cell's MERGE, UPDATE, DELETE, VACUUM or RESTORE on a workspace marked Prod wait for the person to type the workspace's name: the Prod workspaces remembered on this PC, the refusal, the typed name and the one-run allowance it gives. It was last scored in batch 119 at **80.3%** before and **100%** after (76 of 76, kinds all), with nothing left. Since that run's `main` (5865db954, 2026-11-18), one commit changed it: #3005 (ask Prod changes from threads that outlive their cell, and from control handlers). It added the refusal for a write that is no running cell's own, with its tests in `test_prod_writes.py`. The module still has 76 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 76 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 119's: test_prod_writes and test_prod_writes_mutation. Neither reads `docs/`, `examples/` or `app/`, and both pass in a copy of `sidecar/` on its own. There is no other `test_prod_writes*` mutation, re-score or uncapped file on `main`. Three kills were checked by hand: each fails a named test.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `prod_writes_service.py` | test_prod_writes, test_prod_writes_mutation | 76 of 76 (72 + 4) | 76 / 0 | **100%** | 72/72 → 72/72 | 4/4 → 4/4 | 76 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **prod_writes_service.py**: none survived, so no new tests were needed. Batch 119's tests still kill every mutant, and #3005's tests in `test_prod_writes.py` kill the new refusal's mutants.

### Left

None.
