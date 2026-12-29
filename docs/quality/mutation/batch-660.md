# Mutation testing, batch 660

A re-score of `cloud_service.py`: Fabric runs from the Monitor page, notebooks published and run in Fabric, Fabric steps, metadata runs on Fabric capacity, table maintenance and Direct Lake models. It was first scored in batch 16 at **71.3%** before and **97.3%** after (150 of 474, point mutants), its boundary mutants in batch 166 at **75.0%** after, and it was last scored in batch 225 uncapped at **99.2%** (kinds all, 512 of 516, 4 left). Since batch 225's `main` (ddc89182d, 2026-11-20), three commits changed it: 9877fe65b (#3176, fuzzed readers refuse what crashed them by name), 64c725a06 (#3241, junk replies from Fabric and OneLake refused by name, a damaged item definition never read short) and ae63977be (#3232, reader fuzz round 3, table health). It now has 517 mutants. No open fix on `main` touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 517 mutants, so a sample of 150 was run; none of the 150 is a boundary mutant. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 225's whole set, before and after files together: test_cloud, test_cloud_service_boundary, test_cloud_service_edges, test_cloud_service_more_edges, test_cloud_service_mutation, test_fabric_compute, test_fabric_step, test_failed_lookups, test_notebook_runs, test_notebook_files, test_notebook_publish, test_not_set_up, test_model_bpa, test_notebook_batch_edges, test_usage_import and test_cloud_service_uncapped. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. As in batch 225, test_dataops was left out for time. The set takes about 35 seconds.

Every mutant but one was killed. The kills were checked: two (415, and 55, the fastest at 6.6 seconds) were run again by hand, and each failed real assertions, not a broken run.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `cloud_service.py` | the 16 files of batch 225 | 150 of 517 (150 + 0) | 149 / 1 | **99.3%** | 149/150 → 149/150 | none sampled | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found. No new tests were needed: the one survivor is one that batch 225 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `cloud_service.py` | 737 | the bundle upload's `max_workers=8` to `9` | Equivalent, as batch 225 said (line 732 then): every file is uploaded either way; only how many go at once changes. |
