# Mutation testing, batch 695

A re-score of `sql_worker.py`, the SQL page's run process: reading the statements, refusing what a run may not do, the DuckDB settings it locks, each statement's result streamed into an Arrow file in batches, plans and profiles, the memory watch, the error a failed run reports, and now the Delta version each lakehouse table was read at. It was last scored in batch 264, its first, at **83.3%** before and **96.0%** after (150 of 181, `--kinds all`, 6 equivalent left). Since batch 264's `main` (ea988e99, 2026-11-21), one commit changed it: d751c44ed (#3437, Compare data on the warehouse SQL page), which adds the versions read to the run's last event. It grew from 181 to 191 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 191 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The set is batch 264's (test_sql_worker_cov2, test_sql_worker_edges, test_sql_worker_inprocess, test_sql_exec and test_sql_worker_mutation) and test_sql_worker_mutation3, which is on `main` since. As in batch 264, `test_sql_exec.py::test_service_calls_are_wired_and_audited_as_intended` reads `app/src-tauri/src/watchdog.rs`, so it was left out with `--deselect`.

The machine was shared with two other mutation runs, and 26 mutants took a minute or more each, most of them kills. All 26 were run again with `--only` for the "after" figure, and each gave the same answer. The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql_worker.py` | test_sql_worker_cov2, test_sql_worker_edges, test_sql_worker_inprocess, test_sql_exec (one test deselected), test_sql_worker_mutation, test_sql_worker_mutation3 (+ test_sql_worker_mutation_b) | 150 of 191 (148 + 2) | 147 / 3 | **98.0%** | 145/148 → 146/148 | 2/2 → 2/2 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

Four mutants that batch 264 left as equivalent were in this sample and are now killed: `statement` events' `or 0` to `or 1` (line 44), progress at `>=` the interval to `>` (line 210), the sign-in wait of 600 s to 601 s (line 313) and the listening thread's `daemon=True` to `False` (line 407). test_sql_worker_mutation3, added to `main` after batch 264, pins each of them directly: a statement event without a number, a progress event exactly at the interval, the wait the engine is given, and the thread's daemon flag. Their behavior in a real run is as batch 264 said; they are no longer left.

### What the survivors were, and the tests that now kill them

- **sql_worker.py**: a statement before the last one of a script that isn't split into parts gets the parameter values too (`CREATE TEMP TABLE t AS SELECT 1 + :n AS v; SELECT v + 1 AS w FROM t` with `n` = 40 gives 42). Batch 264's test covered only a split script. → `test_sql_worker_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql_worker.py` | 126 | the first `rows` 0 to 1 | Equivalent, as batch 264 said: a split script has at least one statement, and each one sets `rows` before it is read. |
| `sql_worker.py` | 273 | `job.get('free_mb') or 0` to `or 1` | Equivalent, as batch 264 said: 0 MB and 1 MB both read "0.0 GB". |
