# Mutation testing, batch 617

A re-score of `opportunities/assess.py`, one assessment of Fabric workloads: the opportunity that keeps each workload when two touch it, overlaps, the totals (and the CU value only when the CU total is complete), the ranking, coverage, counts and the next action. It was last scored in batch 44 at **100%** (kinds all, 50 of 50). Since that run's `main` (8d6c0e7fb, 2026-11-16), three commits changed it: 266bade159 (product data check, #2944), 609908cb38 (notebook and pipeline controls of the Fabric Excellence Assessment, FEA-301 and FEA-302, #3013) and 0c7dbec3ea (an item left unread by the read limits isn't an access problem, #3411). It now has 56 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 56 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 44's: test_opportunities, test_opportunities_share, test_opportunities_analyzers_mutation, test_opportunities_impact_mutation and test_opportunities_assess_mutation. None of them reads `docs/`, `examples/` or `app/`.

Every mutant was killed, so no new tests were needed. One kill was checked by hand (the read-limit reasons kept when their key is not in the limits): it fails a test of the set.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `opportunities/assess.py` | test_opportunities, test_opportunities_share, test_opportunities_analyzers_mutation, test_opportunities_impact_mutation, test_opportunities_assess_mutation | 56 of 56 (55 + 1) | 56 / 0 | **100%** | 55/55 → 55/55 | 1/1 → 1/1 | 56 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **opportunities/assess.py**: none survived, so no new tests needed.

### Left

None.
