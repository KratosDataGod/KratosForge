# Mutation testing, batch 707

A re-score of `meta/data_health.py`, data health read from the Delta log: how fresh each table is, the rows each load wrote against the usual, schema changes, and the alerts they raise. It was first scored in batch 95 at **81.5%** before and **99.3%** after (all 146 mutants, `--kinds all`, 1 equivalent left), and last in batch 257 at **99.3%** (all 146 mutants, `--kinds all`, no new tests needed). No commit has changed it since batch 257's `main` (ddc89182d, 2026-11-20), and no open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 146 mutants, fewer than the cap, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batches 95 and 257's: test_data_health and test_data_health_mutation. Neither reads `docs/`, `examples/` or `app/`, so nothing was left out.

Many of the last mutants were killed after about 25 seconds each, close to the time the whole set takes, which is how a late false kill looks. Five of them (0, 140, 142, 143 and 144) were run again on their own afterwards with `--only`, and each was killed again.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/data_health.py` | test_data_health, test_data_health_mutation | 146 of 146 (140 + 6) | 145 / 1 | **99.3%** | no change needed | no change needed | 145 / 1 | **99.3%** | 1 equivalent |

No bugs were found. No new tests were needed: the one mutant left is the one batches 95 and 257 explained.

### What the survivors were, and the tests that now kill them

None: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/data_health.py` | 163 | `distance > 0` to `>=` for high or low | Equivalent, as batches 95 and 257 said: it is reached only for an unusual load, whose distance is beyond the band, so it is never 0. |
