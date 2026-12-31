# Mutation testing, batch 814

A targeted re-score of `spark_windows.py` and `spark_compat.py`, aimed at the code merged this week. This batch takes the mutants on the lines that two commits last changed:
- 6f22ec97ed (#3875, WR-195): `.over(w)` on F.collect_set, F.collect_list and F.expr's quantiles puts OVER on the aggregate inside the wrapper this engine writes around it (the COALESCE of collect_set and collect_list, and F.expr's cast to DOUBLE), as Spark applies `.over(w)` to the aggregate. In `spark_windows.py` this is `over_wrapped`, `_ours`, `_close`, `_first_aggregate` and `_aggregate_names`; in `spark_compat.py`, the call to `over_wrapped` in `Column.over`.
- 6a34b79f26 (#3845, WR-188): F.percentile in the DataFrame API, as Spark's percentile: the values read as doubles and interpolated, a list of percentages gives a list, a percentage outside 0.0 to 1.0 is refused, and a frequency other than 1 (an int or lit()) is refused (`percentile`, `_frequency_is_1`, `_percentage_value` in `spark_compat.py`).

Batch 800 already took the lines of WR-368 and WR-371 in both modules, so they aren't run again here. Batch 816 takes the same commits' lines in `spark_aggregates.py`.

The modules' earlier pages:
- `spark_windows.py`, Spark's window functions and the windows Spark stops on: batch 113 at **100%** (kinds all, 45 of 45), and batch 800 at **100%** (5 of 192, targeted, on a branch not yet on `main`).
- `spark_compat.py`, the PySpark API on DuckDB: batch 8 at **94.0%**, batch 240 at **87.3%**, then **95.3%** (kinds all, 150 of 1,428), with 7 equivalent, and batch 800 at **80.0%**, then **100%** (10 of 1,610, targeted, on a branch not yet on `main`).

No open fix on `main` touches these lines. F.percentile_approx with a lit() percentage still stops before any query runs; batch 800 reported it, and its fix is in review, so it isn't reported again.

The run was at `main` 56edebf67 (2026-12-12), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 101 of `spark_windows.py`'s 192 mutants (42 lines) and 36 of `spark_compat.py`'s 1,610 (18 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The machine restarted after the first 5 of `spark_compat.py`'s 36 mutants had run, so the other 31 were run with `--only` and the two parts added up. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No test was deselected.

The test sets:
- `spark_windows.py`: batch 800's (test_spark_windows, test_spark_window_wrapped, test_spark_distinct_window), with the file that came with #3875 (test_spark_dataframe_expr_median).
- `spark_compat.py`: batch 800's (batch 240's 29 files, test_spark_distinct_window, test_spark_percentile_range, test_spark_windows), with test_spark_window_wrapped and the files that came with #3845 and #3875 (test_spark_dataframe_percentile, test_spark_dataframe_expr_median).

The kills in `spark_windows.py` took about 6 s against a survivor's 8 to 10 s, through the whole run, as the failing test comes early; two of them (162, 185) were run again by hand and fail. The "after" runs reran the survivors with `--only`, with the new files added. The new tests pass on DuckDB 1.5.6 and 2.0.0, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the modules as `ast.unparse` writes them. The new `spark_compat.py` file is `test_spark_compat_mutation_c.py`, not `_b`, because batch 800's branch, not yet on `main`, already adds a `test_spark_compat_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_windows.py` | test_spark_windows, test_spark_window_wrapped, test_spark_distinct_window, test_spark_dataframe_expr_median (+ test_spark_windows_mutation_b) | 101 of 192, targeted (99 + 2) | 74 / 27 | **73.3%** | 74/99 → 93/99 | 0/2 → 2/2 | 95 / 6 | **94.1%** | 6 equivalent |
| `spark_compat.py` | batch 800's 32 files, test_spark_window_wrapped, test_spark_dataframe_percentile, test_spark_dataframe_expr_median (+ test_spark_compat_mutation_c) | 36 of 1,610, targeted (34 + 2) | 33 / 3 | **91.7%** | 31/34 → 32/34 | 2/2 → 2/2 | 34 / 2 | **94.4%** | 2 equivalent |

`spark_windows.py` and `spark_compat.py` stay under 95% because their survivors are equivalent.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_windows.py**: the existing tests ran `_close` and `_first_aggregate` only through whole wrappers that this engine writes, which close every bracket and quote and start their aggregate after a bracket.
  - `_close` (lines 235 to 252): a closing bracket inside a quoted literal is skipped; when a quote or bracket is left open the answer is -1, not 0 or None, whatever comes before the opening bracket; and a scan that runs to the end of the text stops there (`i < n` to `i <= n`).
  - `_first_aggregate` (lines 255 to 268): an aggregate at the very start of the text is found (the default start 0, and `m.start() > 0` moved to `>= 0`, `> 1` or `<= 0`); a name after `.` (as in `main.sum`) is not an aggregate (the character before the name, and its `or`); an aggregate or its FILTER left open gives None.
  - → `test_spark_windows_mutation_b.py`.
- **spark_compat.py**:
  - Line 442, `number[1] == "1"` to `number[0] == "1"` in `_frequency_is_1`: the existing tests gave only lit(1), which DuckDB 1.5 writes back as plain `1`, so the whole match and the number were the same text. A frequency written back as `(1)` or `CAST(1 AS INTEGER)` is 1, and `(2)` or `CAST(10 AS INTEGER)` is not; F.percentile with `F.expr("(1)")` as the frequency answers 2.0 for 1, 2 and 4, as in Spark (DuckDB 2 writes that one back as `(1)`).
  - → `test_spark_compat_mutation_c.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_windows.py` | 223 | `_aggregate_names`' `lru_cache(maxsize=1)` to `maxsize=0` | Equivalent: the names are read from DuckDB on each call instead of once; the answer is the same. |
| `spark_windows.py` | 303 | `_ours`' last `return False` to `return None` | Equivalent: its one caller reads it with `not`, and None reads as False. |
| `spark_windows.py` | 239 | `text[end + 1:end + 2]` to `text[end - 1:end + 2]`, and to `text[end + 1:end - 2]` | Equivalent: a doubled quote inside a literal ('a''b') covers the same characters as two literals side by side ('a' 'b'), so a scan that never treats it as doubled stops at the same place. |
| `spark_windows.py` | 239 | `text[end + 1:end + 2]` to `text[end + 0:end + 2]`, and to `text[end + 1:end + 3]` | Equivalent: as above, and they differ from the original only when the closing quote is the text's last character; then no bracket can follow, so both answer -1. |
| `spark_compat.py` | 427 | `percentile`'s `raise ValueError(...)` when DuckDB wrote the median back another way, removed | Equivalent as far as found: DuckDB writes `median(CAST(col AS DOUBLE))` back starting with `median(` and ending with `)` for every column tried (a column, an alias, `.desc()`, a sum, `isNull()`), on DuckDB 1.5.6 and 2.0.0, so the guard is never reached. It stays as a guard against a later DuckDB. |
| `spark_compat.py` | 426 | the same check's `startswith("median(") and endswith(")")` to `or` | Equivalent as far as found, for the same reason: both parts are always true. |
