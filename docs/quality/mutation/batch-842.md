# Mutation testing, batch 842

A targeted score of the thread-leak guard, aimed at the code merged this week. This batch takes the mutants on the lines that one commit last changed: f071a23 (#3992, WR-967), "stop test-made awake clocks and fail modules that leave engine threads running". It gave `AwakeClock` in `awake_timer.py` a `close`: it sets a `_closed` event, which ends the ticker's loop at once, and joins the ticker unless it is the thread calling. A clock read after close starts no new ticker. It also added `tests/thread_guard.py`, which tests/conftest.py runs around every test module: `watched` lists the engine's background threads by name (kernel reader, limit and call threads, awake clocks and timers, OneLake write workers), leaving out the process's own awake clock, and `leftovers` names those started during the module that are still running once each kind's grace is over. That is 10 of `awake_timer.py`'s 72 mutants (12 lines) and all 14 of `thread_guard.py`'s.

The modules' earlier pages: `awake_timer.py` was last scored in batch 749 at **92.4%** (kinds all, 66 of 66, with 5 equivalent), as in batch 474, its first score. #3992 came after both. `thread_guard.py` has not been scored before; it is new in #3992.

The run was at `main` eebb71b (2026-12-19), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so no test was deselected.

`mutate.py` takes any path under `sidecar/`, so `tests/thread_guard.py` was given as the module. Its mutant is the guard that tests/conftest.py runs for every module in that pytest session, as well as the code that test_thread_guard tests. Two of its mutants (line 46, the `if` negated, and `or` to `and`) make `leftovers` loop for ever (the negated `if` once no thread is left, `and` while one is left within its grace); conftest's per-test time limit (300 s) failed the test, so they count as killed, not as timeouts.

For `awake_timer.py` the test set was batch 749's (test_awake_timer_mutation, test_awake_timer_mutation_b, test_awake_timer_cov8, test_awake_unbiased, test_deadlines_across_sleep, test_sql_limit_across_sleep, test_limits_across_sleep) and the file that came with #3992 (test_thread_guard). For `thread_guard.py` it was test_thread_guard. The "after" runs reran the survivors with `--only`, with the new files added. The new tests pass on DuckDB 1.5.6 and 2.0.1, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the modules as `ast.unparse` writes them. The new files are `test_awake_timer_mutation_c.py`, as `_b` exists, and `test_thread_guard_mutation_b.py`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `awake_timer.py` | test_awake_timer_mutation, test_awake_timer_mutation_b, test_awake_timer_cov8, test_awake_unbiased, test_deadlines_across_sleep, test_sql_limit_across_sleep, test_limits_across_sleep, test_thread_guard (+ test_awake_timer_mutation_c) | 10 of 72, targeted (10 + 0) | 7 / 3 | **70.0%** | 7/10 → 9/10 | none | 9 / 1 | **90.0%** | 1 equivalent |
| `tests/thread_guard.py` | test_thread_guard (+ test_thread_guard_mutation_b) | 14 of 14, targeted (13 + 1) | 12 / 2 | **85.7%** | 12/13 → 13/13 | 0/1 → 1/1 | 14 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **awake_timer.py**:
  - Closing a clock that was never read does nothing: it has no ticker to join. Before, no test closed one, so `ticker is not None and ...` could become `or` and fail on `None.join`.
  - `close` returns only once the ticker has ended. The test's clock takes 0.3 s to end its ticker once closed, so a `join(STEP - 1)`, which waits 0 s, returns with the ticker still running.
  - → `test_awake_timer_mutation_c.py`.
- **thread_guard.py**:
  - The grace is counted from when `leftovers` starts. The earlier tests' stand-in clock started at 0, so `clock() - started` could become `clock() + started`. The new test starts its clock at 5000.
  - A thread is named as soon as exactly its grace is over, after one sleep that reaches it. Before, `>=` could become `>`, which waits one more sleep.
  - → `test_thread_guard_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `awake_timer.py` | 144 | `close`'s `ticker.join(STEP + 1)` to `ticker.join(STEP + 0)` | Equivalent in practice: once `_closed` is set, the ticker's `wait` returns at once and its loop ends, so it ends well inside either wait (1 or 2 s). Only a ticker held up for over a second after close would tell them apart. |
