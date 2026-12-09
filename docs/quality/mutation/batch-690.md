# Mutation testing, batch 690

A re-score of `dataops_service.py`, the service side of Data health and day-to-day data engineering: the tables each PC watches and the alerts acknowledged or snoozed there, one table's health from its Delta log, compare before a promote, meaningful diffs, schema drift, quarantine replay, alert settings and Teams cards. Batch 197 sampled 150 of its then 320 mutants (74.7% before, **99.3%** after, 1 equivalent), and batch 256 ran all 320 (95.0% before, **99.1%** after, 3 equivalent). Since batch 256's `main` (ddc89182d, 2026-11-20), one commit changed it: efd3d38b3 (#3374, Data health's failure paths: a saved list of the wrong shape is set aside, a damaged list is copied aside rather than moved, and the list still shows when forgetting old acknowledgements can't be saved). The module grew from 320 to 325 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 325 mutants, so a sample of 150 was run (146 point, 4 boundary). The test set was batch 256's: test_dataops_service_mutation, test_dataops_service_cov3, test_data_health_mutation, test_dataops_edges, test_dataops, test_data_health and test_dataops_service_uncapped. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The machine was shared with two other mutation runs, and the kernel stopped one process for lack of memory while 37 of the mutants ran. A test run stopped that way would count as a kill, so those 37 were run again with `--only` once the machine was quiet. All 37 were killed again, so the figures below stand.

Two of the three survivors are batch 256's equivalent mutants. The third is in the code #3374 added, and test_data_health_errors, which came with it, kills it. No new tests were needed. The "after" run reran the three survivors with `--only`, with test_data_health_errors added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `dataops_service.py` | the 7 files of batch 256 (+ test_data_health_errors) | 150 of 325 (146 + 4) | 147 / 3 | **98.0%** | 143/146 → 144/146 | 4/4 → 4/4 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found, and no new tests were needed.

### What the survivors were, and the tests that now kill them

- **dataops_service.py**:
  - A damaged Data health list is copied aside (`set_aside(..., keep=True)`), not moved, so when the fresh list can't be saved the next read still finds the damaged file and still says the list started again. → `test_data_health_errors.py` (on `main` since #3374; not in batch 256's set).

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `dataops_service.py` | 49 | `get_add_actions(flatten=True)` to `False` | Equivalent, as batches 197 and 256 said: `num_records` is a top-level column either way; flattening only splits the per-column statistics, which aren't read. |
| `dataops_service.py` | 475 | `zip(watched, futures, strict=True)` to `False` | Equivalent, as batch 256 said (its line 471): the two lists are built in the same loop, one future per watched table, so they are always the same length. |
