# Mutation testing, batch 577

A re-score of `databricks_builtins_sql.py`, Databricks SQL on this PC: Databricks' own functions written as DuckDB SQL (vectors, TIME, `uniform`, intervals, IP addresses, bytes, `counter_diff`, sketches refused by name), Databricks table statements (generated and identity columns, MERGE that matches a row twice, DESCRIBE, `INSERT ... REPLACE WHERE`), and Unity Catalog names (`main.default.t`, `USE CATALOG` and `USE SCHEMA`). It was first scored in batch 18 at **86.7%** before and **97.3%** after (point, a sample of 150 of 431), with 4 equivalent mutants, and last in batch 166 at **80.0%** before and **100%** after (boundary only, 5 of 5). Since batch 166's `main` (4ddd3662, 2026-11-18), six commits changed it: #2994 (generated-column writes, the schema-aware identity check, sequence clean-up), #3018 (Databricks SQL statements answer as Databricks documents or are refused by name), #3076 (`readChangeFeed` and `table_changes`), #3163 (Unity Catalog names), #3247 (fuzzed SQL text, odd input refused by name) and #3266 (functions marked Differs fixed or refused by name). The module more than doubled, from 431 to 937 mutants.

**A bug was found** (see below; #3469 has since fixed it on `main`): `time_from_seconds` of a whole number of 2,148 or more stops with DuckDB's INT32 overflow, where Databricks gives the time. It isn't pinned by a test, and the engine wasn't changed.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 937 mutants, so a sample of 150 was run. The set takes over two minutes a run, so the sample was run in two halves with `--only` (the first 75 indexes of the plan, then the other 75), each a run of its own; together they are the same 150 mutants a single run makes. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. Two kills were checked by hand (lines 91 and 218): each fails 12 or more tests.

The test set was batch 18's and batch 166's: test_databricks_coverage, test_databricks_sql_parity, test_academy_dbsql_lab, test_engines, test_local_sql_errors, test_local_sql_mutation, test_parity, test_snowflake_sql, test_spark_builtins_sql, test_spark_hash_refused, test_spark_higher_order, test_spark_integer_casts, test_spark_json, test_spark_lambdas, test_spark_schema_of_json, test_spark_session_functions, test_spark_text_casts, test_untranslatable_sql, test_databricks_builtins_sql_mutation, test_databricks_table_statements and test_databricks_builtins_sql_boundary, plus test_databricks_builtins_sql_cov2, which is on `main` today. Tests that read `docs/` were left out with `--deselect`, because `mutate.py` copies only `sidecar/`: test_databricks_coverage's `test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date` and `test_the_docs_link_the_list`, test_databricks_sql_parity's `test_the_docs_carry_the_table`, test_parity's `test_docs_page_matches_the_code` and `test_a_sql_rows_local_claim_follows_its_function_list`, and test_snowflake_sql's `test_the_docs_table_is_the_codes`.

Much of the new code is tested in other files, so 33 mutants survived this set. Six files on `main` that test it were then run on those 33 (in brackets in the table): test_databricks_statement_parity, test_databricks_unity_names, test_delta_change_feed, test_databricks_coverage_mutation, test_spark_builtins_sql_cov2 and test_snowflake_databricks_sql_fuzz. They killed 13. New tests were written for 14 of the other 20; the last 6 are equivalent. The after run gave `--only` the 33 survivors with just those six files and the new one: the first set passes on each of these mutants, so a kill by the smaller set is a kill by the whole one.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each of the 14 kills was checked by hand: with the mutant in place, the new file fails.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_builtins_sql.py` | the 22 files above, 7 tests deselected (+ the 6 files above, test_databricks_builtins_sql_mutation_b) | 150 of 937 (148 + 2) | 117 / 33 | **78.0%** | 116/148 → 143/148 | 1/2 → 1/2 | 144 / 6 | **96.0%** | 6 equivalent |

One bug was found: `time_from_seconds` (below).

### The bug

**Fixed after this run:** #3469 widens the count before multiplying, so `time_from_seconds(3600)` gives `01:00:00` on today's `main`.

`time_from_seconds(3600)` stops with "Overflow in multiplication of INT32 (3600 * 1000000)" on DuckDB 1.5.6 and 2.0.0. Databricks documents counts from 0 to under 86,400, so it should be `01:00:00`. The rewrite multiplies the count by 1,000,000 before casting it to BIGINT, and DuckDB does that multiplication in INT32 for a whole-number INTEGER, so every count from 2,148 up fails. A decimal count (`3600.5`) or a BIGINT one works, and so do `time_from_millis` and `time_from_micros`, which cast first. The existing tests only use `52200.5` and `0`. The repro is in the bug below. No test pins it.

### What the survivors were, and the tests that now kill them

- **databricks_builtins_sql.py**:
  - DESCRIBE that isn't a plain DESCRIBE TABLE, `INSERT ... REPLACE WHERE`, `USE CATALOG` with more than one name, the catalog kind in a refusal, a table refusal's wording, and `uniform`'s decimal rule were killed by the six files above.
  - `time_from_micros` takes counts up to the day's last microsecond (86,399,999,999 is 23:59:59.999999), and 86,400,000,000 is refused by name.
  - `uniform` of two decimals has the type of the bound with more digits on both sides of the point, whichever comes first. `DECIMAL(5)` reads as scale 0.
  - A precision out of range names the function it was given to: `localtime()` or `current_time()`.
  - `try_make_interval()` and `counter_diff()` with no arguments are refused by name.
  - A sketch function is refused with the one to use instead: `approx_count_distinct` for theta and tuple sketches, `percentile_approx` for KLL, and none for `approx_top_k_accumulate`.
  - An INSERT without a column list gives every column, also from a SELECT, so an identity column `GENERATED ALWAYS` is refused.
  - An IP function of a string cast answers a string.
  - A MERGE with only `WHEN NOT MATCHED` may match one target row twice, as Databricks allows: it isn't stopped.
  - Only the `system` catalog's `information_schema` is the session's own: `system.billing.usage` and `other.information_schema.tables` are refused by name.
  - `USE SCHEMA main.default` switches schema; `USE main.sales` looks for that schema.
  - → `test_databricks_builtins_sql_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `databricks_builtins_sql.py` | 71 | `strict=True` to `False` in `_whole`'s `zip` | Equivalent, as batch 18 said (line 69 then): `names` is cut to the number of vectors, so both sides are always the same length. |
| `databricks_builtins_sql.py` | 336 | `strict=True` to `False` in `_try_make_interval`'s `zip` | Equivalent, for the same reason: `names` is cut to the number of arguments. |
| `databricks_builtins_sql.py` | 671 | `isinstance(node.parent, exp.Table)` negated for an explode in FROM | Equivalent, as batch 18 said (line 538 then): replacing the call inside its table writes the same SQL, alias included, as replacing the table. |
| `databricks_builtins_sql.py` | 640 | `_function`'s last `return node` to `return None` | Equivalent: its one caller answers `None` both for the same node and for `None`, meaning there is nothing to write. |
| `databricks_builtins_sql.py` | 243 | `>=` to `>` when both `uniform` bounds are whole-number types | Equivalent: the two differ only when both bounds have the same type, and then `high` and `low` are that same type. |
| `databricks_builtins_sql.py` | 1275 | `column_catalog is None and ... == "default"` to `or` for a column's schema | Equivalent: on the new cases `_default_schema` leaves the schema as it is, since it changes only `default` (to `main`), and a column with no schema keeps none. |

Batch 18's other two equivalent mutants (lines 277 and 547 then) weren't in this sample.

**Main changed after this run (2026-12-03):** #3610, #3607, #3602, #3596, #3594, #3592, #3587, #3582, #3579, #3573, #3556, #3533, #3469 changed `databricks_builtins_sql.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
