# Mutation testing, batch 616

A re-score of `engines/registry.py`, the list of every engine KratosForge knows: each engine's descriptor, a new adapter for an engine that has one (or the notebook's own kernel for Python), an error that says what is planned for an engine without one, the catalog the app shows, and whether Apache Spark could run on this PC. It was last scored in batch 49 at **90.9%** before and **100%** after (`--kinds all`, 22 of 22 mutants, no boundary mutants). Since batch 49's `main` (621707162, 2026-11-16), three commits changed it: #2944 (a product data check), #3172 (the read-only Snowflake SQL warehouse engine, SF-003) and #3371 (Snowpark on this PC, simulated, SF-007). The module now has 19 mutants, 3 fewer than in batch 49.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 19 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 49's: test_engines, test_engine_switch_failures, test_engine_conformance and test_engine_registry_mutation. None of them reads `docs/`, `examples/` or `app/`.

Every mutant was killed, so no new tests were needed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/registry.py` | the 4 files of batch 49 | 19 of 19 (19 + 0) | 19 / 0 | **100%** | 19/19 → 19/19 | none | 19 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed.

### Left

None.
