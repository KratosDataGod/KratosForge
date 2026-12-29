# Mutation testing, batch 618

A re-score of `sql_dialects.py`, which lists the SQL dialects the SQL query page knows and which of them run on this PC, and wraps sqlglot's parse so that its crashes on odd text become plain parse errors: key and value calls with an odd number of arguments, queries nested too deeply, numbers it can't read, stops inside sqlglot itself, and Spark calls missing an argument. It was last scored in batch 3 at **100%** (27 of 27, point mutants only), with nothing left. Since that run's `main` (e26ff6876, 2026-11-12), three commits changed it: #2944 (product data evening check), #3089 (fuzz the Spark SQL parser; refuse deep, slow and malformed queries by name) and #3247 (fuzz Snowflake, Databricks and DuckDB SQL text; refuse odd input by name). Nearly all of the module is new since batch 3. It grew from 27 to 82 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. This is the module's first run with boundary mutants. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 82 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 3's: test_parse_errors_plain, test_safe_parse_readers, test_snowflake_sql_variadic and test_sql_editor. None of them reads `docs/`, `examples/` or `app/`. There is no `test_sql_dialects*` mutation, re-score or uncapped file on `main`. The new code's tests are in other files, so 52 mutants survived this set. Six test files on `main` that test the new code were then run on those 52 (in brackets in the table): test_sql_dialects_cov4, test_deep_nesting, test_sql_nul_guard, test_snowflake_databricks_sql_fuzz, test_sql_literal_nul_fuzz and test_spark_sql_fuzz. They killed 43. New tests were written for the other 9, less 1 that is equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql_dialects.py` | the 4 files of batch 3 (+ the 6 files above, test_sql_dialects_mutation_b) | 82 of 82 (79 + 3) | 30 / 52 | **36.6%** | 30/79 → 79/79 | 0/3 → 2/3 | 81 / 1 | **98.8%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **sql_dialects.py**:
  - Thirteen calls named like a type, one inside another, are refused as too deep, and twelve are read. Before, only much deeper nesting was tested.
  - A type's name at the very start of the text counts for the bracket after it. The first bracket of the text has no token before it, so a type's name at the end of the text doesn't count for it.
  - A stop inside sqlglot is a parse error marked `final`. With Windows path separators, a stop in sqlglot's own folder is a parse error too, and a stop in KratosForge's code is raised as it is.
  - A Spark call missing an argument is a parse error marked `final`.
  - Only Spark SQL and Databricks SQL keep the names as written (`spark_sql_names.remember`), from `parse` and `parse_one`; DuckDB SQL and no dialect don't.
  - → `test_sql_dialects_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql_dialects.py` | 68 | `sql.count("(") <= TYPE_CALL_DEPTH` to `<` | Equivalent: the check only skips a second tokenize. With exactly 12 brackets no call can sit more than 12 deep, so the check that now runs never refuses. |
