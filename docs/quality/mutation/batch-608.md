# Mutation testing, batch 608

A re-score of `optimize/setup.py`, setting up the central lakehouse: inspecting it, creating and upgrading each table family's tables, writing rows with provenance, and checking access. It was last scored in batch 87 at **84.8%** before its tests and **100%** after (kinds all, 105 of 105). Since that run's `main` (26bde74c1, 2026-11-17), three commits changed it: 266bade159 (product data check, #2944), 11dd7a0006 (`fdopt_` schema version 2 for savings intelligence, ESI-101, #2962) and ea26eab784 (sync states for results waiting on this PC, with the typed `SchemaMismatch`, ESI-105, #2977). It now has 111 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out (batch 87 had one, line 95 then, which today is killed outright). Each pytest session got a fresh temporary folder. The module has 111 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 87's: test_optimize_setup, test_optimize_shared, test_optimize_service, test_optimize_service_edges, test_optimize_service_mutation, test_access_cache_service_mutation, test_opportunities_share and test_optimize_setup_mutation. None of them reads `docs/`, `examples/` or `app/`. Four mutants survived. test_optimize_sync_states, on `main` today with #2977, also calls the module; it was added for the "after" run (in brackets in the table), and it kills the one about the removed `SchemaMismatch` (line 128). New tests were written for the other 3.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 4 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `optimize/setup.py` | the 8 files of batch 87 (+ test_optimize_sync_states, test_optimize_setup_mutation_b) | 111 of 111 (108 + 3) | 107 / 4 | **96.4%** | 104/108 → 108/108 | 3/3 → 3/3 | 111 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **optimize/setup.py**:
  - A table the lakehouse's schema version doesn't have is refused with `SchemaMismatch` in the upgrade state, not a `KeyError` (test_optimize_sync_states, `test_a_table_an_older_lakehouse_lacks_is_a_typed_mismatch`).
  - The core schema version is the highest version applied (2 for versions 1 and 2, in any order, and with a repeat), and a lakehouse with no versions is at `None`, not 0 or 1.
  - → `test_optimize_setup_mutation_b.py`.

### Left

None.
