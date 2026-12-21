# Mutation testing, batch 592

A re-score of `meta/restore.py`, undoing a bad load: which Delta versions can still be restored after VACUUM, and the restore itself. It was last scored in batch 112 at **61.0%** before and **96.6%** after (kinds all, all 59 mutants), with 1 equivalent mutant and 1 not killed. Since that run's `main` (5865db954, 2026-11-18), three commits changed it: #3059 (its docstring and comment now settle the case batch 112 left open: a version whose files were removed at exactly the horizon's millisecond is counted as gone), #3361 (the restore's commit keeps the Delta log, so time travel survives log cleanup) and #3391 (the restore runs under the table's compaction lock, one OPTIMIZE, VACUUM or RESTORE at a time). The module still has 59 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 59 mutants, so all of them ran. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 112's: test_estate, test_duties and test_meta_restore_mutation, plus test_meta_restore_cov3 and test_restore_cov2, which are on `main` today. None of them reads `docs/`, `examples/` or `app/`.

The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Its kill was checked by hand: with `>` made `>=` on line 78 it fails.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/restore.py` | the 3 files of batch 112, test_meta_restore_cov3, test_restore_cov2 (+ test_meta_restore_mutation_b) | 59 of 59 (56 + 3) | 57 / 2 | **96.6%** | 56/56 → 56/56 | 1/3 → 2/3 | 58 / 1 | **98.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **meta/restore.py**:
  - A version superseded at exactly the horizon's millisecond can't be restored, and says VACUUM has removed its files. This is batch 112's "not killed" mutant (line 76 then): the docstring now gives the answer, so a test pins it.
  - → `test_meta_restore_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/restore.py` | 63 | `cut > horizon` to `>=` | Equivalent, as batch 112 said (line 61 then): when two VACUUMs give the same cut, either one is the same horizon. |
