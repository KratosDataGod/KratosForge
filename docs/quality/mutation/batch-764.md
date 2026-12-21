# Mutation testing, batch 764

A re-score of `spark_read_options.py`, which makes the page of Spark read options this PC takes: each option of each format put to the reader's own check, honoured or refused, with the counts and the per-format tables. Batch 42 scored it at **82.4%**, batch 234 at **94.1%** (kinds all), and batch 535 at **94.1%** (kinds all, no new tests), each with 1 equivalent mutant. `main` hasn't changed the module since batch 234.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 17 mutants, all point mutants, so all of them ran. The test set was batch 535's: test_spark_read_options, test_spark_read_options_mutation and test_spark_read_options_rescore. `test_spark_read_options.py::test_the_docs_page_is_up_to_date` reads `docs/`, so it was deselected, as in batches 42, 234 and 535. The set first passed once on the unmutated copy.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_read_options.py` | test_spark_read_options (one test deselected), test_spark_read_options_mutation, test_spark_read_options_rescore | 17 of 17 (17 + 0) | 16 / 1 | **94.1%** | 16/17 → 16/17 | none | 16 / 1 | **94.1%** | 1 equivalent |

No bugs were found. No new tests were needed: the survivor is the one that batches 42, 234 and 535 found equivalent.

### What the survivors were, and the tests that now kill them

- **spark_read_options.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_read_options.py` | 46 | `has_schema=False` to `True` | Equivalent, as batches 42, 234 and 535 said: each option is checked with no value, and the schema only matters for options that take one. |
