# Mutation testing, batch 691

A re-score of `workloads/notify.py`, which tells Teams channels when incidents open, recover or escalate: routes, quiet hours, digests, the SQLite outbox, a failing route's rest, and posts that may have arrived and are never sent twice. It was last scored in batch 251 at **87.8%** before and **97.3%** after (all 376 mutants, `--kinds all`), with ten equivalent mutants left. Batch 142 sampled it first, at **83.3%** before and **96.7%** after. Since batch 251's `main` (ddc89182d, 2026-11-20), two commits changed it: 859a4a30a8 (#3240, Windows hardening: time limits ignore sleep, held table files, long-path messages) and 4d5a5dddf5 (#3664, fuzzing the Teams outbox among other readers: a kept row of an odd shape is refused by name). It now has 397 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 397 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" figure is a run of the nine survivors again (`--only`) with the new file added.

The test set was batch 251's, including test_notify_uncapped. As in batch 251, test_redact and test_sqlite_durability were left out to keep each mutant's run short. None of the files run reads `docs/`, `examples/` or `app/`, so nothing was left out for that.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `workloads/notify.py` | test_notify_mutation, test_notify_delivery, test_notice_failure_kinds, test_notice_failures, test_notice_locked_outbox, test_notice_retries, test_platform_notify, test_platform_notify_mutation, test_alert_to_incident_e2e, test_incidents, test_schedules, test_governance_notices, test_agent_clock_jumps, test_retention_edges, test_sqlite_stores, test_store_upgrades, test_workload_store_faults, test_sqlite_connections_closed, test_shortcut_watch, test_notify_uncapped (+ test_workloads_notify_mutation_b) | 150 of 397 (145 + 5) | 141 / 9 | **94.0%** | 137/145 → 139/145 | 4/5 → 5/5 | 144 / 6 | **96.0%** | 6 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **workloads/notify.py**: three survivors were in `_row_lines`, the check #3664 added that refuses a kept message whose row has an odd shape.
  - Any one bad field is enough to refuse the row: a created time that is not a number, not finite, below 0 or past the year 3000, a wait or attempt count that is not finite, a title or lines that are not text, or a route that is not text. The tests only had rows where the lines could not be read, so `or` to `and` across the checks survived.
  - A row with no wait time (`not_before` NULL) is read as 0 and still sent, not refused.
  - A created time of exactly 0 is still a time (`0 <= created`, not `0 < created`).
  - → `test_workloads_notify_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `workloads/notify.py` | 95 | `return False` in the `ImportError` branch to `None` or `True` (2 mutants) | Equivalent, as batch 251 said: requests and urllib3 ship with the engine, so the import never fails (the line is `pragma: no cover`). |
| `workloads/notify.py` | 297 | `lastrowid or 0` to `or 1` | Equivalent, as batch 251 said: an INSERT always gives a row id, so the fallback is never used. |
| `workloads/notify.py` | 368 | `_settle_gone`'s `return True` with nothing kept, to `False` | Equivalent, as batch 251 said: only `done` reads the answer, and it keeps an id just before, so nothing kept never reaches it. |
| `workloads/notify.py` | 404 | `_is_gone`'s `return False` to `None` | Equivalent, as batch 251 said: every caller only tests whether the answer is true. |
| `workloads/notify.py` | 467 | `not_before or 0` to `or 1` | Equivalent: the fallback is only there to make a NULL wait a finite number, and 1 is as finite as 0. |
