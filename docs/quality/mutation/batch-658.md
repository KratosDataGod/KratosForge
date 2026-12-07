# Mutation testing, batch 658

A re-score of `publish.py`, which publishes a table to OneLake: it stages the data, takes the table's write lease, writes the Delta table, tries a dropped data file upload again, and for a job asks Fabric to V-Order the table once the capacity check allows it. Batch 2 first scored it at **97.5%** (point mutants), with 3 equivalent mutants, and batch 209 last scored it at **100%**, but with boundary mutants only (1 of 1). Since that run's `main` (bdf2c177, 2026-11-19), five commits changed it: #3096 (a job V-Orders its table after it publishes, once the capacity check allows it), #3122 (each table chooses its Delta features at publish), #3190 (a job always has a guard), #3361 (time travel inside the kept history survives log cleanup) and #3443 (Windows hardening, among it dropped OneLake uploads written again). The module now has 162 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 162 mutants, so 150 were sampled. The test set was batch 209's nine files. There is no other `test_publish*mutation*`, rescore or uncapped file on `main`. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 17 survivors with `--only`. It added test_job_v_order, an existing file on `main` that tests the V-Order step (#3096), and the new test file.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `publish.py` | test_publish_edges, test_onelake_writes, test_lease_before_commit, test_table_leases, test_write_token, test_ea_write_integrity, test_publish_mutation, test_notebook_publish, test_publish_cooldown (+ test_job_v_order, test_publish_mutation_b) | 150 of 162 (148 + 2) | 133 / 17 | **88.7%** | 131/148 → 145/148 | 2/2 → 2/2 | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **publish.py**:
  - 13 survivors were in `_queue_v_order`, which is newer than batch 2: the table's name with or without its schema, the three ways V-Order isn't started (no capacity check, a capacity that says no, no Fabric connection), the message when Fabric doesn't start it, the job id it returns, and the schema and `v_order=True` it passes to Fabric. test_job_v_order already checks each of these, so they die once it joins the set. No new test was needed for them.
  - A dropped data file upload is tried three times in all (`JOB_UPLOAD_ATTEMPTS`), waiting 15 s and then 30 s, and then the table is left as it was. → `test_publish_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `publish.py` | 77 | `rmtree(here, ignore_errors=True)` to `False` | Equivalent, as batch 2 said (its line 73): the folder was just made by `mkdtemp`, so removing it doesn't fail. |
| `publish.py` | 284 | `get_add_actions(flatten=True)` to `False` | Equivalent, as batch 2 said (its line 242): only `path` and `size_bytes` are read, which are the same either way. |
| `publish.py` | 289 | `zip(..., strict=True)` to `strict=False` | Equivalent, as batch 2 said (its line 247): both lists are columns of one table. |
