# Mutation testing, batch 574

A re-score of `integrations/store.py`, which keeps integration settings, connected tools and approvals in their SQLite store: settings, tools and their tokens, requests, answers and uses. It was last scored in batch 122 at **100%** (kinds all, 112 of 112 mutants, 1 of them a boundary mutant). Since batch 122's `main` 5865db954, one commit changed it: 859a4a30a (Windows hardening: time limits ignore sleep, held table files, long-path messages). It now has 110 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 110 mutants, so all of them ran. The test set was batch 122's: test_integrations_permissions, test_sqlite_stores, test_store_upgrades, test_integrations_audit, test_integrations_workspace_scope, test_local_retention_gaps, test_sqlite_durability, test_store_crash_kills, test_integrations_peer and test_integrations_store_mutation, plus test_integrations_store_edges, which is on `main` today. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/` (test_sqlite_durability names `docs/` only in its docstring), so nothing was left out. One kill was checked by hand: the boundary mutant at line 235 fails `test_arguments_of_exactly_20_000_characters_are_shown_and_longer_ones_cut`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `integrations/store.py` | test_integrations_permissions, test_sqlite_stores, test_store_upgrades, test_integrations_audit, test_integrations_workspace_scope, test_local_retention_gaps, test_sqlite_durability, test_store_crash_kills, test_integrations_peer, test_integrations_store_mutation, test_integrations_store_edges | 110 of 110 (109 + 1) | 110 / 0 | **100%** | 109/109, no change needed | 1/1, no change needed | 110 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed.

### Left

None.

**Main changed after this run (2026-12-03):** #3558, #3491 changed `integrations/store.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
