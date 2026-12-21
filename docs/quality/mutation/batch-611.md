# Mutation testing, batch 611

A re-score of `environment_service.py`, the notebook environments the app calls: listing, attaching, installing and removing packages, and the organization settings that allow or stop a package install. It was last scored in batch 77 at **100%** (kinds all, 58 of 58). Since that run's `main` (d177fe5b4, 2026-11-17), three commits changed it: 266bade159 (product data check, #2944), cc5b679a15 (a crashed kernel leaves no process behind, WR-130, #3314) and b634048992 (each governance error names the setting and what IT can do, WR-414, #3319). It now has 59 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 59 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 77's: test_environments, test_fabric_environment, test_shared_sessions and test_environment_service_mutation. None of them reads `docs/`, `examples/` or `app/`. test_rpc_surface reads `app/`, so it was left out, as in batch 77. test_governance_error_copy, new since then, also calls the module; it wasn't needed, since nothing survived.

Every mutant was killed, so no new tests were needed. One kill was checked by hand (the plural in "share" for one guest): it fails a test of the set.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `environment_service.py` | test_environments, test_fabric_environment, test_shared_sessions, test_environment_service_mutation | 59 of 59 (59 + 0) | 59 / 0 | **100%** | 59/59 → 59/59 | none | 59 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **environment_service.py**: none survived, so no new tests needed.

### Left

None.
