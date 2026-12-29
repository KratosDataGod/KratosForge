# Mutation testing, batch 866

A targeted re-score of three modules, aimed at the code merged since 2026-12-14. This batch takes every mutant on the lines that two commits last changed:
- b1bc6742d (#4045, WR-988, WR-989): Databricks SQL stops on a zero divisor inside another division, such as `(i / z) / 1.0`, and in `pmod(7, 0)`. Before, the outer check held a copy of the inner division, so `7 / 0` was Infinity, and pmod's own `%` was never checked. Now `_ansi_divisions` and the new `_pmod` in `sql.py` leave a placeholder CASE, and `_read_once_forms`, called from `duckdb_sql`, writes each one out last. It reads the dividend and the divisor once each, so the SQL grows linearly however deep divisions nest. In `spark_decimals.py`, `_operands` reads through pmod's check, and `_retype` keeps the read-once marks (`READ_ONCE_MARKS`) on an operand it rewrites.
- 6ffd903da (#4060, WR-937..939): months_between counts each time of day in whole seconds, as Spark does (`spark_substring` in `sql.py`, a change inside text only). A double function inside round, bround, ceil or floor is still a double to it (`_gives_double` and `_rewrite` in `spark_builtins_sql.py`; `_retype` and `_float_kind` in `spark_decimals.py`), so `ceil(rint(x))` is Spark's BIGINT. Text Spark reads as a timestamp or date that DuckDB's cast doesn't, such as `'2024-02'`, `'2024-02-01 10'`, a `'+'` before the year, and spaces around it, is read as Spark reads it (`spark_stamp_text`, `spark_date_text`, `spark_stamp_text_sql`, `spark_ansi_date_cast` and the cast branches of `spark_integer_casts` in `sql.py`). Databricks SQL stops on a date it can't read with Spark's CAST_INVALID_INPUT.

The modules' earlier pages:
- `sql.py`, the Spark SQL translation to DuckDB: batch 846, the latest, at **77.4%** before and **92.3%** after (155 of 2,459, targeted), with 12 equivalent.
- `spark_decimals.py`, Spark's decimal result types on this PC: batch 504, the latest, at **84.0%** before and **93.3%** after (150 of 597).
- `spark_builtins_sql.py`, the Spark SQL built-in functions as DuckDB SQL: batch 848, the latest, at **87.5%** before and **97.5%** after (40 of 1,124, targeted), with 1 equivalent.

The run was at `main` 7b1cdaca1 (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 100 of `sql.py`'s 2,549 mutants (on 187 lines), 16 of `spark_decimals.py`'s 864 (on 17 lines) and 8 of `spark_builtins_sql.py`'s 1,132 (on 15 lines). All are point mutants; the lines hold no boundary mutant. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder.

The test sets:
- `sql.py`: the commits' own files (test_databricks_divide_zero_wr988, test_spark_double_rounding_types, test_spark_months_between_seconds, test_spark_partial_timestamp_text), test_spark_decimal_rules, test_spark_ansi, test_databricks_cast_errors, test_spark_make_date_div_zero, test_spark_integer_casts, test_spark_double_rounding, test_spark_datetime, and the earlier mutation files test_sql_mutation, test_sql_mutation2 and test_sql_mutation_b. `test_what_still_differs_is_listed_in_the_compatibility_docs` in test_spark_datetime and in test_spark_decimal_rules reads `docs/`, so both were deselected.
- `spark_decimals.py`: test_databricks_divide_zero_wr988, test_spark_double_rounding_types, test_spark_double_rounding, test_spark_decimals_mutation, test_spark_decimals_mutation2, test_spark_decimals_mutation_b, test_spark_decimal_types, test_spark_decimal_rules (its `test_what_still_differs_is_listed_in_the_compatibility_docs` deselected, as it reads `docs/`), test_spark_decimals_cov3, test_spark_decimals_boundary and test_spark_ansi.
- `spark_builtins_sql.py`: test_spark_double_rounding_types, test_spark_builtins_sql_mutation, test_spark_builtins_sql_mutation_b, test_spark_math_values, test_spark_builtins_sql and test_spark_double_rounding.

The "after" runs reran the survivors with `--only`, with the new files added. One kill was run again by hand on a mutated copy: 2196 (`k != key and k in part.meta` to `or` in `_read_once_forms`) fails test_databricks_divide_zero_wr988 for `(i / z) / 1.0`.

The new tests pass on DuckDB 1.5.6 and 2.0.1, on sqlglot 30.23 and 30.27, and against the modules as `ast.unparse` writes them.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql.py` | the 14 files above (2 tests deselected) (+ test_sql_mutation_c) | 100 of 2,549, targeted (100 + 0) | 88 / 12 | **88.0%** | 88/100 → 95/100 | none | 95 / 5 | **95.0%** | 5 equivalent |
| `spark_decimals.py` | the 11 files above (1 test deselected) (+ test_spark_decimals_mutation_c) | 16 of 864, targeted (16 + 0) | 15 / 1 | **93.8%** | 15/16 → 16/16 | none | 16 / 0 | **100%** | none |
| `spark_builtins_sql.py` | the 6 files above (+ test_spark_builtins_sql_mutation_c) | 8 of 1,132, targeted (8 + 0) | 5 / 3 | **62.5%** | 5/8 → 8/8 | none | 8 / 0 | **100%** | none |

No bug was found.

### What the survivors were, and the tests that now kill them

- **sql.py** (`test_sql_mutation_c.py`):
  - **A '+' before the year of a full date** (`spark_date_text`'s last `return`, its `trimmed != text` test, and the `[1:]` that drops the '+'): the tests read `'2024-02'` and `' 2024 '` but never a whole date with a '+'. `CAST('+2024-02-03' AS DATE)`, `DATE '+2024-02-03'` and `CAST('+2024-02-03 ' AS DATE)` are now 2024-02-03 in both dialects. DuckDB's own cast refuses the '+'.
  - **A '+' before the year of a full timestamp** (`spark_stamp_text`'s `[1:]`): `CAST('+2024-02-03 10:30:00' AS TIMESTAMP)` is 2024-02-03 10:30 in both dialects. The test also reads both helpers directly: they give None for text DuckDB already reads.
  - **A read-once form that lost its mark** (`_read_once_forms`' `raise`, and its `or` to `and`): without the check, the form went on and stopped with an IndexError rather than the named ValueError. The tests build pmod's CASE with its divisor's mark taken off, and with no operation at all, and expect "can't write a division or pmod here".
- **spark_decimals.py** (`test_spark_decimals_mutation_c.py`): `_float_kind`'s new check of a rewrite's own type, `and` to `or`, read `.this` of None for any node with no such type. The decimal pass then gave up, so the query kept DuckDB's types. Nothing tested a whole number rounded to places: `ceil(5, 1)` is now pinned, as the module types it today, as `decimal(11,0)` 5, and `floor(c, -1)` of a BIGINT 15 as `decimal(21,0)` 10, in both dialects. With the mutant both were DOUBLE.
- **spark_builtins_sql.py** (`test_spark_builtins_sql_mutation_c.py`): the type check in `_rewrite` and `_gives_double` (`and` to `or` twice, `in` to `not in`). Each typed some rewrites of whole-number functions as DOUBLE, and no test read one that way. An array, map or struct of one cast to text then wrote it as a double. The tests cast `array(crc32('a'))` (`[3904355907]`, not `[3.904355907E9]`), `map('k', positive(5))` (`{k -> 5}`), `named_struct('a', upper('ab'), 'b', factorial(5))` (`{AB, 120}`) and `named_struct('a', expm1(0D))` (`{0.0}`) to text in both dialects.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql.py` | 383 | `_read_once_forms`' `not isinstance(...) or not any(placeholder ...)` to `and` | Equivalent: a statement with no placeholder is then copied and given back unchanged, so the SQL is the same. The later passes in `duckdb_sql` then act on the copy rather than the caller's tree, and give the same text. |
| `sql.py` | 2299 | `spark_ansi_date_cast`'s `stop=True` to `False` | Equivalent: no caller uses the default. Its only caller, `spark_integer_casts`, always passes `stop=not _inside_try(node)`. |
| `sql.py` | 315 | `_placeholder(written, _PMOD_CHECK) and isinstance(default, exp.Mod)` to `or` | Equivalent: it also marks a CASE's `ELSE a % b` that isn't pmod's. A `%` the query wrote is already marked by `_mark_divisions`, and the templates' own `%` (conv's, date_format's `h`) divide by a constant that is never 0, so their checks never stop. Checked by hand: `conv('-5', 10, 16)`, `conv('-5', 10, -16)` and `date_format(..., 'h K')` give the same answers in Databricks SQL. |
| `sql.py` | 404, 410 | `zip(..., strict=True)` to `strict=False` | Equivalent: `fields`, `keys`, `reads` and `operands` are all built from the same list of fields, so each pair has the same length. |
