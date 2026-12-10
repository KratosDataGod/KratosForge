# Mutation testing, batch 739

A re-score of `academy/sqlprojlab.py`, the `sqlproj_lab` adapter of the Academy: a learner's change set over a warehouse database project, read as text, each file checked for one object in Fabric's Git layout, built in an in-memory DuckDB with no file or network access, and graded by `project_builds`, `objects_present`, `deploy_safe` and `result_matches`. It was scored twice by two lanes. Batch 424 scored it at **74.7%** before and **97.3%** after (150 of 226, `--kinds all`), with four left as equivalent. Batch 429 ran every mutant (uncapped) and scored it at **77.0%** before and **99.6%** after, with one equivalent mutant left. Since batch 424's `main` (ea988e99, 2026-11-23) and batch 429's (c3f3393d5a), git shows no commit on it. It still has 226 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 226 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set is test_academy_sqlprojlab (both earlier pages), with test_academy_sqlprojlab_mutation_b (batch 424) and test_academy_sqlprojlab_mutation (batch 429). It runs in about 8 seconds. Everything runs in the test's own process on an in-memory DuckDB; no learner process starts and nothing makes a network call. None of these files reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `academy/sqlprojlab.py` | test_academy_sqlprojlab, test_academy_sqlprojlab_mutation_b, test_academy_sqlprojlab_mutation | 150 of 226 (146 + 4) | 149 / 1 | **99.3%** | 145/146 → no change needed | 4/4 → no change needed | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found. No new tests were needed: the one survivor is the mutant both earlier pages left as equivalent.

Batch 424 also called two other mutants equivalent: an extra schema made from each object's name (line 206) and a schema name with a double quote quoted wrongly (line 208). Batch 429 found them not equivalent and added tests for them. Both are in this run's sample (mutant 180 at line 206, and 191, 203 and 214 at line 208), and batch 429's tests kill them, so batch 424's reasons for them no longer hold.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `academy/sqlprojlab.py` | 316 | `fetchmany(MAX_ROWS + 1)` to `+ 0` | Equivalent, as batches 424 and 429 said: only `rows[:MAX_ROWS]` is used, so the extra row is never read. |
