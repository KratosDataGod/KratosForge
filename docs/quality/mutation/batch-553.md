# Mutation testing, batch 553

A re-score of `meta/mesh.py`, a metadata project's data mesh files: products and links, their files, the save gate's mesh rules, promises and product statuses, and the promote rules (breaking changes, deprecated products and the change window). It was first scored in batch 12 at **98.7%** (150 of 413 point mutants), and its boundary mutants in batch 37 at **100%** (12 of 12, `--kinds boundary`). Since batch 37's `main` a9e1bd2e, three commits changed it: 266bade15 (product data check), 372611529 (product and link names and integration patterns checked as they are used) and 9ff2a065a (names checked first, and never a Windows device name). It now has 433 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 433 mutants, so a sample of 150 was run. The test set was batch 12's: test_meta_mesh_edges, test_breaking_changes, test_change_window, test_versioned_contracts, test_product_promises, test_product_status, test_meta_atomic_save, test_platform, test_mesh_home, test_platform_service_paths, test_schema_evolution, test_git_scopes and test_meta_mesh_mutation, plus batch 37's test_boundary_mutation_2 and test_meta_mesh_cov3, which is on `main` today. It takes about 65 seconds a run, so, as batch 12 did, the run was in two steps: all 150 mutants against the set less its five slowest files (test_platform, test_platform_service_paths, test_schema_evolution, test_git_scopes, test_meta_atomic_save), then the 12 survivors against the whole set, which killed 3 more. The table counts both steps. The tests first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/` (the `app` folder several name is made under the test's temporary folder), so nothing was left out.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/mesh.py` | batch 12's 13 files, test_boundary_mutation_2, test_meta_mesh_cov3 (+ test_meta_mesh_mutation_b) | 150 of 433 (143 + 7) | 141 / 9 | **94.0%** | 134/143 → 142/143 | 7/7 → 7/7 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **meta/mesh.py**:
  - A promise that gives only `envs` promises nothing.
  - A promise within 1 hour, or half an hour, is allowed; 0 hours isn't.
  - `accepts_version` answers `True` or `False`, and a version that isn't a whole number is `False`.
  - A product's own title is kept in its summary.
  - A status with three reasons names two and says "and 1 more".
  - A port names at most five columns that need a description, and says "1 column" for one.
  - The change window counts a reader that reads this environment, or reads every environment, but not one that reads only another.
  - → `test_meta_mesh_mutation_b.py`.

### Left

| Module | Line | Mutant | Why |
| --- | --- | --- | --- |
| `meta/mesh.py` | 325 | `identity`'s `format` default 1 → 0 | Equivalent, as batch 12 said (line 323 then): `0 or 1` is still 1. |
