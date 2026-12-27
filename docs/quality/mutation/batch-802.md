# Mutation testing, batch 802

A targeted re-score of `spark_aggregates.py`, aimed at the code merged this week. The module gives Spark's aggregate results on DuckDB: empty arrays for `collect_list` and the like, `count` of several columns, `WITH ROLLUP` and `WITH CUBE`, the result types of percentiles, `grouping` and `count_if`, and `max_by` and `min_by`. Batch 113 left it at **100%** (kinds all, 30 of 30). Since then it has grown to 322 mutants. As in batch 800, this batch takes the mutants on the lines that three commits of this week last changed: #3876 (WR-368), #3877 (WR-369) and #3879 (WR-371). Only #3879 changed this module: a percentile, percentile_approx, approx_percentile, percentile_cont or percentile_disc whose percentage is outside 0.0 to 1.0, NULL, or read from a column now stops by name, as Spark does (`_constant`, `check_percentages`, called first in `spark_aggregate_results`). Its 69 lines hold 70 mutants.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the 70 mutants were picked with `--only`, so no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was batch 113's (test_spark_aggregates, test_spark_dataframe_decimals), the file that came with #3879 (test_spark_percentile_range), and test_spark_percentile_distinct, test_spark_dataframe_interval_median and test_spark_interval_percentiles, which also run the module. `test_spark_aggregates.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batch 113. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The kills' order showed no late streak of quick kills. The "after" run reran the 12 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The new file is `test_spark_aggregates_mutation_c.py`, not `_b`, because a lane B branch not yet on `main` (batches 790 to 798) already adds a `test_spark_aggregates_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_aggregates.py` | test_spark_aggregates (1 test deselected), test_spark_dataframe_decimals, test_spark_percentile_range, test_spark_percentile_distinct, test_spark_dataframe_interval_median, test_spark_interval_percentiles (+ test_spark_aggregates_mutation_c) | 70 of 322, targeted (68 + 2) | 58 / 12 | **82.9%** | 56/68 → 68/68 | 2/2 → 2/2 | 70 / 0 | **100%** | none |

No bugs were found in this module. Batch 800 found one in the same commit's DataFrame side (`F.percentile_approx` with a lit() percentage).

### What the survivors were, and the tests that now kill them

- **spark_aggregates.py**: all 12 were in `_constant`, which reads a constant percentage. The tests through SQL cells gave it only plain numbers, one sum, a cast, NULL and an array, so its other branches weren't checked.
  - A minus sign of NULL is NULL, and a minus sign of an array or a column isn't read (lines 121, 124).
  - An array is read only when each item is one constant: an array holding a column or another array isn't read, and NULL in an array stays (line 124).
  - `+`, `-`, `*` and `/` give their own answers (`0.25 * 3` is 0.75, `3 / 4` is 0.75), a division by 0 and NULL on either side give NULL, and a side that is a column or an array isn't read (lines 127 to 134).
  - The tests also check `check_percentages` directly: 0.0 and 1.0 pass, the first value out of range is the one named, NULL in an array and a column stop by name, the name as written is used, and a percentile_cont outside WITHIN GROUP or a percentile with no percentage is left.
  - → `test_spark_aggregates_mutation_c.py`.

### Left

None.
