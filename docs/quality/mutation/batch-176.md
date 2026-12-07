# Mutation testing, batch 176: sql.py (every mutant)

One module, run uncapped: every mutant, not a sample of 150. Batch 7 sampled 150 of its then 894 mutants (72.0% before, 96.0% after).
- The Spark SQL translation to DuckDB: parsing, the Spark fixes (casts, dates and times, JSON functions, division and remainders, names), and running a query and streaming its result (`sql.py`).

The run was at `main` 293fb38da (2026-11-23), with `sidecar/tools/mutate.py` as it is since #2902, and `--cap 100000 --seed 7 --kinds all`, so all 1,513 of 1,513 mutants ran (1,492 point + 21 boundary). The score is for `sql.py` as it was at 293fb38da. `main` has changed it since. The "after" run was made in a worktree at that commit, so it scores the same module. Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended (a small plugin, not committed).

Two honesty checks were run on the results:
- No folder 40 or more levels deep was left behind.
- The kills show no late streak of identical times: kills and survivors are mixed to the end of the run.
- Most kills took 11 to 30 s. 56 took longer than 70 s (up to 119.8 s), while other runs shared the machine and once ran it out of memory. Each of the 56 was run again on its own with no time limit. Every one failed a real test, 55 in test_sql_boundary and 1 in test_sql_compat, in 14 to 18 s.

Two mutants timed out at 120 s, and each was run again on its own with no time limit:
- 730 (line 1862, `and` → `or` in `_whole_days`) failed `test_spark_date_values.py::test_a_date_plus_years_months_weeks_or_days_is_a_date_and_plus_hours_a_timestamp` after 69 s. It counts as killed.
- 444 (line 1913, the microseconds in an hour 3600000000 → 3600000001) passed in 74 s. It counts as survived, and `test_timestampdiff_counts_one_whole_unit_exactly` in the new file now kills it.

Kills were checked by hand: five from the "before" run, and every kill in the "after" run.
- The five "before" kills (1508, 1509, 62, 126 and 541) each failed on a real assertion or error.
- Every kill in the "after" run matched a run of the mutant against the new file alone.

### Restarts

This batch ran from the start four times:
- A container restart ended the first run. That run was at 9dbe9175d, about 05:50 UTC on 2026-11-20.
- The disk filled and ended the second run. Its folder plugin didn't yet remove each session's folder, so about 1,600 folders, 16 GB, built up. The plugin was fixed to remove them.
- `main` changed `sql.py` (#3150, #3132, #3151) and the container restarted twice. The runs then in progress were thrown away, not resumed, so no result mixes two versions of the module.

### Test files used

`sql.py` is read by about 150 test files, which take far longer together than the mutator's 120 s limit for one mutant. So the run used a set of 50 that takes about 80 s:

test_sql_compat, test_sql_boundary, test_sql_cov2, test_sql_mutation, test_bounded_previews, test_duckdb_try_cast, test_local_sql_results, test_safe_parse_readers, test_shell_and_decimals_edges, test_snowflake_sql_variadic, test_spark_aggregates, test_spark_ansi, test_spark_any_aggregate, test_spark_bad_dates, test_spark_builtins_sql_boundary, test_spark_builtins_sql_cov2, test_spark_builtins_sql_edges, test_spark_cast_names, test_spark_complex, test_spark_complex_mutation, test_spark_decimal_types, test_spark_decimals_boundary, test_spark_decimals_mutation, test_spark_df_extras_edges, test_spark_extract_nan_csv, test_spark_integer_casts, test_spark_json, test_spark_lambdas, test_spark_make_date_div_zero, test_spark_math_values, test_spark_null_order, test_spark_number_format_mutation, test_spark_schema_of_json, test_spark_session_functions, test_spark_sort_rewrites, test_spark_sql_names_cov2, test_spark_string_edges, test_spark_text_comparisons, test_spark_timestamp_casts, test_spark_try_to_date, test_spark_windows, test_sql_editor, test_sql_lambdas, test_sql_run_edges, test_time_travel, test_untranslatable_sql, test_tsql_contract, test_spark_higher_order, test_spark_error_edges, test_spark_date_values.

Four tests read pages under `docs/`. The mutator's copy of `sidecar/` doesn't have that folder, so they fail there whatever the mutant, and were deselected:
- `test_spark_aggregates.py::test_docs_list_what_still_differs`
- `test_spark_complex.py::test_docs_list_what_still_differs`
- `test_spark_math_values.py::test_spark_math_functions_answer_as_spark_3_5_or_are_refused_by_name`
- `test_spark_date_values.py::test_spark_date_functions_answer_as_spark_3_5_or_are_refused_by_name`

Some test files that also exercise `sql.py` were left out, so the score counts only the files given:
- The slower files: test_spark_builtins_sql, test_sql_exec, test_notebook, test_spark_sql_fuzz and test_spark_compat.
- The newer files: test_spark_instr_concat_ws (24 s) and test_spark_regex_dialect.
- The other modules' `_uncapped`, `_rescore` and `_cov3` files.

With test_spark_instr_concat_ws and test_spark_regex_dialect in, the unmutated run took longer than 120 s.

`test_spark_timestamp_casts.py::test_sessions_are_utc_and_casts_follow_the_session_time_zone` leaves the process's active Spark session in America/New_York. Any later test that writes SQL in the same pytest process then writes it for that zone. The new file writes each test's SQL for a UTC session, so its results don't depend on the order the files run in.

Before the "after" run, the new tests were run in a copy of `sidecar/` on their own and against the module as `ast.unparse` writes it, as in batch 11, on DuckDB 1.5.6 and 2.0.0. They passed every way, at 293fb38da and on today's `main`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql.py` | the 50 files above (+ test_sql_uncapped) | 1,513 of 1,513 (1,492 + 21), uncapped | 1,175 / 338 | **77.7%** | 1,162/1,492 → 1,413/1,492 | 13/21 → 15/21 | 1,428 / 85 | **94.4%** | 70 equivalent, 9 not reached, 6 not killed |

The 85 left are just under the 95% target. Most are equivalent: a `False` the caller reads only as true or false, a default no caller uses, how deep a lambda's variable names are numbered, or two ways of writing the same SQL. The rest are a sort branch that only newer sqlglot reaches, a check that only differs on DuckDB 2, and lakehouse tables that this set doesn't read.

## Bugs found

Four real bugs were found. Two were fixed on `main` in #3150 while the batch ran. The other two are pinned with `xfail(strict=True)` in `test_sql_uncapped.py` and not fixed here.

- **Fixed in #3150:** `CAST(row_number() OVER (...) AS TINYINT)`, and the same for rank, dense_rank and ntile to TINYINT or SMALLINT, was NULL past the type's range. Spark with ANSI off wraps it, as `CAST(300 AS TINYINT)` gives 44 here. Now tested as plain tests.
- **Fixed in #3150:** a bad `TIMESTAMP '2026-13-01 00:00:00'` typed literal gave NULL, where Spark stops with `[INVALID_TYPED_LITERAL]` even with ANSI off. Now tested as plain tests.
- **Pinned:** from_json with a schema Spark refuses runs anyway and drops what it can't read. `'a INT, b'` and `'a INT b INT'` give a struct with only `a`, because sqlglot reads a struct's fields leniently. Spark stops on these schemas. The test is `test_from_json_refuses_a_schema_with_a_field_it_cannot_read` (WR-118). A fix is on branch `claude/project-thread-2nq9j6-json-ts`, not yet on `main`.
- **Pinned:** in a session time zone that changes its clocks (America/New_York), a bad TIMESTAMP typed literal still gives NULL. The zone pass reads the literal through a TRY_CAST, so #3150's fix holds only in UTC. The test is `test_a_bad_timestamp_literal_stops_in_a_zone_that_changes_its_clocks`. The fix is on the same branch.

### What the survivors were, and the tests that now kill them

- **sql.py**:
  - An empty query (`''`, `;`, spaces or a comment alone) is refused with "The query is empty."
  - from_json options:
    - DROPMALFORMED in any case is refused, an unknown mode reads as PERMISSIVE, and FAILFAST stops, through arrays, maps and nested structs.
    - allowComments is taken only at its default, and prefersDecimal is taken.
    - An unknown option, or options given as a column rather than a written-out map, is refused.
  - from_json schemas and dates:
    - dates and times with and without dateFormat and timestampFormat
    - the corrupt-record field, which must be a STRING
    - a schema that can't be read, or a field without its type
    - an object on its own read as an array of that struct
  - schema_of_json:
    - its options, and BIGINT read as DECIMAL(20,0)
    - primitivesAsString, NaN, and DOUBLE beside DECIMAL
    - prefersDecimal stopping on 1e5, decimals merged to DECIMAL(4,2), and `[NaN, [1]]` read as STRING
  - Streaming and head:
    - batches of 50,000 rows
    - head keeps 1,000 rows by default and counts them all
    - a later batch gives only what is left of the limit
  - Casts:
    - a cast of a wider cast or of a column to TINYINT or SMALLINT wraps, as in Spark
    - whole numbers cast to binary are as wide as their type
    - a double cast to text is written as Java writes it (`1.0E20`)
    - to_timestamp of a column is a timestamp with a time zone
    - a cast to timestamp of an expression reads it once
  - Dates and times:
    - timestampdiff in each unit, for large counts and for exactly one unit
    - unix_timestamp and to_unix_timestamp of text without a format read the year, and quoted text in a pattern is read as text
    - next_day's day names, and text read as a date
    - trunc and date_trunc take their own units, and a unit they don't take is NULL of their own type
    - days added on either side of a date give a date, and hours give a timestamp
    - months_between rounding
    - the three-argument datediff and date_diff spellings become timestampdiff, and the two-argument datediff stays
  - Numbers:
    - format_number to 18 places, and refused past that, even with thousands of digits
    - format_number of a decimal, of a whole number, and with a pattern (refused by name)
    - bround half to even, with places written as an expression
    - a double remainder by zero is NULL, not NaN
    - row_number cast to TINYINT keeps small counts
  - Arrays and other functions:
    - slice from index 1, of length 0, and with a refused bound from a column
    - array_intersect keeps each value once, NULL included
    - dayofweek counts from Sunday
    - str_to_map, map_filter with the wrong lambda shape, sort NULL placement, and first and last IGNORE NULLS in windows and groups
  - range():
    - with Spark's number of partitions, which is left out
    - with five arguments, which is left for DuckDB to refuse
  - Names:
    - the names of to_char, NOT and minus
    - a table name in backticks
    - ORDER BY ... NULLS LAST followed by another column
  - Time travel:
    - its points, including a Databricks `@v3`
    - only AS OF is read
    - only DESCRIBE HISTORY becomes a query over the log
  - Errors:
    - a translation that runs out of stack is a ValueError
    - session functions are refused by name
    - a Databricks cast of bad text names Spark's type
  - → `test_sql_uncapped.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql.py` | 163, 180, 325, 1523 (4) | `return False` → `None` | Equivalent: the callers read the answer only as true or false. |
| `sql.py` | 355 | `return new` → `None` in `_spark_date_results`' wrap | Equivalent: no caller uses the value. |
| `sql.py` | 488 (4) | `places >= 0` negated, flipped, to `>= 1` or to `> 0` (boundary) in `_bround` | Equivalent: multiplying by 10^p and dividing by 10^-p give the same SQL value, and at 0 places both are 1. |
| `sql.py` | 681, 684 (6) | the sort's `nulls_first` branch changed | Not reached: sqlglot 30.23, the version in both venvs, never sets `nulls_first`. Only 30.24 and later do. |
| `sql.py` | 850, 1616, 1701, 2370 (4) | a default argument `False` → `True` (or `wrap=True` → `False`) | Equivalent: every caller passes the argument, or DuckDB reads the lambda the same either way. |
| `sql.py` | 1521, 1523 | `isinstance(...) and kind in _INT_CASTS` → `or`, and the last `return False` → `True` in `_past` | Not reached: `_past` is only called on a whole number, which the lines before always answer. |
| `sql.py` | 1518, 1520 (2, boundary) | `<=` → `<` at -2^(bits-1), and `>` → `>=` for a window to INT | Equivalent: the cast is then written as Spark's narrowing, which gives the same value as DuckDB's cast for a value in range. |
| `sql.py` | 1527 | BIGINT's binary width 8 → 9 | Equivalent: the hex is padded to 18 and the right 16 are kept, the same 8 bytes. |
| `sql.py` | 324, 327 (4, one boundary) | the checks on how trunc's unit was written | Equivalent: trunc and date_trunc always have two written arguments, a quoted unit starts and ends with the same quote, and an empty unit names no unit. |
| `sql.py` | 365, 366 (3) | `to_date` without a format made safe or not | Equivalent: `spark_legacy_times` writes `to_date` again after this, the same either way. |
| `sql.py` | 385 | `node is statement or …` → `and` | Equivalent: `_spark_timestampdiff` writes timestampdiff later with its own BIGINT type. |
| `sql.py` | 584 | `isinstance(ident, Identifier) and name in names` → `or` | Equivalent: quoting more of a lambda's own names gives the same query. |
| `sql.py` | 975 | `not ColumnDef or not DataType` → `and` | Equivalent: sqlglot reads a field without a type as a plain name, not a ColumnDef, so both checks are true together. |
| `sql.py` | 964, 1036, 1143, 1154, 1197 (2), 1200 (2), 1205, 1229, 1232, 1240, 1242, 1034 (14) | the depth a JSON lambda's variable names are numbered with, ±1 or 0 | Equivalent: an inner lambda that reuses an outer name hides it, and DuckDB reads the inner one, so the values are the same. |
| `sql.py` | 1269 | `startswith('fj_arg') and not column.table` → `or` | Equivalent: in every template given to `_with_args`, a column without a table part is an `fj_arg`. |
| `sql.py` | 1477, 1482, 1496 (3) | which parts of a concatenation are cast to text | Equivalent: a number, a NULL, a string literal or a call whose argument is text gives the same text with or without the cast. |
| `sql.py` | 1570 (2) | which casts already written are read again, and a NULL source | Equivalent: a cast already written is a value of its type, and CAST(NULL) is NULL either way. |
| `sql.py` | 1597, 1598 | the type noted on a rewritten timestamp cast | Not killed: no query in this set read the noted type in a way that changed its answer. |
| `sql.py` | 2273 | a lakehouse table's alias `or` → `and` | Not reached: the set reads no lakehouse tables (test_notebook and test_sql_exec were left out). |
| `sql.py` | 2383 | `startswith(head) and not … NULLS` → `or` | Equivalent: Spark's default NULLS FIRST, or the NULLS LAST, is already written by then, so nothing is added twice. |
| `sql.py` | 126 | the tokenizer's dialect flipped in `diff_spellings` | Equivalent: Spark's and Databricks' tokenizers read the diff spellings the same. |
| `sql.py` | 133 | `_arguments(tokens, i + 1)` → `i + 0` | Equivalent: counting from the function's name instead of its bracket finds the same commas. |
| `sql.py` | 253 (2) | a literal divisor's `!= 0` → `== 0`, or `!= 1` | Equivalent on DuckDB 1.5.6, where the run was made: `% 0` and `div 0` are NULL natively. Only DuckDB 2.0 stops on them. |
| `sql.py` | 292 | `_USER_DIVISION` default `False` → `True` | Equivalent: the rewrites' own divisions never divide by zero. |
| `sql.py` | 823 | `Literal and is_string` → `or` in `_written_text` | Equivalent: a number given as get_json_object's path isn't a path Spark reads either way. |
| `sql.py` | 217 | range's `1 <=` arguments → `0 <=` | Equivalent: range() with no arguments is refused by DuckDB either way. |
| `sql.py` | 224 | range's first 3 arguments → first 4 | Not killed: a range with four arguments came out with three either way. |
| `sql.py` | 587, 1067, 1756 (3) | `zip(..., strict=True)` → `False` | Equivalent: the lists are always the same length. |
| `sql.py` | 1929, 1937 | `copy=False` → `True`; `bfs=False` → `True` | Equivalent: the copy is a copy already, and innermost first holds either way. |
| `sql.py` | 1900 | a trunc unit written as text or as a name, swapped | Equivalent: DuckDB writes both the same. |
| `sql.py` | 2143, 2144 (3, one boundary) | slice's refused index or length moved by one | Equivalent: a literal bound that is refused is written as a CASE that gives the same value when it isn't 0 or negative. |
| `sql.py` | 2224, 2225 | the empty substring of a negative length: `start * 0 + 1` changed | Equivalent: a substring of length 0 is `''` from any start, and NULL for a NULL start. |
| `sql.py` | 1967, 1969 | the order pattern letters are matched in | Not killed: no pattern in the set has a quoted letter whose spelling depends on the order. |
| `sql.py` | 2074, 2076 | which calls name a column by Spark's name | Equivalent: the column gets the same name either way. |
| `sql.py` | 2527, 2529 (2, one boundary) | `head`: `have < limit` → `<=`, and counting the first batch's rows | Equivalent: at the limit the slice is empty, and every kept batch but the last is as long as the first. |
| `sql.py` | 759 | format_number places with more than 2 digits → 3 | Equivalent: any 3 digits are over 18 anyway. |
| `sql.py` | 764 | `Literal and is_string` → `or` for format_number's places | Not killed: `format_number(1.5, 2.5)` is then refused as a pattern rather than left for DuckDB, which stops on it too. |
