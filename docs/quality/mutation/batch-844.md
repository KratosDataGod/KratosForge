# Mutation testing, batch 844

A targeted re-score of `spark_complex.py`, aimed at the code merged since 2026-12-14. `spark_complex.py` holds Spark's arrays, maps and structs once a statement's tables are bound: it works out the types sqlglot can't, and writes the fixes that need them. This batch takes the mutants on the lines that nine commits last changed:
- 089a155 (#4006, WR-977): boolean casts of binary, and of text inside arrays, maps and structs, as Spark (`mark_boolean_cast`, `_boolean_cast`, and the stand-ins in `_complex_types`).
- 1b93e1a (#4005, WR-976): a map lambda that builds a new array is typed as Spark types it: array_append and the rest, `+`, `-`, `*` and `/`, and Databricks' DIVIDE_BY_ZERO CASE (`_value_type`, `_wider`, `_stops`, and `_ANSI_TYPES` for ANSI's float with a whole number).
- 4131bb8 (#4002, WR-974): a map from transform_values or transform_keys takes the text pass's type where the first left a part unknown (`_unknowns`).
- 3b3c2bf (#3996, WR-973): Databricks SQL's to_json writes its argument as Spark does, and keeps DuckDB's where the type can't be worked out (`to_json_or_duckdb`).
- e63e211 (#3994, WR-397): explode_outer of a map built by map_concat (`OUTER_ARG` in `_put`).
- 5148e83 (#3986, WR-394): a value DuckDB already writes as Spark does is cast as a plain VARCHAR inside nested text casts.
- a079fa5 (#3983, WR-391): a to_date or try_to_date start or stop of a sequence counts by day (`_sequence_end_type`).
- 1d183be (#3973, WR-392): maps built by map calls cast to text as Spark writes them (`_ARG` kept by `_put`, map arguments in `worked_out`).
- b73f45b (#4012, WR-980): an array of dates and timestamps cast to STRING is written as Spark writes it (`_wider` of two arrays and of two datetimes).

The module's latest page is batch 828 (14 of 670, targeted): every mutant was killed, **100%**. Before it, batch 800 scored **93.2%** (44 of 590, targeted), with 3 equivalent.

The run was at `main` 52742f3 (2026-12-19), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 166 of the module's 890 mutants (210 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The mutants were split into two `--only` runs side by side.

The module's full test set is slow, so the run took the 16 files that exercise these lines: the files that came with the nine commits (test_spark_boolean_cast_nested_binary_wr977, test_spark_map_lambda_built_arrays_wr976, test_spark_map_lambda_text_wr974, test_databricks_to_json_as_spark_wr973, test_spark_outer_generator_of_built_map_wr397, test_spark_nested_text_wr394, test_spark_sequence_forms, test_spark_map_text_wr392, test_spark_complex_text, test_spark_nested_decimal_text, test_spark_date_timestamp_array_text_wr980) and test_spark_complex_mutation, _b, _c, _d and _e (590 tests). None of them reads `docs/`, `examples/` or `app/`, so nothing was deselected. One pass takes about 105 s. A kill was run again by hand on a mutated copy: 822 (the `/` branch's `DOUBLE if all(...) else None` negated) fails `test_a_division_of_whole_numbers_floats_or_doubles_is_a_double`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_complex.py` | the 16 files above (+ test_spark_complex_mutation_f) | 166 of 890, targeted (165 + 1) | 150 / 16 | **90.4%** | 149/165 → 162/165 | 1/1 → 1/1 | 163 / 3 | **98.2%** | 2 equivalent, 1 behind a bug |

Three bugs were found. None is pinned by a test, and no engine code was changed.
- Databricks SQL types shiftleft, shiftright and shiftrightunsigned of an int as a bigint. `typeof(shiftleft(CAST(5 AS INT), 1))` is `bigint`, where Databricks gives `int`, and `shiftleft(CAST(1 AS INT), 30) * 4` gives 4294967296, where Databricks stops with an overflow. The engine's Databricks SQL kinds for `spark_complex_types` leave out `int_shift`, which Spark SQL's have. In Spark SQL the same product stops with DuckDB's INT32 overflow, where Spark (ANSI off) wraps to 0.
- An array of structs built in a lambda, with a field sqlglot can't type, is cast to text as DuckDB writes it. `CAST(transform(array(1, 2), x -> named_struct('a', x, 'b', x % 2)) AS STRING)` gives `[{'a': 1, 'b': 1}, {'a': 2, 'b': 0}]`, where Spark gives `[{1, 1}, {2, 0}]`. The compatibility page says such a cast is refused by name.
- A decimal divided inside a lambda is cast to text as DuckDB's double. `CAST(transform(array(1.5BD, NULL), x -> x / 2) AS STRING)` gives `[0.75, NULL]`, where Spark's quotient is a decimal(7,6), `[0.750000, null]`. The same division outside a lambda is right here, and `+` or `*` with a decimal in that place is refused by name.

### What the survivors were, and the tests that now kill them

All of them now die in `test_spark_complex_mutation_f.py`.
- **`_wider`**: an int with text, or with a decimal, has no wider type (it returns None; with `and` swapped to `or` it reached `max` and raised). A date with a timestamp is that timestamp, and only a zone makes it TIMESTAMPTZ. ANSI's float with a whole number is untyped, but a float with a double stays a double. With ANSI off by default (Spark SQL's coercions read `_value_type` outside `spark_complex_types`), a float with an int is a float.
- **`_value_type`**: `/` of whole numbers, floats or doubles is a DOUBLE, and with a decimal is untyped. `+`, `-` and `*` of the same decimal or text are untyped, though an array function keeps them (the `arithmetic=True` flag).
- **`_stops`**: only an ERROR call stops; another call, or a column named `error`, doesn't.
- **`_unknowns`**: no type counts as more unknown parts than any (infinity, not None).
- **`_sequence_end_type`**: a TRY_CAST end has its target's type (Databricks' try_to_date).
- **`_complex_types` when no type can be worked out**: Spark SQL refuses a to_json by name; Databricks SQL keeps DuckDB's to_json; a size is left as it was. With `to_json_or_duckdb`, a mark of a kind not asked for (a size) stays for a later pass.
- **`spark_complex_types`' `ansi`**: Databricks SQL's element_at past the end stops (INVALID_ARRAY_INDEX_IN_ELEMENT_AT); Spark SQL's gives NULL. test_spark_element_at_bounds kills this one too, but it was not among the files run.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_complex.py` | 1210 | `_boolean_cast`'s default mode `("ansi", True)` to `("ansi", False)` | Equivalent: `_boolean_cast` runs only for a `bool_cast` mark, and `mark_boolean_cast`, the only place that sets one, always sets the mode, so the default is never read. |
| `spark_complex.py` | 679 | `node.expressions[1:]` to `[0:]` in an array's element type | Equivalent: the first element is widened with itself first, and `_wider` of a type with itself is that type (text with text is VARCHAR, the same string type). |
| `spark_complex.py` | 373 | `typed.is_type(*_COMPLEX) and not any(... UNKNOWN ...)` to `or` | Not equivalent, but it survives only because of the second bug above: it keeps an array of structs with an UNKNOWN field, which is then written as Spark writes it. A test of the right answer would fail on `main`. |
