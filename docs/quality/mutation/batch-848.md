# Mutation testing, batch 848

A targeted re-score of four modules, aimed at the code merged this week. This batch takes the mutants on the lines that these commits last changed:
- `spark_builtins_sql.py`, the Spark SQL built-in functions as DuckDB SQL:
  - d706f0afdb (#4000, WR-395) and 6446f678e4 (#3976, WR-386): array_remove reads the array first, then the value only when the array isn't NULL, each once (`_ARRAY_REMOVE`, `_array_remove`). A value a lambda's body can't hold is read beside the array.
  - b78957c20a (#3993, WR-970): timestamp_seconds, timestamp_millis and timestamp_micros are typed as Spark's timestamp, so a struct or map of one cast to text is written as Spark writes it (`_instant`).
  - 8e0d40600e (#3989, WR-393): explode_outer, posexplode_outer and inline_outer of a big argument bind it inside their UNNEST, not around it (`_with_args`, `_inside`).
  - a079fa5375 (#3983, WR-391): a to_date or try_to_date start or stop of a sequence is typed DATE, so the sequence counts by day (`text_date`, `_dated`).
  - 1d183be106 (#3973, WR-392): a rewrite keeps the mark that says it is still a text cast's argument, so maps built by map calls cast to text as Spark writes them.
- `spark_compat.py`, the PySpark API on DuckDB: c214bb6875 (#4003, WR-975) trims text before Column.cast reads it as a boolean, and 2c0bd7c474 (#3967, WR-931) reads a number cast to FLOAT too, so a double past FLOAT's range is Infinity. Both are in `_int_cast`.
- `engines/local_sql.py`, the local SQL engine: 3ca14fb446 (#4009, WR-979) passes `ansi` to `spark_coercions` for Databricks SQL, 089a155d25 (#4006, WR-977) and 3b3c2bf93e (#3996, WR-973) add the `bool_cast` and `to_json_or_duckdb` rewrites for Databricks SQL, and e6d6a6bc79 (#3982, WR-396) passes ANSI_ALIKE as `codes`.
- `databricks_builtins_sql.py`, the Databricks SQL built-in functions: a079fa5375 (#3983, WR-391) keeps the text cast's mark on a sequence's try_to_date start.

The modules' earlier pages:
- `spark_builtins_sql.py`: batch 796 at **100%** (5 of 1,078, targeted) and batch 800 at **100%** (8 of 1,084, targeted).
- `spark_compat.py`: batch 814 at **91.7%**, then **94.4%** (36 of 1,610, targeted), with 2 equivalent.
- `engines/local_sql.py`: batch 796 at **100%** (2 of 358, targeted); batch 826's one changed line held no mutants.
- `databricks_builtins_sql.py`: batch 796 at **66.7%** (6 of 1,404, targeted), with 2 equivalent.

The run was at `main` 52742f3 (2026-12-19), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No test was deselected: none of the files below reads `docs/`, `examples/` or `app/`.

The full test sets of these modules are slow, so each module ran the files that reach the changed code (found with grep): its own test, cov, edges, boundary, rescore, uncapped and mutation files, and the commits' own test files.
- `spark_builtins_sql.py`: test_spark_builtins_sql, its _boundary, _cov2, _cov3, _edges, _mutation and _uncapped files, test_databricks_array_remove_null_array_wr395, test_spark_array_remove_reads_array_wr386, test_spark_timestamp_from_text_wr970, test_spark_outer_generator_wr393, test_spark_sequence_forms, test_spark_map_text_wr392, test_spark_complex_text and test_spark_nested_decimal_text.
- `spark_compat.py`: test_spark_compat, its _boundary, _cov3, _edges, _rescore, _mutation, _mutation_b and _mutation_c files, test_spark_boolean_cast_trim_wr975, test_spark_float_literal_range and test_spark_text_of_values.
- `engines/local_sql.py`: test_local_sql_boundary, _cov20, _empty_cell, _errors, _mutation, _rescore, _results and _stop, test_engines_local_sql_mutation_b, and the WR files test_databricks_ansi_common_type_wr979, test_spark_boolean_cast_nested_binary_wr977, test_databricks_to_json_as_spark_wr973 and test_databricks_array_types_wr396.
- `databricks_builtins_sql.py`: test_databricks_builtins_sql_boundary, _cov2, _mutation and _mutation_b, and test_spark_sequence_forms.

Two kills were checked by hand on a mutated copy: mutant 1241 of `spark_compat.py` (`target is None` to `is not None` in `_int_cast`) fails a test in the module's earlier mutation and edge files, and mutant 914 of `spark_builtins_sql.py` (the kept text cast mark to False) fails test_spark_map_text_wr392 and test_spark_timestamp_from_text_wr970. The kills' times showed no late streak of quick kills. The "after" run reran the 8 survivors with `--only`, with the new files added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, and against each module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_builtins_sql.py` | the 15 files above (+ test_spark_builtins_sql_mutation_b) | 40 of 1,124, targeted (40 + 0) | 35 / 5 | **87.5%** | 35/40 → 39/40 | none | 39 / 1 | **97.5%** | 1 equivalent |
| `spark_compat.py` | the 11 files above (+ test_spark_compat_mutation_d) | 17 of 1,662, targeted (17 + 0) | 15 / 2 | **88.2%** | 15/17 → 17/17 | none | 17 / 0 | **100%** | none |
| `engines/local_sql.py` | the 13 files above (+ test_engines_local_sql_mutation_c) | 6 of 360, targeted (6 + 0) | 5 / 1 | **83.3%** | 5/6 → 6/6 | none | 6 / 0 | **100%** | none |
| `databricks_builtins_sql.py` | the 5 files above | 2 of 1,572, targeted (2 + 0) | 2 / 0 | **100%** | 2/2 → 2/2 | none | 2 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_builtins_sql.py**: `_with_args` binds a big argument inside an UNNEST only when every place the template reads it is inside the UNNEST's argument (`_inside`). The engine's own UNNEST templates read it only there, so no test reached the case where a place is outside it, and `_inside` could answer True for any node:
  - Line 121, `current is outer` to `is not`, and negated; line 124, `return False` to `return True`.
  - Line 89, `isinstance(tree, exp.Explode) and isinstance(tree.this, ...)` to `or`: any template would then be bound inside its first argument, and one that reads the argument outside it would not be bound at all.
  - → `test_spark_builtins_sql_mutation_b.py`. One test asks `_inside` directly; one binds a template that reads its argument in an UNNEST's `max_depth` too and checks it stays unbound; one checks that `fj_arg0 + fj_arg0` is bound as a whole.
- **spark_compat.py**: Column.cast of text to a whole number or a decimal (line 2770, `elif decimal is not None`, negated and swapped to `is None`). The test set cast columns to booleans, floats, doubles, dates and text, but no column to an int or a decimal.
  - → `test_spark_compat_mutation_d.py`: ' 1.9' is 1 as an int and 1.90 as a decimal(5,2), '1e2' is NULL and 100.00, and text that is no number is NULL, as Spark 3.5 answers.
- **engines/local_sql.py**: line 495, the `ansi` flag passed to `spark_decimal_types` (`dialect == "databricks"` to `!=`). No test ran a decimal past its type through a cell in both dialects.
  - → `test_engines_local_sql_mutation_c.py`: a sum of DECIMAL(38, 0) past its type is NULL in Spark SQL and stops with ARITHMETIC_OVERFLOW in Databricks SQL, as Spark answers with ANSI off and on.
- **databricks_builtins_sql.py**: nothing survived.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_builtins_sql.py` | 124 | `_inside`'s `return False` to `return None` | Equivalent: its only caller reads it as `not _inside(...)`, and None is false. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
