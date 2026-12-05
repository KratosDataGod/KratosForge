# Mutation testing, batch 590

A re-score of `notebookutils_local.py`, which gives a notebook on this PC Fabric's `notebookutils` (and Databricks' `dbutils`): files in the lakehouse and on disk, `head`, `mv`, `cp` and `rm`, secrets from Key Vault, notebook runs and exits. Batch 7 scored it at **85.3%** (point mutants, sampled), batch 160 and batch 162 scored its boundary mutants (20.0%, then 100% after tests), and batch 178 scored all 516 mutants (kinds all, uncapped) at **90.5%**, then **99.4%** with 3 equivalent mutants. Since batch 178's `main` (bdf2c1775, 2026-11-19), three commits changed it: 7c957d804 (#3106, dbutils answers as the Databricks reference documents, and notebook output redacts secret values), 859a4a30a (#3240, Windows hardening) and 64c725a06 (#3241, junk replies from Fabric and OneLake refused by name).

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 513 mutants, so a sample of 150 was run (148 point, 2 boundary). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 178's: test_notebookutils_local_mutation, test_notebookutils_local_edges, test_notebookutils_fs, test_notebookutils_helpers, test_notebookutils_parity, test_notebookutils_load_table, test_paging_complete, test_contract_onelake, test_dbutils, test_dbutils_parity, test_notebook_resources, test_notebook_parity, test_notebookutils_local_uncapped, plus test_notebookutils_local_boundary from batch 162. `test_notebook_parity.py::test_spark_reads_files_and_groups_like_pyspark` reads `examples/`, so it was left out with `--deselect`, as in batch 178. No other test reads `docs/`, `examples/` or `app/`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `notebookutils_local.py` | the 13 files of batch 178, test_notebookutils_local_boundary | 150 of 513 (148 + 2) | 149 / 1 | **99.3%** | 147/148 → 147/148 | 2/2 → 2/2 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found. No new tests were needed: the one survivor is one that batches 7 and 178 found equivalent.

### What the survivors were, and the tests that now kill them

- **notebookutils_local.py**: no new tests needed. Every mutant but one was killed by the tests on `main`, and that one is equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `notebookutils_local.py` | 233 | the size of the `Files` or `Tables` root entry 0 → 1 | Equivalent, as batches 7 and 178 said: nothing reads that size, and moving `Files` itself is refused. |

Batch 178's other two equivalent mutants (`mv`'s `create_path` default, and a local folder's size in `_entry`) weren't in this sample.
