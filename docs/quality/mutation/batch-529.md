# Mutation testing, batch 529

A re-score of `excellence/findings.py`, which builds the finding record of the Excellence engine from a failed control and its template, ranks findings and picks the next actions. Batch 110 scored it at **92.3%**, and batch 248 again at **92.3%** (kinds all), each with 2 equivalent mutants. Since batch 248, `main` changed the module once: #3227 makes a finding's id with `evidence.digest` in place of its own `hashlib` call, which moves the lines below up by one.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 26 mutants, all point mutants, so all of them ran. The test set was batch 248's: test_excellence, test_excellence_catalog and test_excellence_findings_mutation. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/findings.py` | test_excellence, test_excellence_catalog, test_excellence_findings_mutation | 26 of 26 (26 + 0) | 24 / 2 | **92.3%** | 24/26 → 24/26 | none | 24 / 2 | **92.3%** | 2 equivalent |

No bugs were found. No new tests were needed: the two survivors are the two that batches 110 and 248 found equivalent.

### What the survivors were, and the tests that now kill them

- **excellence/findings.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `excellence/findings.py` | 21 | effort and risk `"high": 2` to `3` | Equivalent, as batches 110 and 248 said: only the order is used, and 3 is still above medium's 1. |
| `excellence/findings.py` | 22 | evidence `"insufficient": 3` to `4` | Equivalent, as batches 110 and 248 said: only the order is used, and 4 is still above inferred's 2. |

**Main changed after this run (2026-11-29):** #3425 (change templates per control, shown as proposals on excellence findings) changed `excellence/findings.py` after the run: a finding now carries `templates`, which is empty for an advisory finding. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module.
