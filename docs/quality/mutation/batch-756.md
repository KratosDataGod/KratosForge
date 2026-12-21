# Mutation testing, batch 756

A re-score of `excellence/inspect_models.py` on today's `main`. It takes a semantic model's parsed definition (`model.bim`) and returns only names and counts: relationships that filter both ways, the roles that filter rows and their tables, the Direct Lake tables and how they read, and what rules SM001, SM002 and SM004 matched. Batch 261 scored it at **93.7%** after (kinds all, every mutant), and batch 354 again at **93.7%** (kinds all, all 63 mutants), each with 4 equivalent mutants. Since batch 354's `main` (2026-11-23), one commit changed it: #3227 (excellence engine hardening), which gives a definition that isn't shaped like a model an `error` instead of a crash. That is not an open bug fix, and the module still has 63 mutants.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 63 mutants, so all of them ran. The test set was the files batches 261 and 354 used: test_excellence_models, test_excellence_catalog, test_excellence_inspect_mutation and test_excellence_inspect_models_mutation. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/inspect_models.py` | test_excellence_models, test_excellence_catalog, test_excellence_inspect_mutation, test_excellence_inspect_models_mutation | 63 of 63 (61 + 2) | 59 / 4 | **93.7%** | 57/61 → 57/61 | 2/2 → 2/2 | 59 / 4 | **93.7%** | 4 equivalent |

No bugs were found. The 4 survivors are the 4 that batches 261 and 354 found equivalent, so no new tests were needed.

### What the survivors were, and the tests that now kill them

- **excellence/inspect_models.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/inspect_models.py` | 56 | a table's `dimension` set to `False` | Equivalent, as batch 354 said: only SM006 reads it, and SM006 is turned off here. |
| `excellence/inspect_models.py` | 68 (3 mutants) | the relationship's `active` flag changed (`is not False` to `is False`, and either constant swapped) | Equivalent, as batch 354 said: SM001, SM002 and SM004, the rules run here, don't read it. |
