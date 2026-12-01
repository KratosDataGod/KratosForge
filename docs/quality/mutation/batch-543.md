# Mutation testing, batch 543

A re-score of `optimize_service.py`, Optimize's app calls: creating, connecting to and switching optimization lakehouses, the outbox of results waiting on this PC, the central lakehouse other features use, and sharing this PC's runs or an analysis. It was last scored in batch 19 at **100%** (point mutants only, 150 of 239). Batch 170 found no boundary mutants in it. Since batch 19's `main` (dbc70faff, 2026-11-14), five commits changed it: #2944 (product data evening check), #2962 (fdopt_ schema version 2), #2977 (sync states for results waiting on this PC), #3319 (governance error copy) and #3303 (share an assessment with your team). It now has 255 mutants.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 255 mutants, so a sample of 150 was run; none of the sampled ones is a boundary mutant. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 19's: test_opportunities_share, test_optimize_local_runs, test_optimize_outbox, test_optimize_service, test_optimize_service_edges, test_optimize_share_analysis, test_access_cache, test_tenant_history, test_opportunities and test_optimize_service_mutation. None of them reads `docs/`, `examples/` or `app/`.

During the run a process on the shared machine was stopped for lack of memory (it may not have been one of this run's). The 29 mutants killed around that time were run again on their own, and all 29 were killed again.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Several kills were checked by hand: each fails the one test written for it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `optimize_service.py` | the 10 files of batch 19 (+ test_optimize_service_mutation_b) | 150 of 255 (150 + 0) | 140 / 10 | **93.3%** | 140/150 → 150/150 | none | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **optimize_service.py**:
  - Why a waiting item couldn't go (ESI-105): a schema mismatch is a conflict. A permission error, or a failure that says 403, failed. No network, a timeout or a dropped upload is offline. Anything else is pending.
  - A sync records the seconds it took, read from the clock at its start and end.
  - A write with the policy turned off says to connect first.
  - The shared results read a connection saved without the schemas flag as having schemas.
  - An older Optimize schema doesn't hold another family up, but Optimize itself asks before its upgrade, and so does a family whose own tables are older.
  - Runs or an analysis shared at once say none are queued.
  - → `test_optimize_service_mutation_b.py`.

### Left

None.
