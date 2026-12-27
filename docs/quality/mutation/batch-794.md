# Mutation testing, batch 794

A targeted batch: it mutates only the lines of `sql.py` and `sql_dialects.py` that this week's Databricks and Spark SQL commits last changed on `main`. Of those commits (#3848, #3853, #3856, #3859, #3864, #3867 and #3872, WR-354 to WR-367), two changed these modules:
- #3859 (6dc7b38c07, WR-363/364): zip_with, map_filter, transform_values, transform_keys and array_sort's comparator put the lambda's nodes in, not their text, so an index in the lambda keeps its mark; one count of nesting covers these rewrites and aggregate, refused past the most (TOO_DEEP). In `sql_dialects.py`, a Spark call whose name starts with a digit (`0.0rrayeee('d')`) is refused by name, as a final parse error.
- #3864 (7ed22afcad, WR-365): the count is in half levels, and zip_with and array_sort's comparator count one and a half.

The modules were last scored as a whole:
- `sql.py`, the Spark SQL translation to DuckDB: batch 7 at **72.0%** before and **96.0%** after (150 of 894), batch 157 (boundary only, 17 of 17), and batch 176 at **77.7%** before and **94.4%** after (kinds all, uncapped, 1,513 of 1,513). Thirty commits changed it since batch 176's `main` (293fb38da), the last two #3864 and 1323cf42d9 (#3833).
- `sql_dialects.py`, the SQL dialects and the safe parse: batch 3, batch 9, batch 161, and batch 618 at **36.6%** before and **98.8%** after (kinds all, 82 of 82), with 1 equivalent mutant. Three commits changed it since batch 618's `main` (c9c099163), the last #3859.

No open fix on `main` touches these lines.

The run was at `main` a4096fea8 (2026-12-11), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so the plan held every mutant, and `--only` gave the mutants on the seven commits' lines (found with `git blame` at HEAD): 22 of 2,269 in `sql.py` (37 lines) and 5 of 138 in `sql_dialects.py` (6 lines). That is fewer than 150, so nothing was sampled. DuckDB was 1.5.6. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test sets were the earlier batches' sets, plus the nine test files the seven commits added (test_databricks_array_index_bounds, test_databricks_index_offset, test_databricks_reverse_lambda, test_databricks_lambda_result_index, test_databricks_aggregate_accumulator_type, test_databricks_lambda_struct_name, test_databricks_struct_field_index, test_spark_percentile_distinct and test_databricks_map_size_explode; "the WR files" below):
- `sql.py`: batch 176's 50 files, its after file test_sql_uncapped, test_sql_mutation2 and the WR files. Batch 176's four tests that read `docs/` were deselected, and one more: `test_spark_date_values.py::test_each_refusal_of_dates_is_still_needed_and_listed`, which now reads `docs/sql-compatibility.md`.
- `sql_dialects.py`: batch 618's after set (test_parse_errors_plain, test_safe_parse_readers, test_snowflake_sql_variadic, test_sql_editor, test_sql_dialects_cov4, test_deep_nesting, test_sql_nul_guard, test_snowflake_databricks_sql_fuzz, test_sql_literal_nul_fuzz, test_spark_sql_fuzz and test_sql_dialects_mutation_b) and the WR files. None of them reads `docs/`, `examples/` or `app/`.

Many `sql.py` kills came late in their runs (about 118 s, near the survivor's 124 s), as the WR files run last. Mutants 378, 1770 and 2218 were run again by hand: each fails 6 tests in test_databricks_struct_field_index, test_databricks_lambda_struct_name and test_databricks_aggregate_accumulator_type. The survivor in `sql_dialects.py` was run again with `--only` and the new file for the "after" figure. The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, and fails on the mutant it was written for.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql.py` | batch 176's 50 files (5 tests deselected), test_sql_uncapped, test_sql_mutation2, the WR files | 22 of 2,269, on the commits' lines (21 + 1) | 21 / 1 | **95.5%** | 20/21 → 20/21 | 1/1 → 1/1 | 21 / 1 | **95.5%** | 1 equivalent |
| `sql_dialects.py` | batch 618's 11 files, the WR files (+ test_sql_dialects_mutation_c) | 5 of 138, on the commits' lines (5 + 0) | 4 / 1 | **80.0%** | 4/5 → 5/5 | none | 5 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **sql_dialects.py**:
  - A Spark call whose name starts with a digit is refused, and the refusal is final, so `sql.parse` doesn't read the query again as DuckDB SQL (line 221, `final = True` to `False`). DuckDB's reader takes `SELECT 1.2.3(1)`, so without the mark that query was handed to DuckDB, which stopped on it with its own parser error. The test checks the refusal names `3` as no function's name.
  - → `test_sql_dialects_mutation_c.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql.py` | 981 | `_deeper`'s `max(..., default=0)` to `default=1` | Equivalent: the default is used only when every node given is `None`. Each caller passes at least one node (the lambda, or aggregate's start), and `find_all` yields the node itself, so `max` always has a value. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
