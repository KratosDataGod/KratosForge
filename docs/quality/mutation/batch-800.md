# Mutation testing, batch 800

A targeted re-score of four Spark modules, aimed at the code merged this week. Batches 800 and 802 take the mutants on the lines that three commits of this week last changed: #3876 (WR-368: an aggregate with DISTINCT used as a window stops by name, as Spark does; `spark_windows.check_distinct`, called from `check_windows` and from the DataFrame API's `.over()` in `spark_compat`), #3877 (WR-369: posexplode, posexplode_outer and explode_outer of a MAP give Spark's columns; `_outer_generator` in `spark_builtins_sql`, and `_entries`, `_generated_names` and the new paths of `_explode_map` and `_lateral_map` in `spark_complex`) and #3879 (WR-371: a percentile whose percentage is outside 0.0 to 1.0, NULL or read from a column stops by name; `check_percentages` in `spark_aggregates`, and the range check in `spark_compat.percentile_approx`). This batch takes `spark_compat.py`, `spark_windows.py`, `spark_builtins_sql.py` and `spark_complex.py`; batch 802 takes `spark_aggregates.py`.

The modules' earlier pages:
- `spark_compat.py`, the PySpark API on DuckDB: batch 8 left it at **94.0%**, and batch 240 at **87.3%**, then **95.3%** (kinds all, 150 of 1,428), with 7 equivalent.
- `spark_windows.py`, Spark's window functions and the windows Spark stops on: batch 113 at **100%** (kinds all, 45 of 45).
- `spark_builtins_sql.py`, the Spark SQL built-ins written as DuckDB SQL: batch 187, uncapped, at **77.5%**, then **93.1%** (kinds all, 879 of 879).
- `spark_complex.py`, Spark's arrays, maps and structs once a statement's tables are bound: batch 752 at **81.3%**, then **88.0%** (kinds all, 150 of 296), with 18 equivalent. Lane B's batches 790 and 792 scored the lines of last week's WR commits on a branch not yet on `main`.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only`, so no sample was drawn. Those lines hold 10 of `spark_compat.py`'s 1,610 mutants (10 lines), 5 of `spark_windows.py`'s 192 (17 lines), 8 of `spark_builtins_sql.py`'s 1,084 (16 lines) and 44 of `spark_complex.py`'s 590 (65 lines). The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The machine restarted after the first 8 of `spark_complex.py`'s 44 mutants had run, so the other 36 were run with `--only` and the two parts added up. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the 2 survivors of `spark_compat.py` with `--only`, with the new file added.

The test sets:
- `spark_compat.py`: batch 240's 29 files and this week's test_spark_distinct_window (#3876) and test_spark_percentile_range (#3879), with test_spark_windows.
- `spark_windows.py`: batch 113's test_spark_windows, with test_spark_window_wrapped and this week's test_spark_distinct_window (#3876).
- `spark_builtins_sql.py`: batch 187's 11 files, test_spark_builtins_sql_cov3, test_spark_builtins_sql_boundary and test_spark_builtins_sql_uncapped, and test_spark_posexplode_map (#3877) and test_databricks_map_size_explode (#3872). `test_spark_complex.py::test_docs_list_what_still_differs` and `test_spark_datetime.py::test_what_still_differs_is_listed_in_the_compatibility_docs` read `docs/`, so they were deselected, as in batch 187.
- `spark_complex.py`: batch 752's 11 files, the 10 files batch 790 added for last week's code, and test_spark_posexplode_map (#3877). `test_spark_complex.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 238, 531 and 752.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_compat.py` | batch 240's 29 files, test_spark_distinct_window, test_spark_percentile_range, test_spark_windows (+ test_spark_compat_mutation_b) | 10 of 1,610, targeted (8 + 2) | 8 / 2 | **80.0%** | 8/8 → 8/8 | 0/2 → 2/2 | 10 / 0 | **100%** | none |
| `spark_windows.py` | test_spark_windows, test_spark_window_wrapped, test_spark_distinct_window | 5 of 192, targeted (5 + 0) | 5 / 0 | **100%** | 5/5 → 5/5 | none | 5 / 0 | **100%** | none |
| `spark_builtins_sql.py` | batch 187's 11 files (2 tests deselected), test_spark_builtins_sql_cov3, test_spark_builtins_sql_boundary, test_spark_builtins_sql_uncapped, test_spark_posexplode_map, test_databricks_map_size_explode | 8 of 1,084, targeted (8 + 0) | 8 / 0 | **100%** | 8/8 → 8/8 | none | 8 / 0 | **100%** | none |
| `spark_complex.py` | batch 752's 11 files (1 test deselected), batch 790's 10 files, test_spark_posexplode_map | 44 of 590, targeted (44 + 0) | 41 / 3 | **93.2%** | 41/44 → 41/44 | none | 41 / 3 | **93.2%** | 3 equivalent |

`spark_complex.py` stays under 95% because its 3 survivors are equivalent, so no new test was written for it. The kills' order showed no late streak of quick kills.

One bug was found and written up, not fixed or pinned. `F.percentile_approx("n", F.lit(0.5))` stops with sqlglot's "Cannot convert CAST(0.5 AS "DOUBLE")" before any query runs, where Spark answers 2 for the values 1, 2 and 4, and `F.percentile("n", F.lit(0.5))` answers. WR-371's range check reads the lit() percentage, but the call is then written with the Column itself, which sqlglot can't turn into SQL. That part is older than WR-371, so it isn't a regression of this week's code. It was found while writing the tests for the range check.

### What the survivors were, and the tests that now kill them

- **spark_compat.py**:
  - Line 395, `0.0 <= p` to `0.0 < p` and `p <= 1.0` to `p < 1.0`: `F.percentile_approx` takes a percentage of exactly 0.0 or 1.0, alone, as the int 0, or in a list, and answers the smallest and largest value; just past either end it is still refused.
  - → `test_spark_compat_mutation_b.py`.
- **spark_windows.py**, **spark_builtins_sql.py**: no survivors, so no new tests were needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_complex.py` | 902 | `_explode_map`'s `node.meta.pop(_POS, False)` default to `True` | Equivalent: every node marked "explode" gets `_POS` first (a select list's explode or posexplode, and the `_outer` forms), so the default is never read. |
| `spark_complex.py` | 928 | `_lateral_map`'s `lateral.meta.pop(_POS, False)` default to `True` | Equivalent: `spark_complex_results` sets `_POS` on every `LATERAL VIEW` it marks, and only those reach `_lateral_map`. |
| `spark_complex.py` | 883 | `_entries`' `zip(..., strict=True)` to `False` | Equivalent: the fields are pos, key and value when three names are given and key and value otherwise, and both callers pass only two or three names (they check the count first), so the two lists are always the same length. |
