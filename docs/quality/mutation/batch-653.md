# Mutation testing, batch 653

A re-score of `lakehouse.py`, the attached lakehouse as notebook code sees it: table names and OneLake paths, reads and Delta time travel, table writes (local first or direct, streamed, skipped when unchanged), what a replay records, writes during a proof, the Prod typed-name check, and OPTIMIZE, VACUUM and RESTORE from notebook code. It was first scored in batch 2 at **100%** (point mutants, 150 of 348, none left), and its boundary mutants in batch 205 at **45.5%** before and **100%** after (11 of 11). Since batch 205's `main` (bdf2c177, 2026-11-19), nine commits changed it: ccb9de830 (#3093, VACUUM keeps files a clock-skewed version needs), 8ce1d132c (#3127, notebook OPTIMIZE retries the Windows commit race), f16caef61 (#3005, Prod changes asked from threads that outlive their cell), 4b5761741 (#3173, maintenance hardening), efbc9b596 (#3203, compaction in escaped partitions, VACUUM counts what it removed), 859a4a30a (#3240, Windows hardening), c5d7c1a63 (#3361, time travel survives log cleanup), 3b4225647 (#3391, one OPTIMIZE, VACUUM or RESTORE of a table at a time) and fb6e1a338 (#3443, held files and dropped OneLake uploads). It grew from 348 to 537 mutants. No open fix on `main` touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 537 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batches 2 and 205's: test_lakehouse_write_edges, test_notebook, test_onelake_writes, test_write_types, test_append_callers and test_lakehouse_boundary. As in those batches, `test_notebook.py::test_notebook_reads_local_files_and_writes_tables` reads `examples/` and was left out with `--deselect`. Most of the code added since is tested in other files, so 61 mutants survived this set. Twelve more files on `main` that drive the module were then run on those 61 (in brackets in the table): test_lakehouse_cov3, test_maintenance_mutants, test_maintenance_failure_paths, test_maintenance_entry_points, test_vacuum_hardening, test_vacuum_retention_boundaries, test_zorder_hardening, test_prod_cell_write_paths, test_prod_write_paths, test_spark_catalog_names, test_held_table_files and test_windows_commit_race_conflicts. Two tests in test_prod_write_paths read `app/ui/query.js` and were left out with `--deselect` (`test_the_page_asks_for_the_workspaces_name_in_prod` and `test_the_page_sends_the_typed_name_with_a_replace`). Those files killed 35. New tests were written for the other 26, less 5 that are equivalent. The runs were split in three (the sample of 150, the 61 survivors with the extra files, and the 26 left for the "after" figure), as the whole set on all 150 would take too long.

Two kills by the extra files (165 and 522) were run again by hand: each failed tests about that code (a DuckDB batch reader read as a stream; a VACUUM that loses a race or meets a held file). The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each new test was also run against the mutant it was written for, and failed. The "after" figure is from a run of the 26 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `lakehouse.py` | the 6 files of batches 2 and 205 (+ the 12 files above, test_lakehouse_mutation_b) | 150 of 537 (148 + 2) | 89 / 61 | **59.3%** | 87/148 → 143/148 | 2/2 → 2/2 | 145 / 5 | **96.7%** | 5 equivalent |

With the 12 extra files and no new tests, the score was 124 / 26 (82.7%).

No bugs were found. One thing was noted: DuckDB 1.5's relations have the module name `_duckdb`, so `_to_arrow` and `_stream` don't take their DuckDB branches for them; `pa.table` reads them through the Arrow stream instead, with the same rows. DuckDB 2's relations (module `duckdb._relation`) do take them. A stand-in with a `duckdb` module name pins the branch on both.

### What the survivors were, and the tests that now kill them

- **lakehouse.py**:
  - Names and paths: a lakehouse attached without saying has schemas; `Attached` can't be changed in place. Two backticks inside a quoted name are one backtick, and a backtick left open is refused. Only an `abfss://` OneLake path is read as one (`Files/onelake.backup.csv` is a plain path), and a OneLake path to another lakehouse in the same workspace, or the same lakehouse name in another workspace, is refused.
  - Reads: a missing table says it found no Delta table at `Tables/dbo/missing`, without delta-rs's words. A version the table hasn't got is a plain message naming DESCRIBE HISTORY. DESCRIBE HISTORY gives the commit time in UTC (milliseconds over 1,000) and its parameters as JSON. A proof without the table says it isn't there. A read waits for the cell's writes still uploading when the cell has no timing.
  - Replay records: a read is recorded once, with its lakehouse's name, and a later read doesn't replace it; reads from the exempt thread aren't recorded.
  - Writes: a DuckDB result is read with `to_arrow_table`, not `arrow` (a reader since DuckDB 1.4). An object with `read_next_batch` is read as a stream even when iterating it gives nothing. An overwrite of other rows isn't skipped and one of the same rows is; with the settings unreadable, unchanged overwrites are still skipped. A skipped overwrite counts no rows in the cell's timing. A write whose token expired is tried three times in all, and goes in the second time when the first expiry was the only one. The history line gives the seconds to a hundredth.
  - Proofs: a stream written in a proof keeps its rows; a file read in a proof is told to the proof; a partition overwrite asks the proof to keep rows, and keeps the copy's other rows, while a table new to the proof is written whole. In a proof OPTIMIZE does nothing (version -1, with a note) and RESTORE is refused.
  - Maintenance: a VACUUM that fails for a reason other than a held file keeps its own words.
  - Prod: the app's own change on a thread with no cell is still asked (cells only is off by default), with no notebook named.
  - → `test_lakehouse_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `lakehouse.py` | 759 | `ChangeResult.rows_updated` default `0` to `1` | Equivalent: the one place that makes a `ChangeResult` (line 815) passes every count. |
| `lakehouse.py` | 665 | with a `predicate`, `skip_unchanged = False` to `True` | Equivalent: the fingerprint is `None` with a predicate, and `publish` skips only when `predicate is None`. |
| `lakehouse.py` | 1013 | `where is not None and target is not None` to `or` in a proof's write | Equivalent: the only new case passes `predicate=None`, which is `write_deltalake`'s default, or a predicate for a table not there yet, which writes it whole as before (checked by test). |
| `lakehouse.py` | 904 | OPTIMIZE's try counter starts at `1`, not `0` | Equivalent: the first try then reloads the table it has just opened under the lock, which finds nothing new. |
| `lakehouse.py` | 918 | `max(kept or 0, MIN_RETENTION_DAYS)` to `kept or 1` | Equivalent: 0 and 1 are both below the 7-day minimum, so the maximum is the same. |

Batches 2 and 205 left no mutant, so no earlier reason is reused or withdrawn.
