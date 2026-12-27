# Mutation testing, batch 801

A targeted re-score of the Local engine's Spark SQL code merged since 2026-12-14. This batch takes the mutants on the lines that two commits last changed:
- 2c0bd7c47 (#3967, WR-931): a DOUBLE past FLOAT's range cast to FLOAT is Infinity, as Java's d2f gives in Spark (`sql.py`'s `spark_double_cast`, `_float_from_double` and `_past_float`, and the DataFrame cast in `spark_compat.py`).
- 299d6a0d4 (#3945, WR-930): a user's coalesce(count_if(...), 7) counts 0 for no rows. `spark_aggregates._counted` leaves only a COALESCE whose one fallback is the number 0, which gives the same answer (`_zero_only`).

The earlier pages are batches 7, 9, 157, 176, 531, 793, 794 and 828 for `sql.py`; 7, 8, 83, 157, 237, 240, 651, 800 and 814 for `spark_compat.py`; and 113, 176, 791, 793, 796, 800, 802, 814 and 816 for `spark_aggregates.py`. None of them ran these lines, which came later. Batch 793 found the bug WR-930 fixed.

The run was at `main` eebb71bfb (2026-12-17), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 22 of `sql.py`'s 2459 mutants (26 lines), 5 of `spark_compat.py`'s 1662 (3 lines) and 11 of `spark_aggregates.py`'s 334 (10 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test sets:
- `sql.py`: test_spark_float_literal_range (#3967), test_sql_uncapped and test_spark_query_corpus.
- `spark_compat.py`: test_spark_float_literal_range and the spark_compat files (test_spark_compat, _boundary, _cov3, _edges, _mutation, _mutation_c, _rescore).
- `spark_aggregates.py`: test_count_if_users_coalesce (#3945), test_spark_aggregates_mutation_e and batch 816's set (test_spark_aggregates, test_spark_dataframe_decimals, test_spark_dataframe_interval_median, test_spark_interval_percentiles, test_spark_percentile_distinct, test_spark_percentile_range, test_spark_query_corpus). One test was deselected: `test_spark_aggregates.py::test_docs_list_what_still_differs` reads `docs/`, which isn't in the copy of `sidecar/` the tool runs in.

Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivors with `--only`, with the new file added.

The new test passes on DuckDB 1.5.6 and 2.0.0, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. It was also run by hand against its mutants, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_aggregates.py` | the 9 files above (+ test_count_if_coalesce_mutation) | 11 of 334, targeted (11 + 0) | 7 / 4 | **63.6%** | 7/11 → 11/11 | none | 11 / 0 | **100%** | none |
| `sql.py` | the 3 files above | 22 of 2459, targeted (21 + 1) | 18 / 4 | **81.8%** | 17/21 | 1/1 | 18 / 4 | **81.8%** | 4 equivalent |
| `spark_compat.py` | the 8 files above | 5 of 1662, targeted (5 + 0) | 5 / 0 | **100%** | 5/5 | none | 5 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the test that now kills them

- `spark_aggregates.py` lines 58 and 70, `_counted`'s check that the count is the COALESCE's first value (`is` to `is not`) and `_zero_only` (its `return` dropped, `len(rest) == 1` to `!=`, and `1` to `0`): each makes the user's coalesce(count_if(x), 0) get a second COALESCE(..., 0) around the count. That gives the same answer, which is why no test saw it. The new test runs `spark_aggregate_results` on the statement and counts the COALESCEs: one for coalesce(count_if(x), 0) and coalesce(regr_count(x, x), 0), and one more than written for a fallback of 7, of 0 then 7, of the text '0', for a count that isn't the first value, and for a count with no COALESCE.
  - → `test_count_if_coalesce_mutation.py`.

### Left

- `sql.py` line 2130, `spark_double_cast`'s `float_from_double=False` default to `True`: equivalent. The one call that leaves it out (`_timestamp_seconds_template`) puts it in the arm for `typeof(kf_cast) = 'VARCHAR'`, and the flag changes only the CASE's ELSE arm, which runs for a value that isn't text.
- `sql.py` lines 2483 and 2487, `_past_float`'s `return False` to `return None` (twice): equivalent. Its one caller reads it with `and`.
- `sql.py` line 2487, the `return False` for a number literal Python can't read changed to `True`: equivalent. Every number literal sqlglot reads in Spark SQL is one `float()` reads (1.5D and 1e40 checked; 0x1p3 and 1_000 written bare are column names to sqlglot), so the `except` isn't reached.
