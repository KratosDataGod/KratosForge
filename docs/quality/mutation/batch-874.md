# Mutation testing, batch 874

A targeted re-score of three Spark modules, aimed at the code merged this week. This batch takes every mutant on the lines that one commit last changed: 9035fd922 (#4067, WR-1060), skewness, kurtosis, corr and array_agg over a window and in groups, as Spark gives them. This engine writes Spark's skewness and kurtosis as a CASE over several DuckDB aggregates, and DuckDB takes OVER and FILTER only on an aggregate call, so `skewness(x) OVER (...)` stopped with a parser error.
- In `spark_builtins_sql.py`, corr is written as Spark's (NULL for fewer than two pairs or no spread, where DuckDB gives NaN), and `_aggregates_take_window` puts the window or FILTER on each aggregate inside such a CASE. A window is named once in the SELECT's WINDOW clause, as kf_wN (`_named_window`), and each aggregate reads it by name; a FILTER collects the rows it keeps once, as LIST(...) FILTER (...), which a subquery unnests for the CASE's aggregates (`_filtered_once`). So the SQL grows linearly with nesting. `_ancestors` keeps an aggregate inside another out of the list.
- In `spark_windows.py`, `is_aggregate` reads a call as an aggregate when sqlglot does, or when it is a call sqlglot doesn't know that DuckDB names an aggregate (KURTOSIS_POP), and `over_each` puts OVER on each aggregate call in a column's text.
- In `spark_compat.py`, F.skewness, F.kurtosis and F.corr are marked (`_each_over`) so that `.over(w)` uses `over_each`, F.array_agg is F.collect_list, and `install` adds the three new functions.

The modules' earlier pages:
- `spark_builtins_sql.py`: batch 866, the latest, at **62.5%**, then **100%** (8 of 1,132, targeted); batch 848 at **87.5%**, then **97.5%** (40 of 1,124, targeted), with 1 equivalent.
- `spark_windows.py`: batch 862, the latest, at **80.0%**, then **90.0%** (30 of 339, targeted), with 3 equivalent.
- `spark_compat.py`: batch 862, the latest, at **100%** (20 of 1,680, targeted).

The run was at `main` 80b411099 (2026-12-21), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 49 of `spark_builtins_sql.py`'s 1,181 mutants (106 lines), 12 of `spark_windows.py`'s 351 (16 lines) and 7 of `spark_compat.py`'s 1,686 (25 lines). All are point mutants; the lines hold no boundary mutant. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

All three modules ran the same 35 files, found with grep for the functions the commit changed: the commit's own test_spark_moment_aggregates_window; test_spark_aggregates, test_spark_api_parity, test_spark_function_names and test_dataframe_window_calls; test_spark_builtins_sql with its _mutation, _mutation_b, _edges, _boundary, _cov2, _cov3 and _uncapped files; test_spark_compat with its _boundary, _cov3, _edges, _rescore, _mutation, _mutation_b, _mutation_c and _mutation_d files; test_spark_windows with its _mutation_b, _mutation_c and _mutation_d files; and batch 862's window files test_spark_window_wrapped, test_spark_distinct_window, test_spark_dataframe_expr_median, test_spark_reversed_frames, test_spark_named_window_checks, test_spark_window_whole_partition, test_dataframe_window_frames, test_window_key_ansi_cast and test_spark_window_filter. One test of test_spark_aggregates reads `docs/sql-compatibility.md` and was deselected: test_docs_list_what_still_differs.

One kill was checked by hand on a mutated copy: mutant 542 of `spark_compat.py` (the `_fd_each_over` condition in `_over` negated) fails test_dataframe_over_a_window for F.kurtosis and F.corr. The kills came in at a steady rate, with no late streak of quick kills. The "after" run reran the 14 survivors with `--only`, with the new files added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against `spark_builtins_sql.py` and `spark_windows.py` as `ast.unparse` writes them. The new files are `test_spark_builtins_sql_mutation_d.py`, as `_b` exists and `_c` is taken by batch 866, and `test_spark_windows_mutation_f.py`, as `_b` to `_d` exist and `_e` is taken by batch 862.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_builtins_sql.py` | the 35 files above (+ test_spark_builtins_sql_mutation_d) | 49 of 1,181, targeted (49 + 0) | 36 / 13 | **73.5%** | 36/49 → 42/49 | none | 42 / 7 | **85.7%** | 7 equivalent |
| `spark_windows.py` | the same (+ test_spark_windows_mutation_f) | 12 of 351, targeted (12 + 0) | 11 / 1 | **91.7%** | 11/12 → 12/12 | none | 12 / 0 | **100%** | none |
| `spark_compat.py` | the same | 7 of 1,686, targeted (7 + 0) | 7 / 0 | **100%** | 7/7 → 7/7 | none | 7 / 0 | **100%** | none |

`spark_builtins_sql.py` stays under 95% because its survivors are equivalent.

Three gaps were found, now WR-1153 (Local engine), each a stop with a DuckDB error where Spark answers, not a wrong answer (see below).

### What the survivors were, and the tests that now kill them

- **spark_builtins_sql.py**:
  - `_ancestors`, line 2437: the loop's condition negated, `node is not stop` to `is`, and `node.parent is not None` to `is None`. Each gives no ancestors, so an aggregate inside another counts as one of the CASE's own. The tests had no aggregate inside skewness's argument. A scalar subquery has one: in `skewness(x + (SELECT max(y) FROM ...)) FILTER (WHERE id > 1)`, the mutants read max(y) from the collected rows too, and DuckDB stops (column y not found). Spark gives 0.3818.
  - `_aggregates_take_window`, line 2358, `not chain or not calls` to `and`: a rewrite with no aggregate inside takes the window. `cot(x) OVER (PARTITION BY 1)` and `nanvl(x, 0D) OVER (...)` then answer with each row's own value; Spark stops (neither is an aggregate), and so does this engine.
  - `_named_window`, line 2416, `not spec and alias is not None` to `or`, and `is not None` to `is None`: `OVER ()` stops with a Python error, and `OVER (w ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)` with a named w loses its frame. The tests named a window only with nothing added, and never wrote an empty one.
  - → `test_spark_builtins_sql_mutation_d.py`, in Spark SQL and Databricks SQL: skewness with a scalar subquery under a FILTER (0.3818) and over a window; cot and nanvl with OVER don't answer; skewness over `()` (0.8165 on each row), over w with a frame added (NULL, NULL, 0.0, 0.0), and kurtosis over w with an ORDER BY added.
- **spark_windows.py**, line 426, `isinstance(node, exp.Anonymous) and name in aggregates` to `or`: every call sqlglot doesn't know counts as an aggregate. bitmap_construct_agg is written as BITSTRING_AGG inside a CAST, a LIST_TRANSFORM and other calls sqlglot doesn't know, and with the mutant OVER goes on the CAST, not on BITSTRING_AGG: DuckDB stops with a parser error. No test put bitmap_construct_agg over a window.
  - → `test_spark_windows_mutation_f.py`: `bitmap_count(bitmap_construct_agg(i) OVER (PARTITION BY g))` gives 2, 2 and 1, as in Spark.
- **spark_compat.py**: nothing survived.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_builtins_sql.py` | 2363 | the named-window branch's condition negated | Equivalent: `_named_window` is still called, and names the window, before the condition is read, so the mutant goes on to the general branch with the window already named. That branch copies OVER kf_w0 onto each aggregate, which writes the same SQL (checked on 81 Spark queries, 67 of them with OVER, the named, framed and empty windows above among them). |
| `spark_builtins_sql.py` | 2417, 2431 | `_named_window`'s `return True` to `return None` or `False` (four mutants) | Equivalent, the same way: the window is named (or already was, OVER w) before it returns, and the general branch writes the same SQL (the same 81 queries). |
| `spark_builtins_sql.py` | 2420 | `return False` (no SELECT around the window) to `return None` or `True` | Equivalent: no statement reaches it. `spark.sql`, `F.expr`, `selectExpr` and `withColumn` each read a window inside a SELECT, and the engine's own `F.expr` wrapper is one. |

These are new lines, so no earlier batch's reason is reused or withdrawn.

### The gaps

Each stops the cell with a DuckDB error where Spark 3.5 answers. None is fixed here, and no test pins any of them.

- A window written inside `F.expr`, `selectExpr` or `withColumn(..., F.expr(...))` around skewness, kurtosis or corr, such as `F.expr("skewness(x) OVER (PARTITION BY g)")`, stops with "window kf_w0 does not exist". `_named_window` names the window in the engine's own SELECT around the one expression, and that WINDOW clause is lost when the expression is taken out of it. The same window in `spark.sql`, and `F.skewness("x").over(w)`, answer.
- `F.expr("skewness(x)").over(w)`, and the same for kurtosis and corr, stop with a parser error at OVER. Only F.skewness, F.kurtosis and F.corr are marked to put OVER on each aggregate inside the CASE.
- `bitmap_construct_agg(i) FILTER (WHERE i > 1)` stops with "bitstring_agg requires a constant min and max argument": `_filtered_once` reads every argument from the collected rows, the constant bounds of BITSTRING_AGG(i, 0, 32767) too. Spark gives the bitmap.
