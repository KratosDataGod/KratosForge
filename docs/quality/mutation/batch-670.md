# Mutation testing, batch 670

A re-score of `warehouse_monitoring.py`, the workspace monitoring views for a warehouse: the row cap, Kusto's reply and errors, and the KQL queryset the app keeps in Fabric. It was last scored in batch 124 at **100%** (`--kinds all`, 113 of 113: 111 point and 2 boundary, 85.8% before its new tests). Since batch 124's `main` (5865db954, 2026-11-18), two commits changed it: 8858dcf890 (sign-in: continuous access evaluation, behind Preview, #2417) and 64c725a06c (refuse junk replies from Fabric, OneLake, Databricks and Snowflake by name, #3241). It now has 110 mutants. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder (`-p tests._fresh_tmp_m263`). The module has 110 mutants, fewer than 150, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy, and in a copy of `sidecar/` on its own.

The test set was batch 124's: test_warehouse_monitoring, test_warehouse_monitoring_build_again, test_warehouse_monitoring_service_mutation and test_warehouse_monitoring_mutation. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. Every mutant is killed, so no new tests were needed. The kills don't come in a late streak: each run takes about 5 seconds, the length of the whole set. Three kills were checked by hand (mutants 7, 60 and 100): each, applied to a copy of `sidecar/` and run without `-x`, failed real tests (1, 40 and 4).

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `warehouse_monitoring.py` | test_warehouse_monitoring, test_warehouse_monitoring_build_again, test_warehouse_monitoring_service_mutation, test_warehouse_monitoring_mutation | 110 of 110 (108 + 2) | 110 / 0 | **100%** | 108/108 → 108/108 | 2/2 → 2/2 | 110 / 0 | **100%** | none; no new tests needed |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived. Batch 124's tests still kill every mutant, including those on the lines the two commits since then added.

### Left

None.
