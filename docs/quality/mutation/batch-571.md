# Mutation testing, batch 571

A re-score of `risk_service.py`, the predeployment risk check: its thresholds, the capacity reading and its fallbacks, the facts it gathers for each kind of workload, which runs count, the unknown result when the check itself fails, and the acknowledgements file. It was last scored in batch 99 at **100%** (kinds all, 150 of 168 mutants, 2 of them boundary mutants). Since batch 99's `main` ea8c2942c, one commit changed it: 0fdeb4d7d (a CU hours threshold of "0" turns the warning off). It grew from 168 to 174 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 174 mutants, so a sample of 150 was run. The test set was batch 99's: test_risk_service_edges, test_risk_mutation, test_boundary_mutation_3, test_risk and test_risk_service_mutation. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `risk_service.py` | test_risk_service_edges, test_risk_mutation, test_boundary_mutation_3, test_risk, test_risk_service_mutation | 150 of 174 (148 + 2) | 150 / 0 | **100%** | 148/148, no change needed | 2/2, no change needed | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed.

### Left

None.
