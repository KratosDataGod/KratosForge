# Mutation testing, batch 858

A targeted score of `spark_coercion.py`, aimed at the code merged this week. The module gives the values of a Spark SQL call one type as Spark does, or stops by name where Spark finds none. This batch takes every mutant on the lines that one commit last changed:
- cf9b1c4762 (#4031, WR-986): an interval beside text in a UNION, INTERSECT or EXCEPT column, and an interval compared with text. In Spark SQL a UNION column of an interval and text is text, written as Spark writes the interval (`INTERVAL '1' DAY`); Databricks SQL stops on it (`INCOMPATIBLE_COLUMN_TYPE`). Both dialects stop on `=`, `<` and the other comparisons of an interval and text (`BINARY_OP_DIFF_TYPES`). This is `_written_interval`, `_set_groups`, the `_COMPARE` kind in `_groups`, `_ansi_check` and `_plan`, and `_ERROR_CLASS` in `_refuse`.

#4031 also changed 3 lines of `sql.py` (an interval array cast to text stops by name). Those lines hold no mutants.

The latest page for the module is batch 850, which scored 66.2% before and 74.6% after on other lines and added `test_spark_coercion_mutation_c.py`. Batch 840 (77.3% → 98.5%) added `_b`, so this batch's file is `_d`. Batch 850 left all 14 mutants of `_has_interval` as equivalent because nothing called it. #4031 calls it again from `_written_interval`, but its lines were last changed by #4009, so they are not among #4031's lines. They were run as well, in a row of their own.

The run was at `main` c3804c5af (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 42 of the module's 825 mutants (54 lines), and the 14 of `_has_interval` (3 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was the commit's own file (test_spark_interval_text_wr986) and the earlier tests of the module: test_spark_interval_mixes_wr981, test_databricks_ansi_common_type_wr979, test_spark_type_mixes, test_spark_coercion_mutation_b and test_spark_coercion_mutation_c. None reads `docs/`, `examples/` or `app/`, so nothing was deselected.

Kills came within a few seconds each, with no late streak. Mutant 709 (`_has_interval(t[2])` to `t[3]`) was run by hand on a mutated copy: a UNION of map columns fails with "tuple index out of range". The "after" run reran the 9 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_coercion.py` | the 6 files above (+ test_spark_coercion_mutation_d) | 42 of 825, targeted (42 + 0) | 38 / 4 | **90.5%** | 38/42 → 41/42 | none | 41 / 1 | **97.6%** | 1 equivalent |
| `spark_coercion.py`, `_has_interval` | the same | 14 of 825, targeted (14 + 0) | 9 / 5 | **64.3%** | 9/14 → 14/14 | none | 14 / 0 | **100%** | none |
| `sql.py` | none run | 0 of 2505 (3 lines, no mutants) | – | – | none | none | – | – | none |

One bug was found, now WR-1081 (Dbx parity). `_set_groups` types a set operation's columns only when no SELECT under it holds a star, and it looks for a star anywhere inside each expression, so the star of `count(*)` or of a qualified `t.*` in another column counts too. Then an interval beside text goes back to DuckDB's own handling: in Spark SQL `SELECT INTERVAL '1' DAY AS x, count(*) AS n UNION ALL SELECT 'a', 1` gives `1 day` where Spark gives `INTERVAL '1' DAY`, and Databricks SQL answers where Spark stops (`INCOMPATIBLE_COLUMN_TYPE`). Without the `count(*)` column both dialects answer as Spark does. No test pins it.

### What the survivors were, and the tests that now kill them

- `_set_groups`:
  - Line 129, `left is not None and right is not None` to `or`: a set operation with one SELECT that has a star (`SELECT * FROM ...`) beside one that has none failed with a Python error (`None + list`). No test had a star under a set operation.
  - Line 130, `isinstance(query, exp.Select) and not any(...)` to `or`, and `isinstance(e, exp.Star) or e.find(exp.Star)` to `and`: a SELECT with a star was paired with the other SELECTs by written position. A star's width isn't known as written, so the third column of one SELECT was paired with the second of another. (The answer happened to stay the same, as the star's type is unknown and such a group is left alone; the test asks `_set_groups` directly. With `count(*)` in another column the two mutants give Spark's answer, as they type the column the bug above leaves alone; the test doesn't pin that case.)
- `_has_interval`, which now decides whether a comparison or a UNION column is typed:
  - Line 277, `t[0] == "interval"` to `!=`: an interval literal compared with a text column, or beside a text column in a UNION, was not typed. The tests had only text literals, and the mutant still caught those, as the text then counted as an interval.
  - Line 277, `_has_interval(t[1])` to `t[0]` for arrays: a UNION of `array(INTERVAL '1' DAY)` and `array('a')` was not typed, so Spark SQL wrote `1 day` and Databricks SQL didn't stop.
  - Line 278, `t[2]` to `t[3]` for maps: a UNION column of maps (a cast to `MAP<STRING, INT>`) failed with "tuple index out of range".
  - Line 278, the map's key `or` value to `and`, and `t[1]` to `t[0]`: no written value has a map type that holds an interval (a map's type comes only from a cast, and a cast to an interval type is typed as "other"), so only a direct call reaches them.
- → `test_spark_coercion_mutation_d.py`. It asks `_has_interval` and `_set_groups` directly, and runs the star, text column, array and map queries in Spark SQL and Databricks SQL, against Spark 3.5's answers.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_coercion.py` | 145 | `range(len(selects[0].expressions))` to `selects[1]` | Equivalent: the line above returns early unless every SELECT has the same number of columns, and a set operation always has at least two SELECTs, so `selects[1]` exists and has the same length. |

Batch 850's reason for `_has_interval`'s 14 mutants ("nothing calls it") is withdrawn: #4031 calls it again, and all 14 are now killed.
