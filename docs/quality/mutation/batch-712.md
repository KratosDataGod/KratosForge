# Mutation testing, batch 712

A re-score of `local_schedules.py`, the schedules that run on this PC through Windows Task Scheduler: their tasks, their next run, and the runs list. It was last scored in batch 229 at **93.7%** before and **96.4%** after (all 253 mutants, `--kinds all`), with nine equivalent mutants left. Batch 22 sampled its point mutants first (**84.7%** before, **97.3%** after), and batch 166 ran its boundary mutants (**60.0%** before, **80.0%** after). Since batch 229's `main` (ea988e99e, 2026-11-20), one commit changed it: b634048992 (#3319, each governance error names the setting and what IT can do). It now has 254 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 254 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 229's, including test_local_schedules_uncapped. As in batch 229, the agent, notebook batch, workload and uninstall tests were left out to keep each mutant's run short. None of the files run reads `docs/`, `examples/` or `app/`, so nothing was left out for that.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `local_schedules.py` | test_local_schedules_mutation, test_local_schedules_boundary, test_local_schedules_edges, test_schedules, test_schedule_config, test_schedule_edges, test_schedule_locks_and_lists, test_schedule_service_mutation, test_schedule_service_uncapped, test_signed_out_schedules, test_pipeline_schedules, test_schedule_clock_changes, test_shared_schedules, test_schedule_edits, test_json_files, test_notebook_folders, test_notebook_runs, test_local_schedules_uncapped | 150 of 254 (148 + 2) | 146 / 4 | **97.3%** | 144/148 → no change needed | 2/2 → no change needed | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found. No new tests were needed: all four survivors are mutants batch 229 already left as equivalent.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `local_schedules.py` | 86 | `replace(microsecond=0)` to `microsecond=1` | Equivalent, as batches 22 and 229 said: the start time is written with `%S`, which drops microseconds. |
| `local_schedules.py` | 121 | `range(-span, span + 1)` to `range(-span, span)` | Equivalent, as batch 229 said: `nxt` itself (k = 0) at one of its two folds is still to come, and the last grid time is more than an hour after it, so it is never the earliest. |
| `local_schedules.py` | 125 | `range(7)` to `range(8)` for a daily schedule | Equivalent, as batches 22 and 229 said: `weekday()` is never 7. |
| `local_schedules.py` | 126 | `not times or not days` to `and` | Equivalent, as batches 22 and 229 said: with no times or no days, the loop after it finds nothing and returns `None` anyway. |
