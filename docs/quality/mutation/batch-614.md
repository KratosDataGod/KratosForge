# Mutation testing, batch 614

A re-score of `databricks_notebook_helpers.py`, which says which Databricks notebook helpers (`dbutils` calls and `%` magics) run on this PC, and writes the page that lists them. It was last scored in batch 68 at **100%** (kinds all, 44 of 44), from 0% before that batch's tests. Since that run's `main` (9091dd082, 2026-11-16), three commits changed it: 266bade159 (product data check, #2944), 52b7bf9b33 (magics answer as Databricks documents or are refused by name, WR-311, #3047) and 7c957d8041 (dbutils answers as the Databricks reference documents, WR-315, #3106). It still has 44 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 44 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 68's test_databricks_notebook_helpers_mutation, plus test_databricks_notebook_helpers, which batch 68 left out whole. Only one of its tests, `test_the_docs_page_is_up_to_date`, reads `docs/databricks-notebook-helpers.md`, so only that one was left out with `--deselect`. No other test in the set reads `docs/`, `examples/` or `app/`.

Every mutant was killed, so no new tests were needed. One kill was checked by hand (`status == "runs" and note` to `or`): it fails a test of the set.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_notebook_helpers.py` | test_databricks_notebook_helpers_mutation, test_databricks_notebook_helpers (less its docs test) | 44 of 44 (44 + 0) | 44 / 0 | **100%** | 44/44 → 44/44 | none | 44 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **databricks_notebook_helpers.py**: none survived, so no new tests needed.

### Left

None.
