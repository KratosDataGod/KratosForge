# Mutation testing, batch 735

A re-score of `model_practices.py`, the best practices for a layer's semantic model, checked on this PC from the metadata project: the model as Update model writes it (`model_item`, with each column's type from its contract or, for keys and Type 2 columns, from the project), and the seven SM rules (`check`), with a governance policy's settings. It was last scored in batch 66 at **73.4%** before and **100%** after (79 of 79, kinds all, none left). Since batch 66's `main` (3ca056487, 2026-11-16), git shows one commit on it, 266bade159 (#2944, the product data evening check), where git records the whole file as added; the file's text is the same as at batch 66. It still has 79 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has fewer than 150 mutants, so all 79 were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. Three kills (mutants 12, 40 and 70) were run again by hand in a fresh copy without `-x`: each failed real assertions (2, 1 and 1 tests).

The test set was batch 66's: test_model_practices, test_learn_labs and test_model_practices_mutation. As in batch 66, test_learn_guides and test_practice_docs reach the module but read `docs/`, so they were left out. No test was deselected.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `model_practices.py` | test_model_practices, test_learn_labs, test_model_practices_mutation | 79 of 79 (78 + 1) | 79 / 0 | **100%** | 78/78 → 78/78 | 1/1 → 1/1 | 79 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed. Batch 66's tests in `test_model_practices_mutation.py` still kill every mutant.

### Left

None. Batch 66 left no mutant, so no earlier reason is reused or withdrawn.
