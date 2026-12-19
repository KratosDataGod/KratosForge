# Mutation testing, batch 840

A targeted score of `spark_coercion.py`, aimed at the code merged this week. The module types the values of a Spark SQL call the way Spark does (an array's elements, IN's list, coalesce's and map's values, the array set calls), casts the values Spark would cast, and stops by name where Spark finds no one type. This batch takes the mutants on the lines that one commit last changed: ebf9f82 (#4013, WR-981), an interval next to text, or next to another interval. An interval literal now has a type with its fields (`INTERVAL '1' DAY` is interval day), text next to it wins and the interval is written as Spark writes it, `INTERVAL '1' DAY IN ('1 day')` compares the two as text, two intervals of one family widen to the span of their fields (DAY with HOUR is DAY TO HOUR), and a day-time with a year-month interval stops. This is `_ATOMIC`, the interval branch of `_spark_type`, `_wider_interval` and its call in `_wider_decimal`, the interval names in `spark_name` and `_duck_name`, the interval branch of `_text_sql`, and the IN branch of `_plan`.

The module's earlier pages: no batch has scored `spark_coercion.py` before, so this is its first score.

The run was at `main` eebb71b (2026-12-19), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 66 of the module's 783 mutants (28 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so no test was deselected.

The test set was the file that came with #4013 (test_spark_interval_mixes_wr981), the file of the commit before it on these lines (test_databricks_ansi_common_type_wr979), the module's own tests (test_spark_type_mixes, test_spark_text_of_values), and the interval tests that run Spark SQL (test_spark_interval_percentiles, test_spark_dataframe_interval_median). Mutant 705 (`t[0] == "interval"` to `t[1] == "interval"` in `_plan`'s IN branch) was run again by hand on a mutated copy, and it fails `INTERVAL '1' DAY IN ('1 day')`. The "after" run reran the 15 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The new file is `test_spark_coercion_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_coercion.py` | test_spark_interval_mixes_wr981, test_databricks_ansi_common_type_wr979, test_spark_type_mixes, test_spark_text_of_values, test_spark_interval_percentiles, test_spark_dataframe_interval_median (+ test_spark_coercion_mutation_b) | 66 of 783, targeted (66 + 0) | 51 / 15 | **77.3%** | 51/66 → 65/66 | none | 65 / 1 | **98.5%** | 1 equivalent |

One bug was found, next to the targeted lines. #4013 types only a bare interval literal. A negated literal (`-INTERVAL '1' DAY`), `make_dt_interval(...)` and a sum of intervals (`INTERVAL 1 DAY 2 HOURS`) get no type, so next to text they are still left to DuckDB, which reads the text as an interval. So `-INTERVAL '1' DAY IN ('-1 day')` and `make_dt_interval(1) IN ('1 day')` are true, where Spark compares them as text and answers false; `array('1 day', -INTERVAL '1' DAY)` is an array of intervals, where Spark's is an array of strings; and `CAST(array('x', make_dt_interval(1, 2)) AS STRING)` stops with DuckDB's "Could not convert string 'x' to INTERVAL", where Spark answers `[x, INTERVAL '1 02:00:00' DAY TO SECOND]`. `spark_intervals.kind_of` already knows all three; `_spark_type` asks it only for a bare `exp.Interval`. A bare literal answers as Spark does, in parentheses too. No test pins the bug.

### What the survivors were, and the tests that now kill them

- **spark_coercion.py**:
  - A refusal names each interval by its fields: interval day, interval hour, interval day to hour. No test read the names, so `spark_name` could drop or swap a field, write "day to day" for one field, or never write "to".
  - Two intervals of one family widen to the span of all four fields. No test widened an interval of two fields, so `_wider_interval` could read a family or a field from the wrong place.
  - An interval of two fields next to text is written with both (`INTERVAL '1 02' DAY TO HOUR`). No test wrote one, so `_text_sql` could pass the last field twice.
  - An interval IN a list of intervals, with no text, is compared as an interval (`INTERVAL '1' DAY IN (INTERVAL '24' HOUR)` is true). Before, `any(t[0] == "string")` could become `!=` and compare them as text.
  - An interval literal that has no one kind (no unit Spark names, or years with days) has no type. Before, `kind is not None and ...` could become `or` and fail on it.
  - → `test_spark_coercion_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_coercion.py` | 368 | `_duck_name`'s `return "INTERVAL"` to `return None` | Equivalent: no plan casts a value to a type that holds an interval. Intervals widen only with intervals, so their common type has no string or decimal and `_plan` casts nothing; text with an interval is cast to text, which `_text_sql` writes; the tightest type of two intervals is one of them, so the array calls cast nothing either. A map or a typed column is never typed with an interval here. |
