# Mutation testing, batch 598

A re-score of `engines/databricks_sql.py`, the Databricks SQL warehouse engine: it splits a cell into statements, sends each one through the Statement Execution API, polls it, reads the result chunks and types the rows by the manifest. It was last scored in batch 175 at **93.2%** before and **100%** after (kinds all, all 383 mutants), after batch 13 (88.7%, point) and batch 159 (70.0%, boundary). Since batch 175's `main` (bdf2c1775, 2026-11-19), two commits changed it: #3172 (the read-only Snowflake SQL warehouse engine) and #3241 (junk replies refused by name: a manifest that isn't an object, a row count that isn't a whole number, values that aren't text). The module grew from 383 to 404 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 404 mutants, so a sample of 150 was run. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder (`-p tests._fresh_tmp_m263`). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 175's: test_databricks_sql_mutation, test_databricks_sql, test_databricks_sql_errors, test_databricks_sql_robust, test_databricks_sql_cancel, test_credential_expiry, test_databricks_discovery, test_paging, test_remote_text_lines, test_reply_text_one_line and test_databricks_sql_uncapped, plus test_databricks_sql_boundary and test_databricks_sql_cov20, which are on `main` today. None of them reads `docs/`, `examples/` or `app/`, so no test was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_sql.py` | the 11 files of batch 175, test_databricks_sql_boundary, test_databricks_sql_cov20 (+ test_engines_databricks_sql_mutation_b) | 150 of 404 (145 + 5) | 147 / 3 | **98.0%** | 143/145 → 145/145 | 4/5 → 5/5 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/databricks_sql.py** (all three in the checks #3241 added):
  - A result value that isn't text or null (a number, a boolean, a list, an object) is refused by name, in `to_table` and `whole_table`, not left to fail in Arrow.
  - A manifest's row count must be a whole number of zero or more. `-1`, `True`, `False`, `"2"` and `2.0` are refused; none, 0, 1 and 25 are read (0 is fine, so `< 0` can't become `<= 0`).
  - → `test_engines_databricks_sql_mutation_b.py`.

### Left

None.

**Main changed after this run (2026-12-03):** #3479 changed `engines/databricks_sql.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
