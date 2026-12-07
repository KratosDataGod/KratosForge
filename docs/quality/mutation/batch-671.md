# Mutation testing, batch 671

A re-score of `integrations/audit.py`, the audit trail for external AI tools: the line for each call, the rows the store keeps, Recent activity and the approvals that have a line. It was last scored in batch 118 at **78.6%** before new tests and **100%** after (kinds all), with nothing left. Since that run's `main` (5865db954, 2026-11-18), two commits changed it: #3175 (hostile arguments: a call nested too deep keeps its line, with its arguments shown as given) and #3491 (the phone companion's channels, a docstring change). The module grew from 42 to 44 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 44 mutants, so all of them ran. The test set was batch 118's: test_integrations_audit, test_integrations_app, test_integrations_extensions, test_sqlite_connections_closed and test_integrations_audit_mutation, plus test_integrations_audit_mutation2, which is on `main` today. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out. Two kills were checked by hand: each mutant fails a test in test_integrations_audit.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `integrations/audit.py` | test_integrations_audit, test_integrations_app, test_integrations_extensions, test_sqlite_connections_closed, test_integrations_audit_mutation, test_integrations_audit_mutation2 | 44 of 44 (44 + 0) | 44 / 0 | **100%** | no change needed | none | 44 / 0 | **100%** | none |

No bugs were found. No new tests were needed: every mutant was killed.

### Left

None.
