# Mutation testing, batch 579

A re-score of `meta/store.py`, where a metadata project's tables live: writes and appends that lose a race for the next version, streams and the files a failed one leaves, MERGE, reads from the Delta log, the run metadata tables and their compaction, a write stopped by a file another program holds, and files on this PC and in OneLake. It was last scored in batch 180 at **91.9%** (uncapped, 381 of 381, kinds all, 97.4% after, 8 equivalent, 2 not killed). Batch 168 scored its boundary mutants at 0.0% (2 of 2, 50.0% after). Since batch 180's `main` (9d291bdeb, 2026-11-19), six commits changed it: fa5134138 (each table chooses its Delta features at publish, #3122), 4b5761741 (a lost Windows commit race fails as a commit conflict, #3173), 98e199547 (Delta file paths compared and opened by every spelling, #3230), c5d7c1a63 (time travel inside the kept history survives log cleanup, #3361), 3b4225647 (one OPTIMIZE, VACUUM or RESTORE of a table at a time, #3391) and fb6e1a338 (Windows hardening rounds 7 and 8: held files, dropped OneLake uploads, #3443). It now has 420 mutants. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 420 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

As in batch 180, the "before" figure comes from two runs, since all the store's tests together take several minutes:
- All 150 ran with batch 180's 13 quicker files (test_meta_store_mutation, _edges, test_meta_write_types, test_durable_commits, test_lease_before_commit, test_delta_profile_writes, test_landing_zones, test_bounded_previews, test_conversions_everywhere, test_full_load_memory, test_meta_keys_edges, test_awkward_paths and test_meta_filtered_reads), with test_meta_store_uncapped and batch 168's test_meta_store_boundary. 15 survived.
- The 15 ran again with batch 180's groups A, B and C together (test_crash_kills, test_batches, test_meta_compaction, test_landing_manifest, test_maintenance_concurrency, test_dataops_edges, test_delta_profile_matrix, _modern, _readers, test_delta_read_spark_tables, test_meta_service_edges, test_meta_keys_mutation, test_maintenance_entry_points, test_concurrent_writers, test_dataops, test_large_tables, test_keys, test_delta_step_kills and test_optimize_setup), and with test_held_local_writes and test_maintenance_overlap, which came with #3443 and #3391 and test the code they changed. They killed 9: the lease-lost note, reading a table with deletion vectors, whether a table exists, a held file named on a failed write, any other failure raised as it was, and the note when a compaction ran meanwhile. Two tests in `test_delta_profile_matrix.py` read `docs/`, so they were left out with `--deselect`, as in batch 180: `test_every_matrix_row_has_a_case_and_every_case_a_row` and `test_the_matrix_rows_are_read_from_the_doc`.

Mutants killed in either run count as killed "before". The "after" run gave the 15 the first set and the new file; the groups weren't needed there.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/store.py` | the 13 quicker files of batch 180, test_meta_store_uncapped, test_meta_store_boundary, then groups A, B and C, test_held_local_writes and test_maintenance_overlap (+ test_meta_store_mutation_b) | 150 of 420 (149 + 1) | 135 / 15, then 144 / 6 | **90.0%**, then **96.0%** | 143/149 → 145/149 | 1/1 → 1/1 | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **meta/store.py**:
  - A write that stops on a file another program holds, with no new commit in the log, is said so in words, from the OSError it was.
  - Any other failure inside it is raised as it was, and a held file after the table's first commit appeared is raised as it was too (the log had no commit before, so `_latest_commit` was -1, not 0).
  - `_latest_commit` is -1 with no log folder and with an empty one, and the newest commit file's version otherwise.
  - A write that fails for another reason (an OSError that isn't the staged-commit race) raises that error, after one try, for an overwrite and for an append.
  - → `test_meta_store_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/store.py` | 440 | `_delta_safe`'s `loaded` default `False` to `True` | Equivalent, as batch 180 said (line 402 then): the only call that leaves `loaded` out never loads the table. |
| `meta/store.py` | 295 | the row count's `get_add_actions(flatten=True)` to `False` | Equivalent, as batch 180 said (line 272 then): in deltalake 1.x, `num_records` is a top-level column either way. |
| `meta/store.py` | 777 | `int(version.group(1))` to `group(0)` in `sync_conflicts` | Equivalent, as batch 180 said of line 726: `_VERSIONED` is one group of 20 digits, so the whole match is the group. |
| `meta/store.py` | 873 | `max(kept or 0, MIN_RETENTION_DAYS)` to `kept or 1` before a meta compaction | Equivalent: `MIN_RETENTION_DAYS` is 7, so the maximum is the same. |

**Main changed after this run (2026-12-03):** #3521 changed `meta/store.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
