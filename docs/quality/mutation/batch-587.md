# Mutation testing, batch 587

A re-score of `fabric_run.py`, which says whether a notebook can run on this PC and in Fabric (the compute check over its cells' Spark calls, reads, writes, options and magics), builds the notebook as it is published to Fabric, and writes the schedules it publishes. Batch 17 scored it at **78.7%** (point mutants, sampled), batch 163 scored its 14 boundary mutants at **28.6%**, then **100%**, and batch 181 scored all 782 mutants (kinds all, uncapped) at **88.7%**, then **98.3%** with 13 equivalent mutants. Since batch 181's `main` (bdf2c1775, 2026-11-19), two commits changed it: 8b79c329e (#3118, pandas_udf numbers keep their rows beside a null, and an empty read format is named as it is) and 81064d39c (#3328, a 2,000-cell notebook within a measured budget). It now has 781 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 781 mutants, so a sample of 150 was run (144 point, 6 boundary). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 181's: test_compute_check_ast, test_conversions_everywhere, test_databricks_magics, test_dbutils, test_fabric_run_edges, test_fabric_run_mutation, test_notebook, test_notebook_comments, test_notebook_magics, test_notebookutils_helpers, test_prove_spark, test_schedule_config, test_spark_api_fails_cleared, test_spark_csv_options, test_spark_json_parquet_options, test_spark_map, test_spark_merge, test_spark_refusals, test_spark_udf and test_fabric_run_uncapped, plus test_fabric_run_boundary from batch 163. `test_notebook.py::test_notebook_reads_local_files_and_writes_tables` reads `examples/`, so it was deselected, as in batch 181. As there, test_cloud and test_validate (which batch 17 ran) were left out to keep each mutant's run short. The last kills of the run took between 8 and 29 seconds each, so no late streak of false kills was seen.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fabric_run.py` | the 20 files of batch 181, test_fabric_run_boundary | 150 of 781 (144 + 6) | 146 / 4 | **97.3%** | 140/144 → 140/144 | 6/6 → 6/6 | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found. No new tests were needed: each survivor is one that batch 181 (or batch 17) found equivalent.

### What the survivors were, and the tests that now kill them

- **fabric_run.py**: no new tests needed. Every mutant that isn't equivalent was killed by the tests on `main`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `fabric_run.py` | 634 | `"write" in names[1:]` to `names[0:]` before a write option | Equivalent, as batch 181 said (line 631 then): `names[0]` is the call's own method (`option` or `options`), never `write`. |
| `fabric_run.py` | 675 | `links[1:]` to `links[0:]` when finding a read's format | Equivalent, as batch 181 said (line 672 then): by then the method is a read end (`load`, `table`, `csv`, `json`, `parquet` or `text`), never `format`. |
| `fabric_run.py` | 693 | `"schema" in names[1:]` to `names[0:]` | Equivalent, as batches 17 and 181 said (line 690 then): the method is a read end, never `schema`. |
| `fabric_run.py` | 1059 | `replace(microsecond=0)` to `microsecond=1` | Equivalent, as batch 181 said (line 1056 then): the start and end are written with `%Y-%m-%dT%H:%M:%S`, which has no microseconds. |

**Main changed after this run (2026-12-03):** #3535 changed `fabric_run.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
