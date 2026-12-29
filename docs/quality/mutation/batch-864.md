# Mutation testing, batch 864

A targeted score of `spark_coercion.py`, aimed at the code merged this week. The module gives the values of a Spark SQL call one type as Spark does, or stops by name where Spark finds none. This batch takes every mutant on the lines that two commits last changed:
- d5cb8242e (#4058, WR-987): a UNION, INTERSECT or EXCEPT column with text beside another type. In Databricks SQL (ANSI on) the text takes the other type: with a whole number it is a bigint, with any other number a double, with a date, timestamp or boolean that type, so text that isn't one stops (`CAST_INVALID_INPUT`). In Spark SQL (ANSI off) the column is text. Spark types a set operation two SELECTs at a time, as the brackets nest them. This is `_written_text_mix`, the `_SET` kind, `_ansi_whole_sql`, `_ansi_set_plan`, `_set_steps`, `_leaves`, `_left_to_right`, `_set_shape`, the casts in a row in `spark_coercions`, and `_retype`'s returned node.
- 46622ce8f (#4061, WR-996): a negated interval, make_dt_interval, a sum of intervals and an interval times or divided by a number are intervals beside text too, as a bare interval literal was. This is `_interval_form`, `_scaled_interval` and the new branch of `_spark_type`.

The latest page for the module is batch 858, which scored 90.5% before and 97.6% after on #4031's lines and added `test_spark_coercion_mutation_d.py`, so this batch's file is `_e`.

The run was at `main` 7b1cdaca1 (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 157 of the module's 976 mutants, on 163 lines. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was the two commits' own files (test_databricks_union_text_wr987, test_spark_interval_forms_wr996) and the earlier tests of the module: test_spark_interval_text_wr986, test_spark_interval_coercion_cov48, test_spark_interval_mixes_wr981, test_databricks_ansi_common_type_wr979, test_spark_type_mixes, test_spark_coercion_mutation_b and test_spark_coercion_mutation_c. None reads `docs/`, `examples/` or `app/`, so nothing was deselected.

Kills took 6 to 21 seconds each, with no late streak. Each new kill was also checked by hand on a mutated copy: with mutant 390 (`kind is None and isinstance(node, (exp.Mul, exp.Div))` to `or`), `coalesce(-(INTERVAL '3' DAY * 1.5), INTERVAL '1' DAY)` fails with "'NoneType' object has no attribute 'find'". The "after" run reran the 28 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_coercion.py` | the 9 files above (+ test_spark_coercion_mutation_e) | 157 of 976, targeted (155 + 2) | 129 / 28 | **82.2%** | 129/155 → 139/155 | 0/2 → 0/2 | 139 / 18 | **88.5%** | 14 equivalent, 4 that give Spark's answer where the code doesn't (the bug below) |

`spark_coercion.py` stays under 95% because 4 survivors type more UNION columns than the code does, and each extra column gets Spark's answer. A test that kills them would pin the bug below, so they are left.

One bug was found, now WR-1083 (Dbx parity). A UNION column is typed only when it holds a written interval, or text beside another type. So two kinds of column keep DuckDB's answer:
- In Databricks SQL, a day-time interval beside a year-month interval answers: `SELECT INTERVAL '1' DAY c UNION ALL SELECT INTERVAL '1' YEAR` gives two rows, where Spark stops (`INCOMPATIBLE_COLUMN_TYPE`). The Spark SQL dialect here stops, as Spark does. An interval beside a number, a date or a boolean stops with DuckDB's conversion error, not Spark's.
- In Spark SQL, a column of plain values with no text is left to DuckDB. `SELECT true UNION ALL SELECT 1` gives 1 and 1, where Spark stops (`INCOMPATIBLE_COLUMN_TYPE`). `SELECT 1.5 UNION ALL SELECT 10L` is `decimal(20,1)`, where Spark gives `decimal(21,1)`, as a bigint is `DECIMAL(20,0)` in Spark. The Databricks SQL dialect here gives `decimal(21,1)`.

No test pins it.

### What the survivors were, and the tests that now kill them

- `_left_to_right` and `_set_steps`, the fallback when a column's shape isn't known:
  - Line 693, `return shape` dropped; line 690, `shape = 0` to `1`; line 691, `range(1, count)` to `range(0, count)`; line 679, the shape check's `and` to `or`. A set operation's shape is always found from the query, so only a direct call reaches the fallback. The tests call `_left_to_right` and `_set_steps` with no shape and with a shape that names a SELECT the column doesn't have.
- `_set_shape` and the shapes in `spark_coercions`:
  - Line 703, `if isinstance(node, exp.SetOperation)` negated: the shape was lost for a bracketed set operation that is the whole statement. The tests had brackets only inside a FROM subquery, where the mutant still found the shape. Now `SELECT 1 c UNION ALL (SELECT '0.5' UNION ALL SELECT 2.5)` in Databricks SQL must give 0.5, 1.0 and 2.5.
  - Line 591, the shapes keyed by the value's index instead of its group: a group whose number isn't also a SELECT's index found no shape. The tests had only a first column. Now the fourth column of a bracketed set operation must give Spark's answer.
- `_ansi_set_plan`:
  - Line 649, `return {}` for arrays, maps and other types to `return None`, and line 651, `return {}` for no text or all text to `return None`: a Python error (`'NoneType' object has no attribute 'items'`). No test had a Databricks SQL UNION column of interval arrays, or of text and NULL.
- `_set_steps`, line 670, `ansi and common[0] != "string" and ...` to `or`: in Spark SQL, `1 UNION ALL 0.10 UNION ALL 'a'` wrote 1.0 and 0.1, where Spark writes the decimal's 1.00 and 0.10. The tests' decimals had one digit after the point, which a double writes the same way.
- `_spark_type`, line 282, `kind is None and isinstance(node, (exp.Mul, exp.Div))` to `or`: a negated or summed interval went to `_scaled_interval`. `-(INTERVAL '3' DAY * 1.5)` failed with a Python error, and in Databricks SQL `INTERVAL '1' DAY + DATE'2024-01-01'` was taken for an interval, so coalescing it with a date stopped. The tests had only a date plus an interval, in that order.
- → `test_spark_coercion_mutation_e.py`. It calls `_left_to_right`, `_set_steps` and `_ansi_set_plan` directly, and runs the queries above in Spark SQL and Databricks SQL, against Spark 3.5's answers.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_coercion.py` | 126 | `_written_text_mix`'s `and` to `or` | Gives Spark's answer where the code doesn't: every UNION column is typed, so `true UNION ALL 1` stops and `1.5 UNION ALL 10L` is `decimal(21,1)` in Spark SQL (the bug above). The union tests (1307) still pass. |
| `spark_coercion.py` | 126 | the first `t == ("string",)` to `!=` | The same: every column with a value that isn't text is typed. |
| `spark_coercion.py` | 126 | the second `t != ("string",)` to `==` | Equivalent: it also types columns of text alone, and text alone gets no casts in either dialect. |
| `spark_coercion.py` | 650 | `not any(...) or all(...)` to `and` | Gives Spark's answer where the code doesn't: a Databricks SQL column of intervals and no text goes on to `_set_steps`, which stops on a day-time beside a year-month interval (the bug above). Other columns get the same answer. |
| `spark_coercion.py` | 650 | `t[0] == "string"` to `!=` | The same as the row above. |
| `spark_coercion.py` | 650 | `t[0] in ("string", "null")` to `not in` | Equivalent: a column of text and NULL then goes on to `_set_steps`, which plans no casts for it. |
| `spark_coercion.py` | 278 | `isinstance(...) and _interval_form(node)` to `or` | Equivalent: `kind_of` is then asked about more nodes, but it finds a kind only under an interval literal or make_dt_interval, which `_interval_form` looks for. Only time is lost, which the docstring says the check saves. |
| `spark_coercion.py` | 249 | `isinstance(n, exp.Anonymous) and n.name.upper() == ...` to `or` | Equivalent for the same reason: every node `find_all(exp.Anonymous)` gives is an Anonymous, so any function call counts, and `kind_of` still finds nothing where there is no interval. |
| `spark_coercion.py` | 538 | `_retype`'s `return node` to `return None` when nothing changes | Equivalent: each step in a value's row of casts changes its type (a decimal to the same decimal is still cast), so the early return is reached only by a single step from `_plan`, whose returned node nothing reads. A value that starts as NULL gets no steps. |
| `spark_coercion.py` | 508 | `_INT_NAMES[to[1]][1]` to `[0]` for DuckDB's name | Equivalent: `bigint` for `BIGINT`, and DuckDB reads type names in any case. |
| `spark_coercion.py` | 508 | `_INT_NAMES[to[1]][0]` to `[1]` for Spark's name | Equivalent: text is cast to a whole number only as a bigint (`_set_steps` makes every whole number with text a bigint), and for a bigint both names are `BIGINT`. |
| `spark_coercion.py` | 675 | `paths[i][-1] != common` to `paths[i][0]` | Equivalent: a type only widens, so the mutant adds only steps from a type to itself, which change nothing (a decimal is cast to the same decimal). |
| `spark_coercion.py` | 682 | `len(path) > 1` to `or`, to `> 0`, and to `>= 1` | Equivalent: the extra paths are a value with no steps (an empty list of casts), or a NULL's steps, which `_retype` leaves alone. |
| `spark_coercion.py` | 682 | `path[0][0] != "null"` to `path[1][0]` | Equivalent: a path's second type is a type the column takes, never NULL, so NULL's steps are kept, and `_retype` leaves a NULL alone. |
| `spark_coercion.py` | 707 | `range(1 << 30)` to `1 << 31` | Equivalent: only a set operation with more than 2^30 SELECTs would tell them apart. |
| `spark_coercion.py` | 607 | `len(ordered) > 2` to `>= 2` | Equivalent: a column of two SELECTs then goes through `_set_steps`, whose one pair gets `_plan`'s wider type, and its casts are skipped only where the type holds no text or decimal, which DuckDB widens to the same type. |
