# Mutation testing, batch 816

A targeted re-score of `spark_aggregates.py`, aimed at the code merged this week. The module gives Spark's aggregate results on DuckDB: empty arrays for `collect_list` and the like, `count` of several columns, `WITH ROLLUP` and `WITH CUBE`, the result types of percentiles, `grouping` and `count_if`, `max_by` and `min_by`, and the median, percentile and percentile_cont of an interval column. Batch 113 left it at **100%** (kinds all, 30 of 30). Lane B's batches 796 and 802 scored other lines of this week's code, on branches not yet on `main`: batch 796 took #3867's lines, and batch 802 took #3879's (WR-371) lines, at **82.9%** before and **100%** after (70 of 322, targeted).

This batch takes the mutants on the lines that two commits last changed:
- ce5a51febd (#3874, WR-189): F.expr's median, percentile and percentile_cont of an interval column give an interval. The new `_list_double_wrapper` finds the cast to DOUBLE that F.expr puts around a quantile (DuckDB 1.5's `list_transform(main.list_value(...), (lambda kf_cast: ...))[1]` and DuckDB 2's `(LIST_TRANSFORM([...], LAMBDA kf_cast : ...))[1]`), so the interval answer replaces the whole cast.
- 6a34b79f26 (#3845, WR-188): F.percentile in the DataFrame API. DuckDB's `quantile_cont(x, p)` from F.percentile is read as a percentile_cont with no WITHIN GROUP (`_whole_call`), and a list of percentages gives a list (`_is_list`, `_interval_quantile`).

No open fix on `main` touches these lines.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 48 of the module's 322 mutants, on 22 lines. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was batch 802's (test_spark_aggregates, test_spark_dataframe_decimals, test_spark_percentile_range, test_spark_percentile_distinct, test_spark_dataframe_interval_median, test_spark_interval_percentiles), with the files that came with #3845 (test_spark_dataframe_percentile) and #3874 (test_spark_dataframe_expr_median). `test_spark_aggregates.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 113 and 802. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The kills' order showed no late streak of quick kills. The "after" run reran the 10 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The new file is `test_spark_aggregates_mutation_d.py`, because lane B branches not yet on `main` already add `_b` (batch 796) and `_c` (batch 802).

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_aggregates.py` | batch 802's 6 files (1 test deselected), test_spark_dataframe_percentile, test_spark_dataframe_expr_median (+ test_spark_aggregates_mutation_d) | 48 of 322, targeted (48 + 0) | 38 / 10 | **79.2%** | 38/48 → 47/48 | none | 47 / 1 | **97.9%** | 1 equivalent |

No bugs were found in this module.

### What the survivors were, and the tests that now kill them

- **spark_aggregates.py**:
  - `_list_double_wrapper` giving `None` instead of the aggregate on each way out (lines 353, 356, 361), and `and` to `or` in its last check (line 359): the existing tests ran only whole casts, or the aggregate on its own. The new tests give it the whole cast (it gives the `[1]` back) and four near misses: another function in place of list_transform, a lambda not named kf_cast, no `[1]`, and the cast inside another call. Each gives the aggregate back.
  - `and` to `or` in its first three checks (lines 347, 350, 352): the mutants read an attribute of a node that isn't there. The new tests give it a median on its own, a median alone in a list, and a list in a select list; each gives the median back with no error.
  - `_is_list`'s `and` to `or` (line 80): `main.list_value(...)` and `[...]` are lists; another function, a column named list_value and nothing are not.
  - `_interval_quantile`'s `and` to `or` (line 447): a percentile_cont of an interval column of months and days mixed is refused with percentile_cont's own name.
  - → `test_spark_aggregates_mutation_d.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_aggregates.py` | 355 | `_list_double_wrapper`'s `isinstance(lam, exp.Lambda) and [names] == ["kf_cast"]` to `or` | Equivalent: whatever passes the mutant's check, `_inside_list_cast(bracket)` checks again for a lambda of kf_cast and gives the bracket back, not the aggregate, so the aggregate is given back as before. The only other change would be an error on a list_transform with no lambda, and sqlglot won't read one. |
