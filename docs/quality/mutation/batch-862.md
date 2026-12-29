# Mutation testing, batch 862

A targeted re-score of `spark_windows.py` and `spark_compat.py`, aimed at the code merged this week. This batch takes every mutant on the lines that two commits last changed:
- cfdaa453d (#4041, WR-1050): an aggregate with a FILTER clause over a window, such as sum(x) FILTER (WHERE x > 1) OVER (...), is refused, as Spark stops on it ("Window aggregate function with filter predicate is not supported yet"). DuckDB ran it. In `spark_windows.py` this is `FILTERED_WINDOW`, `filtered_window` and its call in `check_windows`. In `spark_compat.py`, `F.expr` marks such an aggregate, `.alias(...)` keeps the mark, and `.over(w)` refuses a marked column (`expr`, `_alias_marked`, `_over`).
- 8690d9d63 (#4044, WR-934): `.over(w)` takes one aggregate or window function call, as in Spark. An aggregate inside other SQL, F.expr("sum(x) + 1").over(w) or (F.sum("x") + 1).over(w), is refused as MISSING_GROUP_BY, and SQL with no aggregate, F.expr("upper(g)").over(w), as UNSUPPORTED_EXPR_FOR_WINDOW. DuckDB stopped with a parser error. F.expr's own Spark SQL is checked, not its DuckDB rewrite, so DISTINCT inside a quantile is refused as spark.sql refuses it, and the engine's own wrapper around a single aggregate (count_if's cast to BIGINT) takes OVER inside it. This is `check_over`, `AGGREGATE_INSIDE`, `NOT_WINDOWED` and the `one_call` argument of `over_wrapped` in `spark_windows.py`, and `_expr`, `_IGNORING_NULLS` and `_over` in `spark_compat.py`.

The modules' earlier pages:
- `spark_windows.py`: batch 830 at **89.5%**, then **94.7%** (57 of 262, targeted), with 3 equivalent.
- `spark_compat.py`: batch 848 at **88.2%**, then **100%** (17 of 1,662, targeted).

The run was at `main` 7b1cdaca1 (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 30 of `spark_windows.py`'s 339 mutants (59 lines) and 20 of `spark_compat.py`'s 1,680 (34 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No test was deselected: none of the files below reads `docs/`, `examples/` or `app/`.

The test sets:
- `spark_windows.py`: test_spark_windows, test_spark_window_wrapped, test_spark_distinct_window, test_spark_dataframe_expr_median, test_spark_windows_mutation_b, _c and _d, test_spark_reversed_frames, test_spark_named_window_checks, test_spark_window_whole_partition, test_dataframe_window_frames, test_window_key_ansi_cast, and the commits' own files test_spark_window_filter and test_dataframe_window_calls.
- `spark_compat.py`: test_spark_compat, its _boundary, _cov3, _edges, _rescore, _mutation, _mutation_b, _mutation_c and _mutation_d files, test_spark_window_filter, test_dataframe_window_calls, test_spark_distinct_window, test_spark_window_wrapped, test_spark_dataframe_expr_median and test_dataframe_window_frames.

Two kills were checked by hand on a mutated copy: mutant 1303 of `spark_compat.py` (`check_over(read, spark=False)` to `spark=True` in `_over`) fails test_engine_wrapped_aggregates_are_not_called_spark_refusals for F.kurtosis, and mutant 228 of `spark_windows.py` (the shown text's dialect swapped in `check_over`) fails the new test_a_dataframe_column_is_shown_as_its_duckdb_sql. The kills' times showed no late streak of quick kills. The "after" run reran the 6 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against `spark_windows.py` as `ast.unparse` writes it. The new file is `test_spark_windows_mutation_e.py`, as `_b` to `_d` exist.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_windows.py` | the 14 files above (+ test_spark_windows_mutation_e) | 30 of 339, targeted (30 + 0) | 24 / 6 | **80.0%** | 24/30 → 27/30 | none | 27 / 3 | **90.0%** | 3 equivalent |
| `spark_compat.py` | the 15 files above | 20 of 1,680, targeted (20 + 0) | 20 / 0 | **100%** | 20/20 → 20/20 | none | 20 / 0 | **100%** | none |

`spark_windows.py` stays under 95% because its survivors are equivalent.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_windows.py**, `check_over`:
  - Line 284, `any(True for _ in top.find_all(exp.Anonymous))` to `any(False ...)`, and line 286, the last `return False` to `return True`. The tests gave no column whose only possible aggregate is a call sqlglot doesn't know, inside other SQL. mean(x) is one: sqlglot reads it as an unknown call. F.expr("mean(x) + 1").over(w) is left to DuckDB, which stops on it (Spark stops on it too). With the first mutant it is called "not an aggregate" (UNSUPPORTED_EXPR_FOR_WINDOW); with the second, OVER is put on mean(x) and the query answers.
  - Line 281, `column.sql("spark" if spark else "duckdb")` with the condition negated. A DataFrame column has no Spark SQL here, so its message shows its DuckDB SQL. The tests' columns wrote the same SQL in both dialects.
  - → `test_spark_windows_mutation_e.py`: F.expr("mean(x) + 1").over(w) doesn't answer and isn't called UNSUPPORTED_EXPR_FOR_WINDOW; F.expr("mean(x)").over(w) still answers; (F.col("my col") + 1).over(w) is refused with the name in double quotes, as DuckDB writes it, not in Spark's backticks.
- **spark_compat.py**: nothing survived.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_windows.py` | 286 | `check_over`'s last `return False` to `return None` | Equivalent: its only caller that reads the answer passes it to `over_wrapped` as `one_call`, which reads it only in `one_call or _ours(...)`, and None is false. |
| `spark_windows.py` | 280 | `return False` after `if not spark and isinstance(top, exp.Func)` to `return None`, and to `return True` | Equivalent: this line runs only when `spark` is False, and `_over`'s call with `spark=False` drops the answer. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
