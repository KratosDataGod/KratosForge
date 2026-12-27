# Mutation testing, batch 884

A whole-module score of `spark_coercion.py`, the module changed most since 2026-12-15. It gives the values of a Spark SQL call one type as Spark does, or stops by name where Spark finds none: `array()`, `map()`, `IN`, `concat` of arrays, `coalesce`, `CASE` and `if` with arrays or maps, `greatest` and `least`, the array search and set calls, comparisons of an interval with text, and the columns of a UNION, INTERSECT or EXCEPT. Since 12-15 it was changed by #4009 (WR-979), #4013 (WR-981), #4031 (WR-986), #4058 (WR-987), #4061 (WR-996), #4085 (WR-995) and #4086 (WR-1081). Earlier batches took only the lines one or two commits changed; this one samples every line of the module.

The latest page on `main` for the module is batch 858, which scored 90.5% before and 97.6% after (42 targeted mutants) and added `test_spark_coercion_mutation_d.py`. Batches 864 (82.2% → 88.5%, 157 targeted) and 870 (82.1% → 91.7%, 84 targeted) are on branches not yet merged, and add `_e` and `_f`, so this batch's file is `_g`. Their tests were not in this run, as they aren't on `main`.

The run was at `main` 5f1caa06e (2026-12-27), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. The module has 1049 mutants. There wasn't time to run them all, so a fair sample was taken: the first 200 of the order that `--seed 7` shuffles the mutants into, run with the cap at 100000 and `--only`, in batches of 100. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. One run of the second batch of 100 was stopped after 35 mutants by a time limit; their results were taken from the tool's own output lines, and the other 65 were run again on their own. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was the files of the module's commits (test_spark_number_beside_text_wr995, test_spark_set_star_interval_wr1081, test_spark_interval_forms_wr996, test_databricks_union_text_wr987, test_databricks_text_branch_types, test_spark_interval_text_wr986, test_spark_interval_mixes_wr981, test_databricks_ansi_common_type_wr979, test_databricks_array_types_wr396, test_spark_lambda_array_set_types_wr978) and the files that reach it (found with grep): test_spark_type_mixes, test_spark_coercion_mutation_b, _c and _d, test_spark_interval_coercion_cov48, test_spark_call_types_cov49 and test_spark_text_of_values, 17 files. None reads `docs/`, `examples/` or `app/`, so nothing was deselected.

Kills took 8 to 160 seconds each, with no late streak. Mutant 1033 (`int(text) >= 2 ** 63` to `>`) was run again by hand on a mutated copy: it fails test_spark_type_mixes on `typeof(array(1, 9223372036854775808))`. The "after" run reran the 33 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_coercion.py` | the 17 files above (+ test_spark_coercion_mutation_g) | 200 of 1049, sampled (196 + 4) | 167 / 33 | **83.5%** | 165/196 → 182/196 | 2/4 → 4/4 | 186 / 14 | **93.0%** | 13 equivalent, 1 that gives Spark's answer where the code doesn't (the second bug below) |

`spark_coercion.py` stays under 95% because its survivors are equivalent, or give Spark's answer.

Two bugs were found. No test pins them.
- In Spark SQL, `array()` of two maps, one with a DOUBLE key or value and one with STRING there, is cast to text in DuckDB's way of writing a map: `CAST(array(CAST(map(1, 1.5D) AS MAP<INT, DOUBLE>), CAST(map(2, 'a') AS MAP<INT, STRING>)) AS STRING)` gives `[{1=1.5}, {2=a}]`, where Spark gives `[{1 -> 1.5}, {2 -> a}]`. The maps' values are right; only the text is wrong. A DATE in the same place, `coalesce` of the same two maps, and an array of arrays of a double and text are all written right.
- In Spark SQL, `coalesce`, `CASE`, `greatest` and `least` of a day-time and a year-month interval answer, where Spark has no common type for them and stops (`DATA_DIFF_TYPES`): `SELECT greatest(INTERVAL '1' DAY, INTERVAL '1' YEAR)` gives 12 months. Databricks SQL here stops, as Spark does, and so does `array()` of the two in Spark SQL. These plain values are left to `spark_branch_types`, which doesn't stop on two interval families.

### What the survivors were, and the tests that now kill them

- `_from_datatype`, line 313, `return ("other", ...)` dropped (to `None`): a struct inside an array was then unknown, so `coalesce(array(CAST(named_struct('a', 1) AS STRUCT<a: INT>)), array(1))` stopped with DuckDB's error, not by name. No test had a struct in an array beside an array of another type.
- `_strings_first`, Databricks SQL's `array()` with text: line 790, `return shape` dropped, and line 788, `order[1:]` to `order[0:]`. Each fell back to folding left to right, so `array(1, 2.5, '3')` was `array<double>`, where Spark gives `array<decimal(21,1)>`. (Batch 870 found the same on its branch; its test isn't on `main`.)
- `carry`, which puts the marks of an array search's values on the call a rewrite writes from their text: line 280, the Anonymous check negated; line 277, `isinstance(n, exp.Func) and n.sql_name() == name` to `or`, and `==` to `!=`. Each carried no marks, so a search around another search, such as `array_contains(array(array_position(array(1), 1)), 'a')`, stopped with DuckDB's binder error, not by name. Line 282, the three checks' `and` to `or`: a value written anew before the search (`-1`, written as a cast of 1) has no mark, so `array_contains(array(1, 2), -1)` failed with a Python error.
- `_plan`, a NULL where an array goes: line 908, `array[0] == "null"` to `array[1]`, and lines 909 and 914, `return {}` to `return None`. `array_contains(NULL, 1)` and `array_except(array(1, 2), NULL)` failed with a Python error. No test had a bare NULL in an array search.
- `_set_groups`, line 136, `left is not None and right is not None` to `or`: `SELECT 'a' AS x UNION ALL (VALUES (1))` failed with a Python error (`list + None`).
- `_to_sql`, line 577, `t[0] == "map"` to `t[1]`: a map beside a map of text was cast with DuckDB's own cast, so `coalesce` of a `MAP<DOUBLE, INT>` and a `MAP<STRING, INT>` wrote `1e+20` where Spark writes `1.0E20`. `_has_string`, line 405, a map's key `or` value to `and`: the same query wasn't retyped at all, as its key alone is text.
- `spark_coercions`, line 700, `len(ordered) > 2` to `<=`: a Spark SQL UNION of three SELECTs was cast all at once, not two at a time as Spark types it. `INTERVAL '1' DAY UNION ALL INTERVAL '2' HOUR UNION ALL 'a'` then wrote `INTERVAL '1' DAY`, where Spark writes the pair's type, `INTERVAL '1 00' DAY TO HOUR`.
- `_levels`, line 617, a map's key `t[1]` to `t[0]`: a map's depth didn't count its key, so a map keyed by an array four deep was retyped, not refused by name.
- `_literal`, line 324, `or 1` to `or 0`: `0.` was a `decimal(0,0)`, so `array(0., 0.5)` was `array<decimal(1,1)>`, where Spark gives `array<decimal(2,1)>`. `_wider_decimal`, line 471, `da[1] - da[2]` to `+`: `array(1.25, 2.5)` was `array<decimal(7,2)>`, where Spark gives `array<decimal(3,2)>`.
- `_tightest`, line 436, `dec[1] - dec[2] >= _INT_DIGITS[...]` to `>`: an int beside a `decimal(10,0)`, which holds every int, stopped. `array_position(array(CAST(1 AS DECIMAL(10,0)), ...), 2)` must give 2.
- `_star_set_types`, line 225, `i < len(side.expressions)` to `<=`: a star over a table the same cell creates can't be expanded, and the index error dropped the typing of the statement's other set operation too. (Batch 870 found the same on its branch.)
- → `test_spark_coercion_mutation_g.py`. It runs each query in Spark SQL or Databricks SQL, against Spark 3.5's answers.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_coercion.py` | 86 | `greatest`/`least`'s arrays-only flag `True` to `False` | Gives Spark's answer where the code doesn't: plain values are typed here too, so Spark SQL's `greatest(INTERVAL '1' DAY, INTERVAL '1' YEAR)` stops as Spark does (the second bug above). Other plain values get the same answer, as `spark_branch_types` stops on them first. |
| `spark_coercion.py` | 94 | `array_contains`'s arrays-only flag `False` to `True` | Equivalent: the flag skips a call only when none of its values is an array or a map, and then `_plan` plans nothing for it either (its first value isn't an array). |
| `spark_coercion.py` | 193 | `not intervals or not starred` to `and` | Equivalent, as batch 870 said: `_star_set_types` types a column only for a number that both a value and a side carry. |
| `spark_coercion.py` | 208 | `_STAR_SIDE in n.meta` to `not in` | Equivalent, as batch 870 said: `sides` is only checked for being empty, and values and sides are marked together. |
| `spark_coercion.py` | 216 | `identify=False` to `True` | Equivalent, as batch 870 said: the typed copy is read only for its types, and quoting comes after the names are resolved. |
| `spark_coercion.py` | 414 | `_has_decimal`'s array `t[1]` to `t[0]` | Equivalent as far as tried: an array of decimals is then not cast to Spark's decimal type, but DuckDB widens arrays of whole numbers and decimals to the same values. Bigints, whole numbers past a bigint and 38-digit decimals were tried. |
| `spark_coercion.py` | 579, 580 | a map's key and value written at `depth + 0`, not `depth + 1` | Equivalent: the inner lambda then has the same name as the map's, and shadows it, but it reads only its own variable. Maps of maps and maps of arrays were tried; a map's key can't be a map in Spark. |
| `spark_coercion.py` | 596 | `_INT_NAMES[to[1]][1]` to `[0]` for DuckDB's name | Equivalent, as batch 864 said (line 508 then): `bigint` for `BIGINT`, and DuckDB reads type names in any case. |
| `spark_coercion.py` | 626 | `_retype`'s `return node` to `return None` when nothing changes | Equivalent, as batch 864 said (line 538 then): the early return is reached only by a single step from `_plan`, whose returned node nothing reads. |
| `spark_coercion.py` | 644 | `len(names) > 1` to `> 0` | Equivalent: a refusal always names at least two types. Any type widens with itself, and NULL with anything, so values Spark finds no type for are of two or more types besides NULL. |
| `spark_coercion.py` | 811 | `range(1 << 30)` to `1 << 31` | Equivalent, as batch 864 said (line 707 then): only a set operation with more than 2^30 SELECTs would tell them apart. |
| `spark_coercion.py` | 830 | `quote_identifiers=False` to `True` in `_type_columns` | Equivalent, as batch 870 said for the same argument on line 216: the copy is read only for its types. Mixed-case and quoted column names were tried. |
| `spark_coercion.py` | 920 | `t[1][0] != "null"` to `t[0][0]` | Equivalent: an array of NULLs (or an empty one) is then cast to the array's element type too, which keeps the same values. |

Earlier batches' reasons are kept; none is withdrawn.
