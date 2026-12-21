# Mutation testing, batch 870

A targeted score of the Spark SQL typing code merged this week. This batch takes every mutant on the lines that three commits last changed:
- fc8d3bf26 (#4085, WR-995): a number beside a text column, and arrays beside other values, typed as Spark types them. In `spark_branch_types.py`, `_kind` knows an array, map or struct as a "complex" kind, and `_complex_mix`, `_no_one_type` and the `INCOMPATIBLE_COLUMN_TYPE` code in `_set_types` stop a CASE, coalesce, nvl, nvl2 or a set operation that mixes one with another kind of value, as Spark does. In `spark_coercion.py`, Databricks SQL's `array()` with text casts each value once, to the type of them all, folded text first as Spark's `findWiderCommonType` folds it (`_strings_first`). `engines/local_sql.py` now runs `spark_branch_types` for Databricks SQL cells.
- df0f6bb04 (#4086, WR-1081): an interval written in a UNION, INTERSECT or EXCEPT beside text that a star gives (`SELECT *`, `t.*`). `_set_groups` no longer skips a set operation that holds a star; `_star_at`, `_mark_star_sides` and `_star_set_types` type the star's columns from a typed copy with the stars expanded when the query runs. A star inside a value (`count(*)`) no longer turns the typing off.
- 9df5898bc (#4089, WR-1020): `pmod` binds its dividend outside the lambdas of its check in `sql.py` (`_PMOD_CHECK`, `_pmod`), so SQL for nested `pmod` grows linearly on DuckDB 2.0, and `spark_decimals.READ_ONCE_MARKS` carries the new mark.

The latest page on `main` for `spark_coercion.py` is batch 858, which scored 90.5% before and 97.6% after (42 targeted mutants) and added `test_spark_coercion_mutation_d.py`, so this batch's file is `_e`. `spark_branch_types.py` was last scored in batch 807: **84.4%** before and **86.7%** after (45 targeted). `engines/local_sql.py` was last scored in batch 848.

The run was at `main` 80b411099 (2026-12-21), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 84 of `spark_coercion.py`'s 1049 mutants (115 lines) and 39 of `spark_branch_types.py`'s 368 (42 lines). The changed lines of `engines/local_sql.py` (4), `sql.py` (10) and `spark_decimals.py` (2) hold no mutants: they are imports, calls and SQL text. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set for `spark_coercion.py` was the commits' own files (test_spark_number_beside_text_wr995, test_spark_set_star_interval_wr1081), the files of the module's earlier commits (test_spark_interval_forms_wr996, test_databricks_union_text_wr987, test_databricks_text_branch_types, test_spark_interval_text_wr986, test_spark_interval_mixes_wr981, test_databricks_ansi_common_type_wr979, test_databricks_array_types_wr396), and the files that reach it (found with grep): test_spark_type_mixes, test_spark_coercion_mutation_b, _c and _d, test_spark_interval_coercion_cov48, test_spark_call_types_cov49 and test_spark_text_of_values. For `spark_branch_types.py` it was test_spark_number_beside_text_wr995, test_spark_branch_types, _cov8, _mutation_b, _mutation_c, _nested_sets, test_databricks_text_branch_types, test_spark_type_mixes and test_spark_call_types_cov49. None reads `docs/`, `examples/` or `app/`, so nothing was deselected.

Kills came within seconds each, with no late streak. Mutant 958 (line 225 of `spark_coercion.py` negated) and mutant 213 (line 349 of `spark_branch_types.py` negated) were run again by hand on a mutated copy: they fail test_spark_set_star_interval_wr1081 and test_spark_branch_types. The "after" run reran the 15 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_coercion.py` | the 16 files above (+ test_spark_coercion_mutation_f) | 84 of 1049, targeted (80 + 4) | 69 / 15 | **82.1%** | 67/80 → 74/80 | 2/4 → 3/4 | 77 / 7 | **91.7%** | 7 equivalent |
| `spark_branch_types.py` | the 9 files above | 39 of 368, targeted (39 + 0) | 39 / 0 | **100%** | 39/39 → 39/39 | none | 39 / 0 | **100%** | none |
| `engines/local_sql.py` | none run | 0 of 365 (4 lines, no mutants) | – | – | none | none | – | – | none |
| `sql.py` | none run | 0 of 2549 (10 lines, no mutants) | – | – | none | none | – | – | none |
| `spark_decimals.py` | none run | 0 of 864 (2 lines, no mutants) | – | – | none | none | – | – | none |

`spark_coercion.py` stays under 95% because its survivors are equivalent.

One bug was found, now WR-1087 (Dbx parity). The typing passes read a column's type from sqlglot, which gives the column that `LATERAL VIEW explode(...) e AS c` makes the type of the whole array (`ARRAY<STRING>`), not of one element. So a call or set operation with such a column beside another value is refused, naming `array<...>`, where Spark answers: in Spark SQL `SELECT coalesce(c, 1) FROM words LATERAL VIEW explode(array('a')) e AS c` stops where Spark gives `a`, and a UNION of an interval and such a column stops where Spark gives text. Since #4085 a UNION of a number and such a column stops too (`SELECT 1 AS x UNION ALL SELECT c FROM words LATERAL VIEW explode(array(2)) e AS c`, where Spark gives 1 and 2); before it, that query answered. The same column read through a subquery (`SELECT * FROM (SELECT explode(array('a')) AS c)`) is typed right. No test pins it.

### What the survivors were, and the tests that now kill them

- `_set_groups`:
  - Line 147, `return []` dropped (to `None`) when a set operation's side isn't a SELECT: `SELECT 'a' AS x UNION ALL (VALUES (1))` failed with a Python error. No test had VALUES in parentheses under a set operation (without the parentheses, sqlglot reads VALUES as `SELECT * FROM VALUES`).
- `_star_at`:
  - Line 171, `isinstance(e, exp.Column) and isinstance(e.this, exp.Star)` to `or`: every column was taken for a star, so in `SELECT n, INTERVAL '1' DAY AS x FROM (SELECT 1 AS n) UNION ALL SELECT 2, 'a'` the interval's column wasn't typed. Spark SQL wrote `1 day` where Spark writes `INTERVAL '1' DAY`, and Databricks SQL answered where Spark stops.
- `_mark_star_sides`:
  - Line 192, `t is not None and t[0] == "interval"` to `or`: a written value whose type isn't known as written (a column) beside a star failed with a Python error (`'NoneType' object is not subscriptable`). The tests' written values beside a star were all literals.
- `_star_set_types`:
  - Line 215, `validate_qualify_columns=False` to `True`: a column that can't be resolved yet, such as one of a table the same cell creates, made the typed copy fail, so the star's text wasn't typed and Spark SQL wrote `1 day`.
  - Line 225, `i < len(side.expressions)` to `<=`: a star that can't be expanded (a table the same cell creates) failed with an index error, and that dropped the typing of every other set operation in the statement too.
- `_strings_first`, Databricks SQL's `array()` with text, folded text first:
  - Line 790, `return shape` dropped; line 788, `order[1:]` to `order[0:]`; line 786, `t[0] == "string"` to `!=`: each fell back to folding the values left to right. `array(1, 2.5, '3')` was then `array<double>`, where Spark gives `array<decimal(21,1)>` ('3' with 1 is a bigint, and a bigint with 2.5 a `decimal(21,1)`). The tests had only values whose type is the same either way.
- → `test_spark_coercion_mutation_f.py`. It runs each query in Spark SQL and Databricks SQL, against Spark 3.5's answers.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_coercion.py` | 148 | `len(selects[0].expressions)` to `selects[1]` | Equivalent, as batch 858 said for this line (145 then): with a star the width is set again from `_star_at` below; without one, every SELECT has the same number of columns, and a set operation always has at least two SELECTs. |
| `spark_coercion.py` | 188 | `at < len(select.expressions)` to `<=` | Equivalent: the branch is reached only when a SELECT without a star is narrower than another SELECT's written columns. A star gives at least one column, so the real widths differ and DuckDB stops on the set operation either way. The mutant marks that SELECT as a star side, but its type for the column is then None, and the column is left as it was. |
| `spark_coercion.py` | 193 | `not intervals or not starred` to `and` | Equivalent: it marks a column's intervals with no star side, or star sides with no interval. `_star_set_types` types a column only for a number that both a value and a side carry, so neither is typed, and the marks are taken off. |
| `spark_coercion.py` | 208 | `_STAR_SIDE in n.meta` to `not in` | Equivalent: `sides` is only checked for being empty, and the typed copy finds the marked SELECTs by their own marks. The mutant goes on to the typed copy when marked values have no marked side, which `_mark_star_sides` never leaves, and then types nothing. |
| `spark_coercion.py` | 210 | `not values or not sides` to `and` | Equivalent, the same way round: values and sides are marked together, so one is empty only when both are, and with either empty nothing is typed. |
| `spark_coercion.py` | 216 | `quote_identifiers=False` to `True`, and `identify=False` to `True` | Equivalent: the typed copy is read only for its types, and quoting comes after the names are resolved. Mixed-case table and column names were tried. |

These are new lines, so no earlier batch's reason is withdrawn.
