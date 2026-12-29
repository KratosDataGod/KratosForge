# Mutation testing, batch 662

A re-score of `schedule_service.py`, this PC's schedules: running a schedule once at a time under its lock, a stopped run's record, the notices it sends, and the scan of Fabric's own schedules. It was last scored in batch 206, a boundary-only re-score at **0.0%** before new tests and **100%** after (4 of 4). Before that, batch 174 ran it uncapped with `--kinds all` at **90.7%**, then **97.9%** with 8 equivalent mutants, and batch 12 first scored it at **55.3%**, then **100%** (a sample of 150). Since that run's `main` (bdf2c1775, 2026-11-19), two commits changed it: #3091 (a Prod schedule decides fail-closed before it takes the overlap lock) and #3126 (a Teams or flow notice whose outcome is unknown after a 500, 502 or 504 isn't sent again). The module grew from 386 to 388 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 388 mutants, so a sample of 150 was run. The test set was every file batches 12, 174 and 206 used: test_schedules, test_schedule_locks_and_lists, test_schedule_service_edges, test_signed_out_schedules, test_failclosed_paths, test_fabric_pipeline_runs, test_fabric_connections, test_notebook_runs, test_notebook_batch, test_notebook_batch_edges, test_notebook_batch_stop, test_pipeline_schedules, test_cli_local_commands, test_integrations_scope_edges, test_integrations_workspace_scope, test_risk, test_schedule_service_mutation, test_schedule_service_boundary and test_schedule_service_uncapped. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `schedule_service.py` | the 19 files above | 150 of 388 (148 + 2) | 146 / 4 | **97.3%** | 144/148 → 144/148 | 2/2 → 2/2 | 146 / 4 | **97.3%** | 4 equivalent |

No bugs were found. No new tests were needed: each survivor is one that batch 174 found equivalent, on a line that has moved by one to five lines since.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `schedule_service.py` | 241 | `finished_at and started_at` to `or` | Equivalent, as batch 174 said (then line 240): `seconds_between` gives `None` when either time is missing, which is what the line gives. |
| `schedule_service.py` | 317 | `unlink(missing_ok=True)` to `False` for a stale takeover guard | Equivalent, as batch 174 said (then line 316): the guard was stat'ed by this same call just before; it is gone only if another process removes it in between. |
| `schedule_service.py` | 364 | `_log_stopped_run`'s `return False` to `None` | Equivalent, as batch 174 said (then line 363): its one caller only tests whether the answer is true. |
| `schedule_service.py` | 658 | the Fabric scan's pool from 8 to 9 workers | Equivalent, as batch 174 said (then line 653): the same reads run, and the results come back in order either way. |
