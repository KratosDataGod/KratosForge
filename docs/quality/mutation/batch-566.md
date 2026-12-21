# Mutation testing, batch 566

A re-score of `xray.py`, the Estate X-ray: the scan over every lakehouse, its findings (small files, stale and unvacuumed tables, staging copies, empty lakehouses, costs), their ranking and what a scan shares. It was last scored in batch 84 at **97.3%** (kinds all, 150 of 169 mutants, 4 equivalent). Since batch 84's `main` (e9097a765, 2026-11-17), two commits changed it: 266bade15 (product data check) and 68d9e899a (ESI comparison rules, savings and security notes, #3212). It still has 169 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 169 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 84's (test_xray, test_xray_edges, test_xray_staging, test_optimize_service, test_xray_mutation), plus test_xray_service_mutation, which is on `main` today. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The same 4 mutants survived as in batch 84, and batch 84 explained each as equivalent. The lines are unchanged, so no new tests were needed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `xray.py` | test_xray, test_xray_edges, test_xray_staging, test_optimize_service, test_xray_mutation, test_xray_service_mutation | 150 of 169 (142 + 8) | 146 / 4 | **97.3%** | 138/142 → 138/142 | 8/8 → 8/8 | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Only batch 84's four equivalent mutants survived, so no new tests were needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `xray.py` | 49 | `return str(n)` dropped in `_size` | Equivalent, as batch 84 said: the loop always returns at TB, so the line is never reached. |
| `xray.py` | 75 | default versions since vacuum 0 to 1 | Equivalent, as batch 84 said: both are below the 30 that suggests a vacuum. |
| `xray.py` | 179 | the rank of an unknown kind, 9 to 10 | Equivalent, as batch 84 said: both rank after every known kind, the last of which is 8. |
| `xray.py` | 274 | `zip(..., strict=True)` to `strict=False` | Equivalent, as batch 84 said: the lakehouses walked and their listings are always the same length. |
