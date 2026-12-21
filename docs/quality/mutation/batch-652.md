# Mutation testing, batch 652

A re-score of `engines/local_sql.py`, the local SQL engines: DuckDB with Spark, Databricks and Snowflake SQL rewritten for it, SQLite and Polars, with the byte and row limits on a result. Batch 7 first scored it at **94.7%**, batch 158 its boundary mutants alone at **75.0%**, and batch 241 last scored it at **95.3%** (kinds all), with 7 equivalent mutants. Since that run's `main` (ddc89182, 2026-11-20), eleven commits changed it: #3163 (Unity Catalog names in Databricks SQL), #3220 (Spark SQL concatenations and shifts), #3247 (fuzzed SQL text, odd input refused by name), #3316 (Snowflake upper-case column names and TIMESTAMP_TZ writes), #3323 (Unity Catalog volumes), #3219 (two VARIANT columns named alike but for case show as JSON), #3568 (PARSE_IP and the DECOMPRESS functions), #3588 (decimals inside arrays, maps and structs), #3587 (a Databricks path on a STRING column), #3594 (a set of VARIANTs stops by name) and #3596 (a typed column's VARIANT stop taken out). #3219 fixed the gap batch 241 pinned with a strict xfail; its test now passes as a plain test. The module grew from 318 to 348 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 348 mutants, so 150 were sampled. The test set is slow, so the 150 sampled mutants were run as two `--only` runs of 75 each (the first 75 indexes of the sample, then the rest). Together they are the same 150 a single run would take. The test set was batch 241's: its eight files and the existing files its "after" run added, as listed below. test_local_sql_rescore is the only `test_local_sql*` mutation, rescore or uncapped file on `main`. Three tests in test_databricks_coverage read `docs/`, so they were deselected, as in batch 241: `test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date` and `test_the_docs_link_the_list`. The rest first passed once on the unmutated copy. Two quick kills were checked by hand: each one fails a real test in test_engines. The "after" run reran the 17 survivors with `--only`, with the new test file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/local_sql.py` | test_engines, test_local_sql_results, test_engine_compare, test_snowflake_sql_variadic, test_untranslatable_sql, test_local_sql_mutation, test_local_sql_boundary, test_local_sql_empty_cell, test_local_sql_rescore, test_databricks_table_statements, test_databricks_statement_parity, test_databricks_builtins_sql_cov2, test_variant_results, test_spark_ansi, test_spark_hash_refused, test_snowflake_sql_statements, test_local_sql_errors, test_databricks_coverage (+ test_engines_local_sql_mutation_b) | 150 of 348 (145 + 5) | 133 / 17 | **88.7%** | 129/145 → 141/145 | 4/5 → 4/5 | 145 / 5 | **96.7%** | 5 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/local_sql.py**:
  - A cell that runs reports no more seconds than the call took.
  - A DuckDB syntax error is DuckDB's own `ParserException`, not a failure to read the cell's statements.
  - A Snowflake column that isn't there is named as missing (`Referenced column "nosuch" not found`), not as used before it is defined.
  - A Unity Catalog volume statement (#3323) runs in its place among other statements, and on its own. Its DuckDB SQL is marked as the engine's own, so the policy check lets it run.
  - A chain of Databricks JSON paths (`x:a:a:...`) keeps its first 8 links as `->`, and each link past 8 is written as `json_extract()`. The walk down the chain ends, so the test fails rather than hangs when it doesn't.
  - → `test_engines_local_sql_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines/local_sql.py` | 142 | `raise NotImplementedError` removed in `_SqlSession._run` | Equivalent: the DuckDB, SQLite and Polars sessions each have their own `_run`, so the base one is never called. |
| `engines/local_sql.py` | 193 | `have < keep` to `<=` in `_drain` | Equivalent, as batch 158 said: once `have` is `keep`, the slice is empty and adds no rows or bytes. |
| `engines/local_sql.py` | 262 | `zip(names, kinds, strict=True)` to `False` | Equivalent, as batch 241 said (its line 259): the names and types come from one relation. |
| `engines/local_sql.py` | 446 | `translation.runnable and may_write(code)` to `or` | Equivalent: a Snowflake cell the first translation can't run is translated again with the session's tables. The tables only add checks, so it is refused with the same first reason, and nothing is kept. |
| `engines/local_sql.py` | 734 | SQLite's `result_rows > 0` to `> 1` before the byte check in `_run` | Equivalent: with a one-row limit, a second row stops the cell as too many rows first. A single row is kept whole, and `_keep` then checks its bytes against the same limit and raises the same error. |
