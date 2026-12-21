# Mutation testing, batch 548

A re-score of `opportunities_service.py` on today's `main`, with `--kinds all`. It is Optimize's assessment of a workspace or a capacity, its read budget, keeping assessments, and sharing one with your team. It was last scored in batch 81 at **100%** (kinds all, 81 of 81). Since batch 81's `main` (fccfe5bb2, 2026-11-17) it has changed in four commits: #2944, #3013 (notebook and pipeline controls), #3303 (sharing an assessment with your team: the share preview) and #3394 (excellence coverage per item type). The module now has 94 mutants.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`. The module has fewer than 150 mutants, so all 94 were run.

The test set was batch 81's: test_opportunities, test_opportunities_share and test_opportunities_service_mutation. As in batch 81, `test_rpc_surface.py` was left out, because two of its tests read the app's own files under `app/`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `opportunities_service.py` | test_opportunities, test_opportunities_share, test_opportunities_service_mutation (+ test_opportunities_service_mutation_b) | 94 of 94 (90 + 4) | 91 / 3 | **96.8%** | 87/90 → 90/90 | 4/4 → 4/4 | 94 / 0 | **100%** | none |

No bug was found. The "after" figures come from re-running the 3 survivors with `--only` once the new tests were in.

### What the survivors were, and the tests that now kill them

- The in-process assessment (`_optimization_assess`, which `excellence_assess` calls with a workspace and no `demo`) reads that workspace, not the demonstration, over 30 days by default.
- A share preview lets a permission error through when it isn't Optimize's ask (one with no `would`), so the error isn't lost in a `TypeError`.
- → `test_opportunities_service_mutation_b.py`.

### Left

None.

**Main changed after this run (2026-11-28):** #3411 (an item left unread by the read limits isn't an access problem) changed `opportunities_service.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
