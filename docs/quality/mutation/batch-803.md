# Mutation testing, batch 803

A targeted re-score of the Warehouse engine's T-SQL code merged since 2026-12-14. This batch takes the mutants on the lines that three commits last changed:
- 98469513c3 (#3964, WR-744): date parts and the current time give Fabric's answer locally. `localdata/tsql_clock.py` is new (GETDATE(), SYSDATETIME() and the rest as their T-SQL types, and YEAR, MONTH and DAY of a time), and `localdata/tsql_parts.py` gained DATETIMEFROMPARTS.
- 7f663a48fe (#3974, WR-746): grouping and totals give Fabric's answer locally. `localdata/engine.py`'s streaming catch now gives SQL Server's words for DuckDB's error when it comes out as pyarrow's OSError, and `localdata/tsql_grouping.py` is new.
- 4356dfe09c (#3968, WR-798): DATEADD of a datetime2(7) value works on DuckDB 2.0.1. The WR-719 overflow check reads the value as a TIMESTAMP (`localdata/tsql.py`, `_date_add_in_range`).

`tsql_grouping.py`'s 19 changed lines give no mutant (calls and docstrings), so it isn't in the table.

The earlier pages are batches 2, 3, 5, 152 and 515 for `localdata/engine.py`, and batches 3, 155, 223 and 328 for `localdata/tsql.py`. None of them ran these lines, which came later. `tsql_clock.py` is new, and `tsql_parts.py` has no earlier page.

The run was at `main` eebb71bfb (2026-12-17), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 2 of `tsql.py`'s 3412 mutants (3 lines), all 28 of `tsql_clock.py`'s (82 lines), 21 of `tsql_parts.py`'s 120 (35 lines) and 5 of `engine.py`'s 1352 (11 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set, the same for all four modules, was test_tsql_clock (#3964), test_tsql_grouping_values and test_tsql_window_values (#3974), test_tsql_dateadd_datetime2_7_wr798 (#3968), test_tsql_dates, test_tsql_date_bucket, test_tsql_datename_parts, test_tsql_datetimeoffset, test_tsql_datetimeoffset_linear_wr241 and the localdata engine files (test_localdata_engine_cov3, _cov4, _mutation, _mutation_b, _refused_write, _rescore). No test was deselected. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivors with `--only`, with the new file added.

The new test passes on DuckDB 1.5.6 and 2.0.0, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. It was also run by hand against its mutant, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/tsql_clock.py` | the 15 files above (+ test_tsql_clock_mutation) | 28 of 28, targeted (28 + 0) | 26 / 2 | **92.9%** | 26/28 → 27/28 | none | 27 / 1 | **96.4%** | 1 equivalent |
| `localdata/tsql_parts.py` | the 15 files above | 21 of 120, targeted (21 + 0) | 20 / 1 | **95.2%** | 20/21 | none | 20 / 1 | **95.2%** | 1 equivalent |
| `localdata/engine.py` | the 15 files above | 5 of 1352, targeted (5 + 0) | 3 / 2 | **60.0%** | 3/5 | none | 3 / 2 | **60.0%** | 2 equivalent |
| `localdata/tsql.py` | the 15 files above | 2 of 3412, targeted (2 + 0) | 0 / 2 | **0%** | 0/2 | none | 0 / 2 | **0%** | 2 equivalent on DuckDB 1.5.6 and 2.0.0 |

No bugs were found.

### What the survivor was, and the test that now kills it

- `tsql_clock.py` line 53, `isinstance(node.parent, exp.Select) and node.arg_key == "expressions"` to `or`: no test read the clock inside another function. The clock gets its own name (`AS GETDATE`) only where it is a SELECT's own value. With `or`, a GETDATE() inside COALESCE or ISNULL got the alias too, and the statement didn't parse ("syntax error at or near AS"). The new test runs CAST(COALESCE(NULL, GETDATE()) AS DATE), YEAR(COALESCE(NULL, SYSDATETIME())) and ISNULL(NULL, GETUTCDATE()). The clock's value changes, so it reads the column's name and the value's shape, not the time.
  - → `test_tsql_clock_mutation.py`.

### Left

- `tsql_clock.py` line 69, `_is_time`'s `return False` to `return None`: equivalent. Its only caller reads it with `not`.
- `tsql_parts.py` line 125, the `raise` for a DATETIMEFROMPARTS with fewer than seven values removed: equivalent. `rewrite` calls `_datetime` only when the call has its seventh value (`milli`), so the raise can't be reached. A query with six values is refused earlier, by `tsql_arity`, in Msg 174's words.
- `engine.py` line 1010, `startswith("INTERRUPT Error") or not _DUCKDB_ERROR.match(...)` to `and`, and line 1012, that `raise` removed: equivalent. Both only decide whether an OSError that isn't DuckDB's text is raised there or one step later. `_as_warehouse_says` gives back the very same exception for any text that doesn't start with DuckDB's "... Error: ", and the next line raises it as it was. An interrupt's OSError goes on to the interrupt branch either way. Rerun on DuckDB 2.0.0, both still survived.
- `tsql.py` line 4839, `"kf_value" if kind == "date" else "CAST(kf_value AS TIMESTAMP)"` negated, and its `==` swapped: equivalent on DuckDB 1.5.6 and 2.0.0, which both compare a TIMESTAMP_NS with a DATE. The CAST is there for DuckDB 2.0.1, which can't. A rerun on DuckDB 2.0.1 killed both (test_tsql_dateadd_datetime2_7_wr798). CI's next-DuckDB lane runs 2.0.0, so no CI run catches a change to this line. This has been passed on to the Warehouse lane.
