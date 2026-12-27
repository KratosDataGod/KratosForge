# Mutation testing, batch 567

A re-score of `pipeline_data.py`, Lookup and Get Metadata in local pipeline runs: which table or file an activity reads, its first row or up to 5,000 rows, Fabric's 4 MB limit on a Lookup's output, and the fields Get Metadata gives (structure, column count, child items, size and dates). It was last scored in batch 83 at **100%** (kinds all, 150 of 211, with no mutant left). Since batch 83's `main` (70da27aad, 2026-11-17), two commits changed it: 266bade15 (#2944, the product data check) and 752dbaad5 (#2924, read Delta tables with deletion vectors and column mapping correctly), which reads a table's rows and schema through `delta_read`. The change was small: the module still has 211 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 211 mutants, so a sample of 150 was run (149 point, 1 boundary). The test set was batch 83's: test_pipeline_data, test_pipeline_data_edges, test_pipeline_script, test_pipeline_runner_edges, test_pipeline_gotchas, test_orchestration_runner_mutation and test_pipeline_data_mutation. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

Every mutant was killed, so no new tests were needed. The kills took 4 to 12 seconds each, spread evenly over the run, with no late streak; two were checked by hand in a copy of `sidecar/`, and each fails a test of batch 83's set.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pipeline_data.py` | batch 83's set | 150 of 211 (149 + 1) | 150 / 0 | **100%** | 149/149 → no new tests needed | 1/1 → no new tests needed | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived; no new tests needed.

### Left

None.
