# Mutation testing, batch 749

A re-score of `awake_timer.py`, a time limit that counts only the time the PC is awake: `AwakeTimer`, `threading.Timer`'s interface on an awake clock, and `awake_monotonic`, a deadline clock that leaves sleep out. On Windows both read QueryUnbiasedInterruptTime; elsewhere they step every second and leave out a step far longer than asked. It was last scored in batch 474 at **92.4%** (kinds all, 66 of 66, with 5 equivalent), its first score. `main` hasn't changed the module since batch 474's `main` (a73ebb71, 2026-11-24); its one commit since 2026-11-19, #3240, is older than that run.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged. Each pytest session got a fresh temporary folder. The module has 66 mutants, so all were run. The test set was batch 474's after set (test_awake_timer_mutation, test_awake_unbiased, test_deadlines_across_sleep, test_sql_limit_across_sleep, test_limits_across_sleep, test_awake_timer_mutation_b) and test_awake_timer_cov8, which came to `main` since. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

One mutant timed out, the same one as in batch 474: line 141, the deadline clock's ticker thread made with `daemon=False`. Batch 474 ran it alone with a 900-second limit and it timed out again. Here it was run by hand in a copy of `sidecar/` with the change made: test_awake_timer_mutation fails on it (`assert ... clock._ticker.daemon`, 1 failed, 7 passed), and then pytest can't exit because the ticker never ends. So it is counted as killed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `awake_timer.py` | test_awake_timer_mutation, test_awake_unbiased, test_deadlines_across_sleep, test_sql_limit_across_sleep, test_limits_across_sleep, test_awake_timer_mutation_b, test_awake_timer_cov8 | 66 of 66 (58 + 8) | 61 / 5 (1 a timeout) | **92.4%** | 57/58 → 57/58 | 4/8 → 4/8 | 61 / 5 | **92.4%** | 5 equivalent |

No bugs were found. No new tests were needed: the five survivors are the five that batch 474 found equivalent.

### What the survivors were, and the tests that now kill them

- **awake_timer.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `awake_timer.py` | 85 | `0 <= step` to `0 < step` in `awake_after` | Equivalent, as batch 474 said: a step of exactly 0 adds 0 either way. |
| `awake_timer.py` | 129 | `0 <= step` to `0 < step` in `_step_to` | Equivalent, as batch 474 said: a step of 0 then takes the other branch, which adds 0.0 for a step that isn't above 0. |
| `awake_timer.py` | 129 | `step > 0` to `step >= 0` | Equivalent, as batch 474 said: that branch is reached only for a step below 0 or past the limit, never 0. |
| `awake_timer.py` | 129 | `step > 0` to `step > 1` | Equivalent, as batch 474 said: no step between 0 and 1 reaches that branch. |
| `awake_timer.py` | 144 | `now < self._last` to `<=` | Equivalent, as batch 474 said: when `now` equals `_last`, setting `_last` to it changes nothing, and the reading is the same. |
