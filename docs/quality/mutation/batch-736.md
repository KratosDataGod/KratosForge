# Mutation testing, batch 736

A re-score of `integrations/executions.py`, the runs that external tools start: output limits, records on disk, the wait, stops and cancels, the SQL slot and the cells of a notebook run. Batch 23 first scored its point mutants at **77.3%** before and **98.0%** after (150 of 157); batch 165 scored its six boundary mutants at **16.7%** before and **66.7%** after; batch 219 ran every mutant (uncapped, `--kinds all`) and scored it at **96.3%** before and **96.9%** after (163 of 163), with two equivalent and three timing-only mutants left. Since batch 219's `main` (ddc89182d, 2026-11-20), git shows no commit on it. It still has 163 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 163 mutants, so a sample of 150 was run. A surviving run of the test set takes about 45 seconds, so the 150 sampled mutants were run as two `--only` halves of 75 each, one after the other, and their results added up. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set is batch 219's (test_attach_race, test_integrations_app, test_integrations_executions, test_integrations_executions_boundary, test_integrations_executions_edges, test_integrations_executions_mutation, test_integrations_registry_edges and test_integrations_executions_mutation2), with test_integrations_executions_mutation3 added: it is on `main` since #3508 and holds the clock for the two deadlines batch 219 left as timing only. None of these files reads `docs/`, `examples/` or `app/`, so nothing was left out.

The kills at the end of the second half all took about 45 seconds, because the files that kill them run last. Three kills were applied by hand to a copy of `sidecar/` and the set run without `-x`: the two boundary mutants batch 219 had left (lines 280 and 383) each failed one real test in test_integrations_executions_mutation3, and the slowest kill (line 277, 339 seconds, `if ctx.cancelled` negated) failed 13 real tests, because every call that waits cancels its own run.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `integrations/executions.py` | test_attach_race, test_integrations_app, test_integrations_executions, test_integrations_executions_boundary, test_integrations_executions_edges, test_integrations_executions_mutation, test_integrations_registry_edges, test_integrations_executions_mutation2, test_integrations_executions_mutation3 | 150 of 163 (144 + 6) | 147 / 3 | **98.0%** | 141/144 → no change needed | 6/6 → no change needed | 147 / 3 | **98.0%** | 2 equivalent, 1 timing only |

No bugs were found. No new tests were needed: all three survivors are mutants batch 219 already left.

Batch 219 left two boundary mutants as timing only, as batch 165 had: a run waited for until `time.monotonic() > deadline` instead of `>=` (line 280), and a cancelled run's kernel stopped while `time.monotonic() <= deadline` instead of `<` (line 383). That no longer holds. test_integrations_executions_mutation3 gives the module a clock the test holds, so a call answers at exactly its deadline and a stop ends a kernel still running once its grace is up, and both mutants are killed in this run.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `integrations/executions.py` | 93 | after the output cut, the budget left set to `1`, not `0` | Equivalent, as batches 23 and 219 said: every later item's JSON is longer than one character, so it is cut just the same. |
| `integrations/executions.py` | 329 | `have_slot = False` to `True` before the SQL slot is waited for | Equivalent, as batches 23 and 219 said: the first thing the `try` does is set `have_slot` from the slot's `acquire`, so the first value is never read. |
| `integrations/executions.py` | 306 | a cancel waits 3 × the grace period, not 2 | Timing only, as batches 23 and 219 said: it changes only how long a cancel waits for work that hasn't stopped, and a test of it would be slow and depend on timing. |
