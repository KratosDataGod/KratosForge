# Mutation testing, batch 878

A targeted score of `spark_functions_more.py` and a re-score of `spark_compat.py`, aimed at #4077 (WR-1051, commit 5f1caa06e). `spark_functions_more.py` is new. It adds the PySpark functions that DuckDB's Spark API lacks (create_map, make_date, try_divide, to_char, pmod, the regr_ aggregates and about 80 more) to notebook F. Each one is built as the Spark SQL call of the same name and goes through the same Spark SQL translation a `spark.sql` cell gets, so the DataFrame function answers, and is named, as the SQL function is on this PC. A column the translation reads more than once is read once through a lambda; a window or aggregate column, which can't go in a lambda, is pasted in at each place, and a call whose SQL then passes 100,000 characters stops by name. In `spark_compat.py`, #4077 changed three places: `install` puts the new functions on F, `_install_java_regex` leaves their int-typed answers alone, and the lambda pattern that reads DuckDB's `(lambda x: ...)` also takes a quoted name such as `"=t"`.

The module's earlier pages: `spark_functions_more.py` has none. `spark_compat.py` was last scored in batch 848 at **88.2%**, then **100%** (17 of 1,662, targeted), with none left.

The run was at `main` 5f1caa06e (2026-12-27), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: all 133 of `spark_functions_more.py`'s mutants, and the 6 of `spark_compat.py`'s 1,691 on the 9 lines #4077 last changed. The new lambda pattern holds no mutant (it is text). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. No test was deselected: none of them reads `docs/`, `examples/` or `app/`.

The test set was #4077's own file, test_spark_functions_more, for both modules, plus test_spark_compat for `spark_compat.py`. Mutant 47 of `spark_functions_more.py` (the boolean literal's `true if value` negated) was run again by hand on a mutated copy, and it fails `test_a_python_boolean_in_a_literal_slot_is_that_boolean`. The kills' times showed no late streak of quick kills. The "after" run reran the survivors with `--only`, with the new files added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against each module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_functions_more.py` | test_spark_functions_more (+ test_spark_functions_more_mutation_b) | 133 of 133, whole module (130 + 3) | 111 / 22 | **83.5%** | 110/130 → 116/130 | 1/3 → 3/3 | 119 / 14 | **89.5%** | 14 equivalent |
| `spark_compat.py` | test_spark_functions_more, test_spark_compat (+ test_spark_compat_mutation_e) | 6 of 1,691, targeted (6 + 0) | 4 / 2 | **66.7%** | 4/6 → 5/6 | none | 5 / 1 | **83.3%** | 1 equivalent |

Both modules stay under 95% because their survivors are equivalent. Most of `spark_functions_more.py`'s are guards its own comment calls defensive, or fallbacks no call reaches today.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_functions_more.py**:
  - A parameter's `optional` default, `False`, to `True`: every parameter became optional, so `F.make_date("y", "m")` no longer stopped on the missing day, and a None where a column goes was left out of the call. No test read a required parameter's default.
  - A Python value in a literal slot (map_contains_key's value) went in untested. `"true" if value else "false"` negated, or the boolean's `return` dropped, gives the wrong boolean or a different spelling. The tests check the answers and Spark's column names for a text, a number and both booleans.
  - The size cap. `_PASTED_CAP` 100000 to 100001, `len(duck) > _PASTED_CAP` to `>=`, and the "read more than once" test `count > 1` to `> 0` or `>= 1` all survived: the earlier tests stop far past the cap and never put a long column in once. One test now builds a try_divide whose SQL is exactly 100,000 characters (it runs) and 100,001 (it stops by name); the dividend's name sets the length a character at a time. Another puts a column longer than the cap in replace's search text, which is read once, and checks it runs.
  - `_inline`'s `m.group(2)`, the `2.5::DOUBLE` form DuckDB 2.0 writes a raw constant in, to `m.group(3)`. DuckDB 1.5.6 never writes that form, so the test hands `_inline` a column whose expression prints in each of the four forms, and checks the call answers and is named as a double.
  - → `test_spark_functions_more_mutation_b.py`.
- **spark_compat.py**: `getattr(..., "_fd_named", False)` to `True` in `_install_java_regex`. DuckDB's own length, octet_length, instr and levenshtein then kept their BIGINT answer, where Spark's is an int. No test in the set checked their type.
  - → `test_spark_compat_mutation_e.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_functions_more.py` | 128 | `_literal`'s `return "NULL"` dropped | Equivalent: the fall-through, sqlglot's `exp.convert(None).sql("spark")`, is `NULL` too. |
| `spark_functions_more.py` | 140 | `_HOLE`'s `token_hex(8)` to `token_hex(9)` | Equivalent: only the random part's length changes. |
| `spark_functions_more.py` | 157 | `text.upper() if text.isalpha() else text` negated | Equivalent: the text is a constant DuckDB wrote (a number, NULL, TRUE or FALSE). Spark SQL reads either case the same, and the column's name is made by `column_name`, which writes `true` and `NULL` its own way. |
| `spark_functions_more.py` | 178 | `_spark_call`'s `eager=True` default to `False` | Equivalent: its only caller, `_make`, always passes `eager`. |
| `spark_functions_more.py` | 200 | the call's nonce `token_hex(8)` to `token_hex(9)` | Equivalent: only the random part's length changes. |
| `spark_functions_more.py` | 220 | `literal.is_string and literal is not shown` negated, `and` to `or`, and `is not` to `is` | Equivalent: turning a string literal into a bare word only matters to the fallback `spark_sql.spark_name`. For every function here, `spark_sql_names.column_name` names the call, and it already drops a string literal's quotes (checked for every function in SPECS, with text and column arguments). |
| `spark_functions_more.py` | 241 | `_bindable`'s `return False` on a sqlglot ParseError dropped (None) | Equivalent: its caller reads it as a condition, and None is false. |
| `spark_functions_more.py` | 241 | the same `return False` to `True` | Not reached: no column found whose DuckDB SQL sqlglot can't read (`_readable` first rewrites DuckDB's lambdas). The guard is one the code's comment calls defensive. |
| `spark_functions_more.py` | 217 | `fn_name or text.split("(", 1)[0]` to `and`, `[0]` to `[1]`, and `1` to `0` | Equivalent: `_make`, the only caller, always passes `fn_name`, so the fallback is never read. |
| `spark_functions_more.py` | 293 | `sql_name == "elt" or sql_name.startswith("try_")` to `and` (every call eager) | Equivalent today: in each of these translations a column read more than once is read on every row (try_divide's divisor in its WHEN, try_element_at's array in its typeof, elt's index in each WHEN), and none catches an error, so reading it once outside gives the same rows and errors. A value column, the one a branch may skip, is read once and never bound. |
| `spark_compat.py` | 2904 | `not hasattr(F, name) and name not in FUNCTIONS` to `or` | Equivalent: no name in SPECS is on DuckDB's F or in FUNCTIONS (checked on DuckDB 1.5.6 and 2.0.1), so both sides are true for every name. On a second `install` the mutant puts a fresh copy of the same function on F. |
