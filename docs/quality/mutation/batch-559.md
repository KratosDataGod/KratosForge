# Mutation testing, batch 559

A re-score of `engines/databricks_bundles.py`, Databricks Asset Bundles: validate, plan and deploy with the person's own Databricks CLI, the commands a bundle could run on this PC, and reading `databricks.yml`. It was last scored in batch 87 at **98.7%** (kinds all, 150 of 179 mutants, 2 of them boundary mutants), with 2 equivalent mutants. Since batch 87's `main` 26bde74c1, two commits changed it: 266bade15 (product data check) and 93eae041b (damaged bundle files refused by name: wrong shapes, deep nesting, repeated keys, also through merge keys, and oversized or self-referring aliases). It grew from 179 to 276 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 276 mutants, so a sample of 150 was run. The test set was batch 87's: test_databricks_bundles, test_databricks_bundles_more_edges, test_databricks_bundles_service and test_databricks_bundles_mutation, plus test_databricks_bundles_cov20, which is on `main` today. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The new YAML checks are tested in test_git_repo_files_fuzz, added with 93eae041b, so 38 mutants survived that set (112 / 38, **74.7%**). test_git_repo_files_fuzz was then run on those 38 and killed 27; the "before" figures count it. New tests were written for the other 11, less 3 that are equivalent.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_bundles.py` | test_databricks_bundles, test_databricks_bundles_more_edges, test_databricks_bundles_service, test_databricks_bundles_mutation, test_databricks_bundles_cov20, test_git_repo_files_fuzz (+ test_databricks_bundles_mutation_b) | 150 of 276 (146 + 4) | 139 / 11 | **92.7%** | 138/146 → 144/146 | 1/4 → 3/4 | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines/databricks_bundles.py**:
  - A file whose size with its aliases written out is exactly 5,000,000 is read, and one of 5,000,001 is refused. This pins that each list and mapping counts 1 and each text its length plus 1.
  - 5,000 aliases of a 1,000-character text are refused as too large.
  - A mapping that merges in exactly 100,000 entries is read, and one that merges 100,001 is refused before PyYAML builds it. The bases double at each level, so the file is small.
  - A key that one merge source brings in through its own merge key clashes with the same key from another source, and is refused with its line. The same base merged in twice is one copy and reads.
  - → `test_databricks_bundles_mutation_b.py`.

### Left

| Module | Line | Mutant | Why |
| --- | --- | --- | --- |
| `engines/databricks_bundles.py` | 190 | `n < 0` → `n < 1` in `_size` | Equivalent: `_size` gives -1 or at least 1, never 0. |
| `engines/databricks_bundles.py` | 190 | `n < 0` → `n <= 0` in `_size` | Equivalent, for the same reason. |
| `engines/databricks_bundles.py` | 213 | `size < 0` → `size < 1` in `_load` | Equivalent: the loaded data is at least `{}`, so its size is -1 or at least 1, never 0. |
