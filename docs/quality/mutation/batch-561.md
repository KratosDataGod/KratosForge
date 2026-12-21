# Mutation testing, batch 561

A re-score of `semantic.py`, which plans a Direct Lake semantic model over one layer's tables: each entity becomes a table read through the SQL analytics endpoint, relationships come from the metadata's lookups and from columns named like a dimension's key, keys and framework columns are hidden, and each fact gets total measures. Since #3346 it builds the model as TMSL and writes it with `tmdl.from_bim`, the app's one TMDL writer, and refuses a model that wouldn't read back as built. It was last scored in batch 64 at **100%** (kinds all, 100 of 100, with no mutant left). Since batch 64's `main` (bcc8076fa, 2026-11-16), three commits changed it: 266bade15 (#2944, the product data check), 846afd53b (#3346, one TMDL writer: the model builder writes through `tmdl.from_bim`) and 0575b4332 (#3350, Ossie hardening: every writer refuses wrong-typed parts). The module now has 105 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 105 mutants (104 point, 1 boundary), so all of them ran. The test set was batch 64's (test_cloud, test_tmdl, test_model_date_table, test_model_dictionary, test_model_directlake, test_model_ossie and test_semantic_mutation), plus test_semantic_one_writer, which came with #3346. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run gave the 3 survivors with the new file first; each one fails on it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `semantic.py` | batch 64's set, test_semantic_one_writer (+ test_semantic_mutation_b) | 105 of 105 (104 + 1) | 102 / 3 | **97.1%** | 101/104 → 104/104 | 1/1 → 1/1 | 105 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **semantic.py**:
  - A table file that can't be read is named by the first 120 characters of its path, with the reader's reason.
  - A model that wouldn't read back from TMDL names its first three lost objects, each cut at 80 characters.
  - Both are run with a stand-in TMDL reader or writer that refuses, so the test needs no model that is really too large.
  - → `test_semantic_mutation_b.py`.

### Left

None.
