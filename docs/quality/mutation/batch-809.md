# Mutation testing, batch 809

A targeted re-score of the Local engine's percentile code merged on 2026-12-20. This batch takes the mutants on the lines that one commit last changed:
- ce13a84e6 (#4035, WR-199): percentile and percentile_approx of an empty array of percentages, array(), give NULL as Spark does, as aggregates and over a window. DuckDB's quantile gave an empty array. In SQL, `spark_aggregates._no_percentages` gives the call FILTER (WHERE FALSE). In the DataFrame API, `spark_compat.percentile` and `percentile_approx` write the same FILTER.

The earlier pages are batches 113, 176, 791, 793, 796, 800, 801, 802, 814 and 816 for `spark_aggregates.py`, and 7, 8, 83, 157, 237, 240, 651, 800, 801, 814 and 848 for `spark_compat.py`. None of them ran these lines, which came later.

The run was at `main` c3804c5af (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 5 of `spark_aggregates.py`'s 339 mutants (19 lines) and 9 of `spark_compat.py`'s 1680 (4 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set, the same for both modules, was test_spark_percentile_empty (#4035), the other percentile files (test_spark_percentile_decimal, _distinct, _frequency, _literals, _names, _range, test_spark_dataframe_percentile, test_spark_interval_percentiles), test_spark_aggregates and test_spark_query_corpus. One test was deselected: `test_spark_aggregates.py::test_docs_list_what_still_differs` reads `docs/`, which isn't in the copy of `sidecar/` the tool runs in. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_aggregates.py` | the 11 files above | 5 of 339, targeted (5 + 0) | 5 / 0 | **100%** | 5/5 | none | 5 / 0 | **100%** | none |
| `spark_compat.py` | the 11 files above | 9 of 1680, targeted (9 + 0) | 9 / 0 | **100%** | 9/9 | none | 9 / 0 | **100%** | none |

No survivors, so no new test. No bugs were found.
