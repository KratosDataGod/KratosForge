# Mutation testing, batch 805

A targeted re-score of the Warehouse engine's T-SQL code merged on 2026-12-20. This batch takes the mutants on the lines that two commits last changed:
- 3e1833d3d (#4030, WR-794): Msg 174, 189 and 10759 print Level 15, as Microsoft Learn's list of errors gives them (`localdata/tsql_errors.py`'s `_NUMBERS`).
- 34470a9eb (#4032, WR-799): datetime2(7) and datetimeoffset(7) are run as DuckDB's TIMESTAMP, which holds 0001 to 9999, so DATEADD past 9999-12-31 on one is Msg 517 (`localdata/tsql_types._microseconds`).

The earlier pages are batch 267 for `tsql_errors.py` and batch 86 for `tsql_types.py`. Neither ran these lines, which came later.

The run was at `main` c3804c5af (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 6 of `tsql_errors.py`'s 232 mutants (5 lines) and 5 of `tsql_types.py`'s 288 (12 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set, the same for both modules, was the files #4030 and #4032 came with or changed (test_tsql_error_levels_wr794, test_tsql_argument_counts, test_tsql_rules_differential, test_tsql_silent_sweep_wr717, test_tsql_window_and_aggregate_errors, test_tsql_datetime2_7_range_wr799), the other files that import `tsql_errors` or `tsql_types` (test_localdata_tsql_errors_mutation, test_tsql_arithmetic_errors, test_tsql_error_numbers, test_tsql_errors, test_tsql_errors_cov8, test_tsql_errors_deep_nesting_wr738, test_int_multiply_widening), test_tsql_dateadd_datetime2_7_wr798 and test_tsql_dates. No test was deselected. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivor with `--only`, with the new file added.

The new test passes on DuckDB 1.5.6, 2.0.0 and 2.0.1, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. It was also run by hand against its mutant, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/tsql_errors.py` | the 15 files above | 6 of 232, targeted (6 + 0) | 6 / 0 | **100%** | 6/6 | none | 6 / 0 | **100%** | none |
| `localdata/tsql_types.py` | the 15 files above (+ test_tsql_datetime2_range_mutation) | 5 of 288, targeted (5 + 0) | 4 / 1 | **80.0%** | 4/5 → 5/5 | none | 5 / 0 | **100%** | none |

No bugs were found.

### What the survivor was, and the test that now kills it

- `tsql_types.py` line 371, `kind.this in (T.DATETIME2, T.TIMESTAMPTZ) and _size(kind) == 7` to `or`: every test of the change used a datetime2 or datetimeoffset. With `or`, any type written with a 7 lost it as well, so decimal(7), which is decimal(7,0) in T-SQL, became DuckDB's default DECIMAL(18,3). CAST(1.5 AS DECIMAL(7)) gave 1.500 where T-SQL rounds to 2, and CAST(12.345 AS NUMERIC(7)) gave 12.345 where T-SQL gives 12. The new test checks both.
  - → `test_tsql_datetime2_range_mutation.py`.
