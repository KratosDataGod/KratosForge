# Mutation testing, batch 679

This batch scores one module for the first time: `snowpark_local.py`. It ran with `--kinds all`, but the module has no `<`, `<=`, `>` or `>=` to swap, so there are no boundary mutants.
- The module is the Snowpark (this PC, simulated) engine. It runs Snowpark Python in Snowflake's local testing framework in a worker process of its own, with no network and no account. It covers the engine's descriptor, the hash-pinned install, and the session (`engines/snowpark_local.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). Every mutant ran, since the module has fewer than 150. Test files were given to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder, which was removed when the session ended, and no folder 40 or more levels deep was left. No `-k` filter was used. No mutant's run timed out.

`test_the_lock_ships_and_is_audited_like_databricks_connects` in `test_snowpark_local.py` reads `.github/actions/dependency-audit/action.yml` and `.github/scripts/sbom_check.py`, which are outside `sidecar/`. The tool's copy of `sidecar/` holds only `sidecar/`, so that test was deselected with `--deselect`.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The new tests also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/snowpark_local.py` | test_snowpark_local with one test deselected, test_engine_conformance (+ test_snowpark_local_mut679) | 45 of 45 (45 + 0) | 43 / 2 | **95.6%** | 43/45 → 45/45 | none | 45 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A session waits three minutes (180 seconds) for a cold start, which is importing Snowpark and pandas. The session hands that limit to the worker, along with its folder and the cell limit it was given.
- These tests are in `test_snowpark_local_mut679.py`.

### Mutants left, and why

None.
