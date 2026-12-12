# Mutation testing, batch 796

A targeted batch: it mutates only the lines of four modules that this week's Databricks and Spark SQL commits last changed on `main`. Those are #3848 (8c925ab811, WR-354/355/357/360), #3853 (171a014696, WR-361), #3856 (adce20ef91, WR-362), #3859 (6dc7b38c07, WR-363/364), #3864 (7ed22afcad, WR-365), #3867 (0ce214dcc8, WR-366) and #3872 (5e7789618d, WR-367). In these modules they changed:
- `spark_aggregates.py`, Spark's median, percentile and percentile_cont: median(DISTINCT x) and percentile(DISTINCT x, p) cast each value inside the DISTINCT, and the interval percentile reads through DISTINCT and through Databricks' VARIANT stop (#3867).
- `spark_builtins_sql.py`, the Spark built-ins written as DuckDB SQL: map_zip_with puts the lambda's body in as a node and counts its nesting depth (#3859).
- `databricks_builtins_sql.py`, Databricks SQL on this PC: the VARIANT stop on median and percentile looks inside DISTINCT, and its stop is marked so the interval rewrite reads through it (#3867).
- `engines/local_sql.py`, the local SQL engines: Databricks cells get the array index read from 0 (#3848) and the map forms of size, cardinality and explode (#3872).

The modules were last scored as a whole:
- `spark_aggregates.py`: batch 113 at **100%** (kinds all, 30 of 30). It has grown since, through nine commits (the last ce5a51febd, #3874), to 252 mutants.
- `spark_builtins_sql.py`: batch 8 at **75.3%** before and **93.3%** after, and batch 187 at **77.5%** before and **93.1%** after (kinds all, uncapped, 879 of 879). Twenty commits changed it since batch 187's `main` (bdf2c1775), the last 9149236953 (#3873).
- `databricks_builtins_sql.py`: batch 18, batch 166, and batch 577 at **78.0%** before and **96.0%** after (kinds all, 150 of 937), with 6 equivalent mutants. Twenty commits changed it since batch 577's `main` (26c78c04d).
- `engines/local_sql.py`: batch 7 at **94.7%**, batch 158 (boundary), batch 241 at **95.3%**, and batch 652 at **88.7%** before and **96.7%** after (kinds all, 150 of 348), with 5 equivalent mutants. Six commits changed it since batch 652's `main` (aa25ca38e).

No open fix on `main` touches these lines.

The run was at `main` a4096fea8 (2026-12-11), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so the plan held every mutant, and `--only` gave the mutants on the seven commits' lines (found with `git blame` at HEAD): 12 of 252 in `spark_aggregates.py` (17 lines), 5 of 1,078 in `spark_builtins_sql.py` (9 lines), 6 of 1,404 in `databricks_builtins_sql.py` (11 lines) and 2 of 358 in `engines/local_sql.py` (5 lines). That is fewer than 150 in each, so nothing was sampled. DuckDB was 1.5.6. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

Each set was the earlier batches' set, plus the nine test files the seven commits added (test_databricks_array_index_bounds, test_databricks_index_offset, test_databricks_reverse_lambda, test_databricks_lambda_result_index, test_databricks_aggregate_accumulator_type, test_databricks_lambda_struct_name, test_databricks_struct_field_index, test_spark_percentile_distinct and test_databricks_map_size_explode; "the WR files" below):
- `spark_aggregates.py`: batch 113's test_spark_aggregates and test_spark_dataframe_decimals, and the WR files. `test_spark_aggregates.py::test_docs_list_what_still_differs` reads `docs/` and was deselected, as in batch 113.
- `spark_builtins_sql.py`: batch 187's eleven files (test_spark_builtins_sql, test_spark_builtins_sql_mutation, test_spark_builtins_sql_edges, test_spark_builtins_sql_cov2, test_spark_session_functions, test_spark_string_edges, test_spark_text_arg_nesting, test_spark_format_string, test_spark_hash_refused, test_spark_complex, test_spark_datetime), test_spark_builtins_sql_uncapped and the WR files. As in batch 187, `test_spark_complex.py::test_docs_list_what_still_differs` and `test_spark_datetime.py::test_what_still_differs_is_listed_in_the_compatibility_docs` read `docs/` and were deselected.
- `databricks_builtins_sql.py`: batch 577's 22 files, test_databricks_builtins_sql_mutation_b and the WR files, with batch 577's seven tests that read `docs/` deselected.
- `engines/local_sql.py`: batch 652's 19 files (with test_engines_local_sql_mutation_b) and the WR files, with batch 652's three tests in test_databricks_coverage that read `docs/` deselected.

The kills in `databricks_builtins_sql.py` came late in each run (about 200 s, near a survivor's 215 to 230 s), as the WR files run last; mutants 721 and 1126 were run again by hand and each fails `test_spark_percentile_distinct.py`, and 1253 stops `median(DISTINCT i)` of an interval. `spark_builtins_sql.py` mutant 905 fails 6 tests in test_databricks_struct_field_index. The two survivors in `spark_aggregates.py` were run again with `--only` and the new file for the "after" figure. The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, and fail on the mutants they were written for.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_aggregates.py` | test_spark_aggregates (1 test deselected), test_spark_dataframe_decimals, the WR files (+ test_spark_aggregates_mutation_b) | 12 of 252, on the commits' lines (12 + 0) | 10 / 2 | **83.3%** | 10/12 → 12/12 | none | 12 / 0 | **100%** | none |
| `spark_builtins_sql.py` | batch 187's 11 files (2 tests deselected), test_spark_builtins_sql_uncapped, the WR files | 5 of 1,078, on the commits' lines (5 + 0) | 5 / 0 | **100%** | 5/5 → 5/5 | none | 5 / 0 | **100%** | none |
| `databricks_builtins_sql.py` | batch 577's 22 files (7 tests deselected), test_databricks_builtins_sql_mutation_b, the WR files | 6 of 1,404, on the commits' lines (6 + 0) | 4 / 2 | **66.7%** | 4/6 → 4/6 | none | 4 / 2 | **66.7%** | 2 equivalent |
| `engines/local_sql.py` | batch 652's 19 files (3 tests deselected), the WR files | 2 of 358, on the commits' lines (2 + 0) | 2 / 0 | **100%** | 2/2 → 2/2 | none | 2 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_aggregates.py**:
  - The interval percentile finds the interval inside a call with one argument after its first: `median(coalesce(i, i))`, `percentile(coalesce(i, i), 0.5)` and `percentile_cont(0.5) WITHIN GROUP (ORDER BY coalesce(i, i))` give Spark's 2 days for 1 and 3 days (line 198, `and` to `or`, which took `coalesce`'s second argument for the value inside a DISTINCT).
  - It finds the interval inside a CASE with no ELSE: `median(CASE WHEN n > 1 THEN i END)` and the same percentile give 4 days for 3 and 5 days (line 213, `and` to `or`, which took the CASE's missing ELSE for the value inside a VARIANT stop).
  - Both on Spark and Databricks cells. → `test_spark_aggregates_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `databricks_builtins_sql.py` | 942 | `inner is not None and _maybe_variant(inner)` to `or` | Equivalent: every non-NULL value of a median or percentile then gets the VARIANT stop, a CASE on `typeof`, which DuckDB knows when it plans the query, so a value that isn't a VARIANT passes through unchanged. Numbers, decimals, intervals, literals, sub-queries, windows, HAVING, FILTER and DISTINCT gave the same rows. Only the SQL's form changes. |
| `databricks_builtins_sql.py` | 944 | the median stop's `VARIANT_STOP` mark `True` to `False` | Equivalent: without the mark the interval rewrite reads the stop's CASE itself, which sqlglot types as the interval of its ELSE, so it still finds the interval. median, median(DISTINCT), percentile of a list, FILTER, a table alias and `i * 2` gave the same intervals. The other stop's mark (line 1006, for `median(DISTINCT i)`) is needed, and its mutant is killed. |

These are new lines, so no earlier batch's reason is reused or withdrawn.

Main changed `spark_aggregates.py` (#3879, WR-371) and `spark_builtins_sql.py` (#3877, WR-369) after this run, and this batch scores only the lines from the WR-354..367 commits. The new tests also pass on main 56edebf67.
