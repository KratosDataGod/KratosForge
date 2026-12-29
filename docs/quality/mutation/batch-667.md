# Mutation testing, batch 667

A re-score of `delta_profile.py`, the Fabric Delta profile a local write keeps to: which Delta features each Fabric reader can read, the conservative and modern profiles, and, since #3122, each table's own choice of features in a metadata project's entity file, with the typed confirm when a reader can't read them. It was last scored in batch 205 for its boundary mutants alone (**100%**, 5 of 5) and before that in batch 5 for its point mutants (94.4% before, **100%** after, 18 of 18). Since batch 205's `main` (bdf2c177, 2026-11-19), one commit changed it: fa51341388 (let each table choose its Delta features at publish, with a typed confirm when a reader can't read them, #3122). It now has 212 mutants, against 18 in batch 5. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder (`-p tests._fresh_tmp_m263`). The module has 212 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 205's: test_delta_profile_writes, test_local_delta, test_schema_evolution, test_delta_profile_mutation, test_delta_profile_matrix, test_delta_profile_readers, test_delta_profile_modern and test_delta_profile_readers_matrix. As in batch 205, four tests that read `docs/` were left out with `--deselect`: `test_every_matrix_row_has_a_case_and_every_case_a_row` and `test_the_matrix_rows_are_read_from_the_doc` in test_delta_profile_matrix, and `test_the_main_table_matches_the_code` and `test_the_other_fabric_readers_table_matches_the_code` in test_delta_profile_readers_matrix. None of these files tests the per-table choice, so most survivors are on its lines. As batch 241 did for new paths, the "after" run adds the existing file that tests it, test_delta_per_table; it kills 48 of the 57. New tests were written for the other 9. The kills don't come in a late streak of near-identical times. Mutants 33, 162 and 117, applied to a copy of `sidecar/` and run without `-x`, failed real tests (177, 23 and 12).

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 57 survivors (`--only`) with every file above, test_delta_per_table and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `delta_profile.py` | the 8 files of batch 205, 4 tests deselected (+ test_delta_per_table, test_delta_profile_mutation_b) | 150 of 212 (146 + 4) | 93 / 57 | **62.0%** | 89/146 → 146/146 | 4/4 → 4/4 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **delta_profile.py**: test_delta_per_table kills 48, on the per-table choice: its values, the readers it breaks, the save's typed confirm and the reasons it gives. New tests:
  - The modern profile, and each table's "deletion vectors only" and "column mapping only" choices, allow reader version 3 and writer version 7. A table at reader 4 or writer 8 is outside each of them.
  - A profile can't be changed once made.
  - A table uses deletion vectors when `delta.enableDeletionVectors` is true, and not when it is false or not set.
  - A table uses V2 checkpoints when `delta.checkpointPolicy` is `v2`, or when its protocol lists `v2Checkpoint`; either one is enough.
  - → `test_delta_profile_mutation_b.py`, on stand-in tables.

### Left

None.
