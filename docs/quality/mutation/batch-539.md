# Mutation testing, batch 539

A re-score of `maintenance.py` on today's `main`, with `--kinds all`. It is table maintenance on this PC: a table's health and V-Order, the retention checks, VACUUM's preview and Compact (OPTIMIZE and VACUUM), the Delta log kept for time travel (`keep_log`, `after_write`), the table's compaction lock, and the clear-up of stopped writes. It was last scored in batch 2 at **92.7%** (point mutants, 150 of 239 sampled), and its boundary mutants alone in batch 37 at **100%** (8 of 8). Since batch 37's `main` (a9e1bd2e, 2026-11-15) it has changed in 13 commits: #2944, #2972, #2947, #3038, #3093, #3127, #3173, #3203, #3222, #3230, #3240, #3361 and #3391. The biggest are #3361 (the log kept for time travel: `keep_log`, `log_seconds`, `after_write`, `checkpoints_between`) and #3391 (one OPTIMIZE, VACUUM or RESTORE of a table at a time: `compaction_lock`). The module now has 522 mutants, where batch 2 had 239.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The module has 522 mutants, so a sample of 150 was run.

The test set was batch 2's files (test_maintenance_edges, test_maintenance_concurrency, test_crash_leftovers, test_stopped_run_leftovers, test_meta_compaction, test_maintenance_mutation), batch 37's test_boundary_mutation_2, and test_maintenance_mutants from `main`. The other `test_maintenance_*` files on `main` were left out: with them a run takes about 140 seconds, against 40 without. Some of the survivors below are mutants those files catch, mostly test_maintenance_log_retention and test_maintenance_overlap.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `maintenance.py` | test_maintenance_edges, test_maintenance_concurrency, test_crash_leftovers, test_stopped_run_leftovers, test_meta_compaction, test_maintenance_mutation, test_boundary_mutation_2, test_maintenance_mutants (+ test_maintenance_mutation_b) | 150 of 522 (146 + 4) | 94 / 56 | **62.7%** | 93/146 → 141/146 | 1/4 → 3/4 | 144 / 6 | **96.0%** | 6 equivalent |

No bug was found. The "after" figures come from re-running the 56 survivors with `--only` once the new tests were in.

### What the survivors were, and the tests that now kill them

- Fabric's retention is the days and an hour, `7.01:00:00`.
- `RETAIN 168 HOURS` is allowed and less is refused, and the refusal says "7 days (168 hours)".
- An interval is read in hours, days and weeks. delta-rs's reading takes a plural or singular unit.
- The log's cleanup is off only at exactly `false`. With no setting the log is kept 30 days. Words delta-rs can't read keep the shorter of what they say and 30 days.
- A clock a millisecond past whole days rounds the days kept up.
- `set_retention` keeps the table's own longer log retention. One delta-rs can't read (`INTERVAL 100 DAYS`) is written as `interval 100 days`, and one it reads stays as written.
- `keep_log`:
  - It reads back from the checkpoint before the version current when the history kept starts. With no checkpoint there, it reads from the first commit.
  - A version dated just before the start is outside it.
  - It rounds up to whole 30 days with a day to spare.
  - It keeps the table's own longer retention, even one delta-rs can't read.
  - It does nothing when log cleanup is off.
- The commit hooks: `KEEP_LOG` writes no checkpoint and cleans no log, and `WRITE_HOOKS` checkpoints without cleaning.
- `checkpoints_between` at each edge: a new table, the 100-version default, an interval of 1 with no new commit, and an interval it can't read, of 0 or below 0.
- `after_write`:
  - It does nothing with no checkpoint or with log cleanup off.
  - It keeps the log for the longest history kept, a layer's days or the table's own.
  - A step that fails gives a warning and returns False.
- The compaction lock:
  - A OneLake address is its own key in lower case.
  - While the lock is held, another thread is refused and the holder goes straight in.
  - A file lock another process holds is busy.
- Compact lets a VACUUM failure through as it is, unless a file is held.
- `relative_to_table` reads a `file:///C:/` URL and leaves other paths alone.
- V-Order is read from the newest files' footers first.
- A stopped run's leftovers:
  - A file only an old commit names is never counted, even once the checkpoint has dropped its removal.
  - A file at the decoded spelling of a removed file's name isn't counted either.
  - Only the last 20 commits are read for one after the run started.
- → `test_maintenance_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `maintenance.py` | 110, 654 | `get_add_actions(flatten=True)` to `flatten=False` | Equivalent: only the `path` and `modification_time` columns are read, and flattening changes only the stats and partition columns. |
| `maintenance.py` | 621 | `entry.is_dir(follow_symlinks=False)` to `True` | Equivalent: a link is skipped just before (`_is_link`), so no entry here is a link. |
| `maintenance.py` | 783, 784 | `getattr(..., "st_file_attributes", 0)` and `getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)` defaults to `1` | Equivalent, as batch 2 said for the same `getattr`: the `stat` module defines the flag on every platform, and a default of 1 for the attributes has no bit in common with it (0x400). |
| `maintenance.py` | 509 | `wait > 0` to `wait >= 0` | Equivalent: at 0, `acquire(timeout=0)` tries once without waiting, as `acquire(blocking=False)` does. |

**Main changed after this run (2026-11-29):** #3450 (fuzzing that refuses damaged input by name) changed `maintenance.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
