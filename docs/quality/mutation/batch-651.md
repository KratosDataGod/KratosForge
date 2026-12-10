# Mutation testing, batch 651

A re-score of `spark_local.py`, Spark on this PC: reading and writing files and lakehouse tables, `spark.sql`, the catalog, MERGE, UPDATE and DELETE, table maintenance, query profiles and `createDataFrame`. Batch 8 first scored it at **92.0%** on point mutants. Batch 205 re-scored its boundary mutants alone (**50.0%** → **70.0%**), and it was last scored in batch 237 at **81.3%** before new tests and **97.3%** after (kinds all, 150 of 1,352 mutants, 4 equivalent left). Since batch 237's `main` ddc89182 (2026-11-20), 15 commits changed it: #3164 (change feed version digits), #3185 (Notebook Cancel releases a result left partly read), #3262 (joins on column names put the keys first, as Spark does), #3323 (Unity Catalog volumes on this PC), #3188 (CASE, coalesce and UNION result types), #3393 (DDL schemas: reserved words, `read.schema`, an empty folder read), #3451 (every DataFrame method checked; cogroup), #3464 (MERGE on deletion-vector and column-mapped tables), #3528 (a merge's struct field and an unknown qualifier), #3521 (DuckDB's memory limit and spill folder), #3546 and #3551 (refusal checks and text patterns in linear time), #3554 (the nesting limit and an empty-folder reader docstring), #3565 (csv `nullValue` on write, `applyInPandas` on an expression) and #3584 (concat of decimal columns). It grew from 1,352 to 1,491 mutants. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 1,491 mutants (1,479 point, 12 boundary), so 150 were sampled: 149 point and 1 boundary. The test set was batch 237's whole "after" set, `test_spark_compat.py` included: test_spark_local, test_spark_local_edges, test_spark_local_more_edges, test_spark_merge, test_spark_read_options, test_spark_refusals, test_spark_write_types, test_append_conversions, test_spark_compat_edges, test_duckdb_try_cast, test_spark_writer, test_spark_catalog_names, test_spark_csv_options, test_spark_json_parquet_options, test_spark_json, test_spark_local_mutation, test_spark_local_cov2, test_query_profile, test_spark_local_boundary, test_spark_local_rescore, test_delta_write_integrity, test_spark_maint, test_spark_views_text, test_spark_timezone_state, test_delta_change_feed and test_spark_compat. They first passed once on the unmutated copy. As in batches 205 and 237, `test_spark_read_options.py::test_the_docs_page_is_up_to_date` reads `docs/` and was left out with `--deselect`. That can only lower the "before" score.

The whole set takes about 70 seconds for a mutant that survives, so the 150 sampled mutants were split into three `--only` runs of 50 each, run one after the other (14, 19 and 28 minutes), to stay well inside the 2-hour limit for a background job. The "after" run re-checked only the 23 survivors with `--only`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_local.py` | test_spark_local, test_spark_local_edges, test_spark_local_more_edges, test_spark_merge, test_spark_read_options, test_spark_refusals, test_spark_write_types, test_append_conversions, test_spark_compat_edges, test_duckdb_try_cast, test_spark_writer, test_spark_catalog_names, test_spark_csv_options, test_spark_json_parquet_options, test_spark_json, test_spark_local_mutation, test_spark_local_cov2, test_query_profile, test_spark_local_boundary, test_spark_local_rescore, test_delta_write_integrity, test_spark_maint, test_spark_views_text, test_spark_timezone_state, test_delta_change_feed, test_spark_compat (+ test_spark_local_mutation_b) | 150 of 1,491 (149 + 1) | 127 / 23 | **84.7%** | 126/149 → 146/149 | 1/1 → 1/1 | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Most survivors are in code added since batch 237: the volume paths, the csv `nullValue` on write, and the Spark order of `SELECT *` over a join on column names.

- **spark_local.py**:
  - A `/Volumes` read of a path that isn't there is refused as `[PATH_NOT_FOUND]`; a write to a new path there, and a read of a file that is there, are not. Any other path isn't a volume path.
  - Files named one by one get no partition column from a `name=value` folder they sit in. A file read after a folder read on the same reader still reads.
  - `parquet` of several paths refuses one with no data files. Without `mergeSchema`, files with different columns are read by the first file's columns; with it, by all of them.
  - A csv write with `nullValue` puts that text in each null.
  - Binary has a kind of its own, so a binary column into a text column is refused by name.
  - replaceWhere with `overwriteSchema` and no `mergeSchema` keeps the table's schema.
  - `optimize().where(...)` compacts only the partition named, and `optimize()` alone compacts every partition.
  - `listTables` of a schema that isn't the lakehouse's name is empty on a lakehouse without schemas.
  - `SELECT *` over a join on column names: a USING join puts its key first, once. A RIGHT join takes the key from the right, and a FULL join coalesces it, also when a second FULL join coalesces the key the first one made. A NATURAL join puts the shared column first. A semi join gives the left's columns.
  - A NaN beside other values stays NaN in `createDataFrame` with a schema (DuckDB 1.x).
  - An empty query profile has no rows and no peak memory.
  - With Preview features off, maintenance is refused naming the statement (`OPTIMIZE`, without the spaces before it).
  - → `test_spark_local_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_local.py` | 1029 | `is_floating(before) and is_decimal(after)` → `or` in `_same_values` | Equivalent: the `or` only adds casts that always come back the same. A safe cast of a whole number or a decimal into a decimal is exact, a float cast safely to a whole number is a whole number already, and a float written as text reads back as the same float (Arrow writes the shortest text that does). |
| `spark_local.py` | 1656 | `_statement`'s `evolve=False` default to `True` | Equivalent, as batch 237 said (its line 1543): its one caller always passes `evolve`. |
| `spark_local.py` | 1786 | the "Only UPDATE and DELETE" raise removed | Equivalent, as batches 8 and 237 said (their lines 1185 and 1670): an Update or Delete tree always parses to a change. |
