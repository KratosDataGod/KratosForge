# Mutation testing, batch 597

A re-score of `connprofiles.py`, the connection profiles that say where a notebook's or project's work runs (this PC, Fabric, Databricks, Snowflake): their shape, the secrets that must never be in one, the nesting limit, export and import with credentials left for the person to set up, and the Databricks CLI's own profile files. It was last scored in batch 184 at **96.1%** (uncapped, 411 of 411, kinds all, 100% after). Batch 13 scored a sample of its point mutants at 91.3%. Since batch 184's `main` (ad1ac4cf8, 2026-11-18), two commits changed it: 9877fe65b (fuzz the connection profile readers and refuse what crashed them by name, #3176) and ae63977be (reader fuzz round 3, #3232). It now has 436 mutants. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Each pytest session got a fresh temporary folder. The module has 436 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. Two mutants timed out at 120 seconds: both turn the loop that picks an imported profile's new id into one that never ends. They were run again with a 600-second limit in the "after" run, where the test suite's own 300-second limit for one test (`tests/conftest.py`) failed each of them, so they count as killed.

The test set was batch 184's: test_connprofiles, _edges, _key_text, _shape, _mutation, test_databricks_host, test_databricks_profile_host, test_engine_connections_settings, test_engines_service, _edges, _mutation and test_secret_detectors_userinfo, with test_connprofiles_uncapped and test_connprofiles_boundary. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The nesting limit came with #3176, and its test is in test_connprofile_fuzz, which isn't in the set, so its four survivors were killed with tests of their own.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 4 survivors and the 2 timeouts with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed + timeout / survived | Before | Point before → after | Boundary before → after | After: killed + timeout / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `connprofiles.py` | the 12 files of batch 184, test_connprofiles_uncapped, test_connprofiles_boundary (+ test_connprofiles_mutation_b) | 150 of 436 (147 + 3) | 146 / 4 | **97.3%** | 143/147 → 147/147 | 3/3 → 3/3 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **connprofiles.py**:
  - The nesting limit is 32 levels, counted from the top of the profile one level a step: a value at level 32 is fine and one at level 33 is too deep, and the answer is `True` or `False`.
  - A profile one level past the limit is refused by name, in `problems` and on import, and one a level inside it isn't.
  - An imported profile gets a new `p-` id of 12 hex digits, not one already in use.
  - → `test_connprofiles_mutation_b.py`.

### Left

None.

**Main changed after this run (2026-12-03):** #3549 changed `connprofiles.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
