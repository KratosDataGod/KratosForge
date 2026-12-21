# Mutation testing, batch 572

A re-score of `orchestration/registry.py`, what KratosForge can do with each pipeline activity type: the rules an entry must meet, the classification order and the compatibility report for a pipeline. It was last scored in batch 94 at **98.0%** (kinds all, 101 of 101 mutants, 2 equivalent). Batch 94 also found a bug (an unknown planned classification raised `KeyError`); it was fixed and its marker removed. Since batch 94's `main` (7be2906d5, 2026-11-18), one commit changed it: 982057ac4 (activity registry and receipts, two fixes found by mutation testing, #3103). It still has 101 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 101 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 94's: test_activity_registry, test_pipeline_coverage, test_orchestration_runner_mutation, test_pipeline_gotchas, test_pipeline_adapters_mutation and test_orchestration_registry_mutation. No other test_orchestration_registry mutation, rescore or uncapped file is on `main`. As in batch 94, three tests read `docs/` and were deselected: `test_activity_registry.py::test_example_report_in_docs_is_current`, `test_pipeline_coverage.py::test_the_page_is_up_to_date` and `test_pipeline_coverage.py::test_the_page_is_in_the_docs_site`.

The same 2 mutants survived as in batch 94, and batch 94 explained both as equivalent. The lines are unchanged, so no new tests were needed. Two late kills were checked by hand in a copy of `sidecar/`, and each fails a real test.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `orchestration/registry.py` | test_activity_registry (1 deselected), test_pipeline_coverage (2 deselected), test_orchestration_runner_mutation, test_pipeline_gotchas, test_pipeline_adapters_mutation, test_orchestration_registry_mutation | 101 of 101 (100 + 1) | 99 / 2 | **98.0%** | 98/100 → 98/100 | 1/1 → 1/1 | 99 / 2 | **98.0%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Only batch 94's two equivalent mutants survived, so no new tests were needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `orchestration/registry.py` | 52 | the rank of `unsupported` from 4 to 5 | Equivalent, as batch 94 said: it is still the highest rank, and still below the 9 given to a classification that isn't known. |
| `orchestration/registry.py` | 289 | the rank of a classification that isn't known from 9 to 10 | Equivalent, as batch 94 said: both are above every rank. |
