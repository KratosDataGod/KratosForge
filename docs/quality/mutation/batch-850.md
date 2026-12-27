# Mutation testing, batch 850

A targeted score of `spark_coercion.py`, aimed at the code merged this week. The module gives the values of a Spark SQL call one type as Spark does (array(), map()'s keys and values, coalesce, CASE, if, IN, greatest, least, concat and the array set calls), or stops by name where Spark finds none. This batch takes every mutant on the lines that three commits last changed:
- 3ca14fb446 (#4009, WR-979): Databricks SQL (ANSI on) stops where ANSI finds no one type for a call's values, such as array(1, true) or greatest(1, true). Text takes the other value's type, as ANSI's implicit cast does. This is `_ansi_wider`, `_ansi_check`, the `ansi` flag of `spark_coercions`, and `_has_interval`.
- 780f9a182a (#4007, WR-978): the array set calls in a lambda widen to double as Spark does: a lambda's variable that sqlglot leaves untyped is typed from the array or map the lambda reads (`_lambda_value_type` and its call in `_type_columns`).
- e6d6a6bc79 (#3982, WR-396): Databricks array_contains, array_position and array_remove stop where Spark finds no common type (`ANSI_ALIKE`, the `codes` filter, and the check in `_type_columns` that a call `codes` left out isn't typed).

The module has no earlier page on `main`. Batch 840, on a branch not yet on `main`, scores other lines of it and adds `test_spark_coercion_mutation_b.py`, so this batch's file is `_c`.

The run was at `main` 52742f3 (2026-12-19), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 71 of the module's 783 mutants (66 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was the three commits' own files (test_databricks_ansi_common_type_wr979, test_spark_lambda_array_set_types_wr978, test_databricks_array_types_wr396) and the files that reach the module (found with grep): test_spark_type_mixes, test_spark_text_of_values, test_spark_branch_types, test_spark_branch_types_cov8, test_spark_branch_types_nested_sets, test_databricks_float_widening_wr982, test_spark_float_widening_wr983, test_spark_interval_mixes_wr981, test_spark_map_lambda_built_arrays_wr976, test_spark_nested_text_wr394, test_spark_complex_order, test_spark_float_in_set_subquery_wr985 and test_spark_date_timestamp_array_text_wr980. `test_spark_complex_order.py::test_spark_comparisons_and_order_of_complex_values_answer_as_spark_3_5` reads `docs/`, so it was deselected.

The first test file kills most mutants within a few seconds, and the kills' times stay the same through the run, with no late streak. Mutant 263 (`is None` to `is not None` in `_ansi_check`) was run again by hand on a mutated copy, and it fails test_databricks_ansi_common_type_wr979. The "after" run reran the 24 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_coercion.py` | the 16 files above (1 test deselected) (+ test_spark_coercion_mutation_c) | 71 of 783, targeted (71 + 0) | 47 / 24 | **66.2%** | 47/71 → 53/71 | none | 53 / 18 | **74.6%** | 18 equivalent |

`spark_coercion.py` stays under 95% because 14 of its 18 survivors are in `_has_interval`, which nothing calls any more (see "Left").

One bug was found. In Databricks SQL an array or a map of numbers beside one of text, such as `array(array(1), array('2'))`, `coalesce(array(1), array('2'))` or `map(1, array(1), 2, array('2'))`, stops with DuckDB's own binder error ("Cannot deduce template type", "Cannot mix values of type INTEGER[] and VARCHAR[]"). Databricks finds one type for them (ANSI widens text beside a whole number to BIGINT, inside arrays and maps too), so it answers `[[1], [2]]`, `[1]` and `{1 -> [1], 2 -> [2]}`. The module's own rule agrees and doesn't refuse the call, but in Databricks SQL such a call is only checked, not retyped, and DuckDB widens a plain `array(1, '2')` but not the text inside an array. Spark SQL (ANSI off) answers these as Spark does. No test pins it.

### What the survivors were, and the tests that now kill them

- `_ansi_wider`'s text rules. The existing tests reached them only with the text first, as `_common` puts the values holding text first:
  - Line 329, the text-second `return a` to `return None`, and line 328's `a[0] not in (...)` to `in` and to `a[1]`: text beside a number takes the number's type on either side, and text beside an interval has no type on either side. Inside maps the text can be second (map<string,int> and map<int,string>).
  - Line 330, the last `return _complex(...)` to `return None`: no test widened arrays whose elements need the wider rule, such as an array of decimals beside an array of doubles.
- Line 509, `any(t[0] == "other" ...) or kind not in (...)` to `and`: a call with a value of a type not known here (a struct) is left to DuckDB, which widens STRUCT<a INT> and STRUCT<a BIGINT> as Spark does. With `and` it was refused.
- Line 539, `... is None and node.find_ancestor(exp.Lambda) is not None` to `or`: outside a lambda, a value sqlglot can't type (here map_from_arrays) is left as written. With `or` it was typed from spark_complex's guess, and in Spark SQL `array(map('a', 1), map_from_arrays(array('b'), array(2.5)))` lost its decimal values: cast to text it was DuckDB's `[{a=1.0}, {b=2.5}]`, and 0.1 * 3 inside it was 0.30000000000000004.
- → `test_spark_coercion_mutation_c.py`. It asks `_ansi_wider`, `_common` and `_ansi_check` directly, and runs the array, struct and map queries in Databricks SQL (and the map ones in Spark SQL too), against Spark 3.5's answers.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_coercion.py` | 235–236 | all 14 mutants of `_has_interval` | Equivalent: nothing calls it. #4009 added it for `_ansi_check`, and #4013 (WR-981) took that call out, so it can be deleted. |
| `spark_coercion.py` | 460 | `spark_coercions`' `ansi=False` default to `True` | Equivalent: `ansi` is read only beside `codes`, as `codes is None or ansi or ...`, and every caller that leaves out `ansi` leaves out `codes` too, so the answer is True either way. |
| `spark_coercion.py` | 467 | `n.meta[_KEY][4] in codes` to `not in`, and the `4` to `5` | Equivalent: the only caller that passes `codes` (the local SQL engine, for Databricks SQL) passes `ansi=True` too, so this part is never read. |
| `spark_coercion.py` | 537 | `gid in groups and groups[gid].get(index) is None` to `or` | Equivalent as far as found: every call is marked when `codes` is None or `ansi` is on, so `gid in groups` is always true, and the mutant types again the values whose types are known as written. The typed copy gives them the same type: literals, casts, negative numbers and casts the engine rewrites (to INT, DOUBLE, FLOAT, DECIMAL, TIMESTAMP, BOOLEAN), beside a text column, gave the same rows in both dialects. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
