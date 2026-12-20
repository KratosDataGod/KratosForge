# Mutation testing, batch 846

A targeted re-score of `sql.py`, the Spark SQL translation to DuckDB, aimed at the code merged since 2026-12-14. This batch takes every mutant on the lines that eight commits last changed:
- 2c0bd7c (#3967, WR-931): a number literal past FLOAT's range cast to FLOAT is Infinity, as Java's d2f gives (`_past_float`, `spark_double_cast`'s `float_from_double`).
- 1d183be (#3973, WR-392): a map built by a map call and cast to text keeps its argument mark.
- e75ac3c (#3988, WR-399): a double cast, make_date or next_day inside a struct or map cast to text is typed, so it is written as Spark writes it (`_dated`).
- 3b3a6c1 (#3997, WR-971): Databricks SQL's make_date of a date that doesn't exist stops with Spark's message (`_ANSI_MAKE_DATE`, `_inside_try`).
- aea0da2 (#3999, WR-972): Databricks SQL's next_day of a day name it doesn't know stops with ILLEGAL_DAY_OF_WEEK, and is NULL inside try() (`_next_day_sql`).
- c214bb6 (#4003, WR-975): text cast to a boolean is trimmed first, as Spark does (`spark_boolean_cast`).
- 089a155 (#4006, WR-977): binary cast to a boolean is refused by name, except inside try(), and text inside arrays, maps and structs cast to booleans is trimmed too (`spark_nested_boolean_cast`, `_text_to_boolean`, `text_key_to_boolean`).
- 3ca14fb (#4009, WR-979): only a map key that is text itself is refused as a boolean key.

The module's earlier pages: batch 7 at **72.0%** before and **96.0%** after (150 of 894), batch 176 at **77.7%**, then **94.4%** (kinds all, 1,513 of 1,513), batch 794 at **95.5%** (22 of 2,269, targeted), and batch 828, the latest, at **100%** (9 of 2,277, targeted).

The run was at `main` 52742f3 (2026-12-19), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 155 of the module's 2,459 mutants, on 209 lines. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The mutants were split into two `--only` runs side by side.

The full test set of `sql.py` is slow, so the run took 15 files that exercise the targeted code: the commits' own files (test_databricks_ansi_common_type_wr979, test_spark_boolean_cast_nested_binary_wr977, test_spark_boolean_cast_trim_wr975, test_databricks_next_day_names_wr972, test_databricks_make_date_errors_wr971, test_spark_typed_leaves_text_wr399, test_spark_map_text_wr392, test_spark_float_literal_range, test_spark_complex_text, test_spark_nested_decimal_text), test_spark_make_date_div_zero, test_databricks_cast_errors, test_spark_datetime, and the earlier mutation files test_sql_mutation and test_sql_mutation2 (474 tests). `test_spark_datetime.py::test_what_still_differs_is_listed_in_the_compatibility_docs` reads `docs/`, so it was deselected. One pass takes about 100 s. The "after" run reran the 35 survivors with `--only`, with the new file added.

One kill was run again by hand on a mutated copy: 2424 (`abs(number) >= _FLOAT_HALFWAY_PAST` to `>`) fails `test_in_a_notebook` for `CAST(3.4028235677973366e38 AS FLOAT)`.

The new tests pass on DuckDB 1.5.6 and 2.0.1, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql.py` | the 15 files above (1 test deselected) (+ test_sql_mutation_b) | 155 of 2,459, targeted (154 + 1) | 120 / 35 | **77.4%** | 119/154 → 142/154 | 1/1 → 1/1 | 143 / 12 | **92.3%** | 12 equivalent |

No bug was found on the targeted lines. One was found beside them, in the named_struct translation: a field name written as adjacent string constants, such as `named_struct('it''s', 1)`, stops with DuckDB's "Need named argument for struct pack". Spark joins the constants into one name (`its`), as this module already does for a plain constant (`SELECT 'it''s'` gives `its`), but sqlglot reads the name as empty text. `named_struct('it\'s', 1)` works.

### What the survivors were, and the tests that now kill them

All in `test_sql_mutation_b.py`.

- **Inside try()** (`_inside_try`, and make_date's `held is statement or _inside_try(held)`): next_day, make_date and a binary cast to a boolean are written without their ERROR() inside try(), since DuckDB 2's TRY refuses a volatile function. DuckDB 1.5.6's TRY swallows the ERROR(), so the answer was NULL either way and no test saw a mutant that dropped the check. The test reads the written SQL: the error text is there outside try(), and gone inside try() and inside a coalesce inside try().
- **A map's array values, and a struct's array field, cast to booleans** (`depth + 1` to `depth - 1`, and the map value's source type read from the key): the lambda name `kf_bool-1` doesn't bind, and the value cast as the key's type doesn't trim. The tests cast `map('a', array(' true', 'no '))` and `named_struct('a', array(' y', 'f '))` on both dialects.
- **A struct target field with a quote in its name** (`chr(39)` and `* 2` in the field name's escape): ``CAST(named_struct('a', ' y') AS STRUCT<`b'c`: BOOLEAN>).`b'c` `` is true.
- **spark_boolean_cast refuses binary by default**: the DataFrame API's cast("boolean") calls it with no `refuse_binary`. The test runs its SQL on a BLOB and on `' true'`.
- **spark_double_cast's `float_from_double` is off by default**: `CAST(CAST(16777217 AS DECIMAL(20,0)) AS DOUBLE)` is 16777217.0, not the FLOAT 16777216.
- **Only a boolean cast trims a constant**: `CAST(' yes' AS STRING)` keeps its space, and `hex(CAST(' true' AS BINARY))` is `2074727565`.
- **Types that don't line up** (`_text_to_boolean`, `text_key_to_boolean`, `_past_float`): no type, a struct against an array, and an array of text against an array of ints read no text as a boolean, and only a number literal Python can read can be past FLOAT's range. These assert `is False`, which also kills the mutants that return None for False.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql.py` | 413 | `_inside_try`'s final `return False` to `return None` | Equivalent: every caller reads it as a truth value (`not _inside_try(...)`, `if`), and None is false. |
| `sql.py` | 2078 | `spark_nested_boolean_cast`'s `depth=0` to `depth=1` | Equivalent: the depth only names each level's lambda (`kf_bool0`, `kf_bool1`); starting at 1 gives other names that are still unique. |
| `sql.py` | 2079 | `spark_nested_boolean_cast`'s `refuse_binary=True` to `False` | Equivalent: no caller uses the default. `spark_complex._boolean_cast` and the function's own recursion always pass it. |
| `sql.py` | 2089, 2092, 2093, 2099 | `depth + 1` to `depth + 0` for an array element, a map key, a map value and a struct field | Equivalent: the inner lambda's parameter then has the outer one's name and hides it, and the inner body reads only its own parameter. Checked on DuckDB 1.5.6 and 2.0.1 with arrays of arrays, arrays as map keys and arrays inside structs. |
| `sql.py` | 2044, 2060, 2096 | `zip(..., strict=True)` to `strict=False` | Equivalent: each zip comes after a check that the two types have the same number of parts. |
| `sql.py` | 2681 | `kind in _NESTED_CASTS and any(... == BOOLEAN ...)` to `or` | Equivalent: a scalar cast to BOOLEAN that reaches it has a source that isn't text, so `spark_complex._boolean_cast` finds no text (or binary) read as a boolean and leaves the cast as it was. Checked with ints, decimals, dates, NULL and binary, in and out of try(). |
| `sql.py` | 2681 | `t.this == BOOLEAN` to `!=` | Equivalent: every nested cast is then marked, but `_boolean_cast` leaves one with no boolean in it as it was. Checked with nested casts to INT, DOUBLE, STRING and BIGINT, under a text cast, size, typeof and to_json. |
