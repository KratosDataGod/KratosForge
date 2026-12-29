# Mutation testing, batch 795

A targeted re-score of `spark_windows.py`, aimed at the code merged this week. This batch takes the mutants on the lines that two commits last changed:
- 1413d04a06 (#3924, WR-376): window frames the wrong way round answer or stop as in Spark. CURRENT ROW AND 1 PRECEDING, or 1 FOLLOWING AND CURRENT ROW, is an empty frame. 2 PRECEDING AND 3 PRECEDING, or UNBOUNDED FOLLOWING first, stops by name (`_offset`, `_check_frame_order`).
- 44fd43476b (#3923, WR-925): a window named in a WINDOW clause gets the same checks as OVER (...). The chain of named windows is followed for at most `_MOST_NAMED` links (`_resolved`).

The module's earlier pages are batch 113, batch 800 and batch 814. None of them ran these lines, which came later.

Lane B's open branch (`claude/project-thread-0549ny-mut824`, not yet on `main`) also takes #3924's lines in its batch 830, in parallel, and adds `test_spark_windows_mutation_c.py`. So this batch's file is `test_spark_windows_mutation_d.py`. The numbers here are this run's only. #3923's lines (WR-925) are in no lane B batch.

The run was at `main` 814d0d7075 (2026-12-13), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 76 of the module's 262 mutants, on the 80 lines the two commits last changed. Since then, `main` dbf44ad6cc (#3929, WR-379) changed the frame check again, for RANGE frames with decimal or interval bounds. The score above is for 814d0d7075, and the new test file passes on the new version too. The run was split into two `--only` runs of 38, added up here. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set was batch 814's (test_spark_windows, test_spark_window_wrapped, test_spark_distinct_window, test_spark_dataframe_expr_median), with test_spark_windows_mutation_b and the files that came with these commits: test_spark_reversed_frames (#3924), and test_spark_named_window_checks, test_window_key_ansi_cast and test_spark_query_corpus (#3923). No test was deselected. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each was also run by hand against the mutants it was written for, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_windows.py` | batch 814's 4 files, test_spark_windows_mutation_b, test_spark_reversed_frames, test_spark_named_window_checks, test_window_key_ansi_cast, test_spark_query_corpus (+ test_spark_windows_mutation_d) | 76 of 262, targeted (73 + 3) | 69 / 7 | **90.8%** | 68/73 → 72/73 | 1/3 → 1/3 | 73 / 3 | **96.1%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Lines 165 and 167, the rewrite of 0 FOLLOWING as a start and 0 PRECEDING as an end (`start_side == "FOLLOWING"` and `end_side == "PRECEDING"` to `!=`, and `last == 0` to `last == 1`). No test had a frame with one bound at the current row written as a number on the "wrong" side: CURRENT ROW AND 0 PRECEDING, 0 FOLLOWING AND CURRENT ROW, or 0 FOLLOWING AND 0 FOLLOWING. Spark reads each as the current row. DuckDB refuses the first two ("frame starting from current row cannot have preceding rows"), so they need the rewrite, and each mutant leaves one of them unrewritten. The new test runs all three on both cell kinds (Databricks SQL and Spark SQL).
- Line 215, `_MOST_NAMED = 32` to `33`: no test had a chain of named windows long enough to reach the limit. A chain of 32 links is followed to the frame, and lag stops on it. A chain of 33 links is not followed to its end, so that stop doesn't come.
- → `test_spark_windows_mutation_d.py`. It also pins Spark's answers for frames wholly on one side of the current row (1 FOLLOWING AND 2 FOLLOWING, 2 PRECEDING AND 1 PRECEDING, and a frame of one other row), which no test ran.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_windows.py` | 169 | `last < 0` to `last < 1` | Equivalent: it adds only `last == 0`, which turns CURRENT ROW AND 0 FOLLOWING into 0 PRECEDING AND 0 FOLLOWING. That is the same frame in DuckDB: tried for ROWS and RANGE, ordered by a number and by text, it gives the same rows. A RANGE frame ordered by text fails with a DuckDB Binder Error either way; only the operator named in that error differs. |
| `spark_windows.py` | 169 | `last < 0` to `last <= 0` (boundary) | Equivalent, for the same reason. |
| `spark_windows.py` | 172 | `first > 0` to `first >= 0` (boundary) | Equivalent, the same case the other way round: 0 PRECEDING AND CURRENT ROW becomes 0 PRECEDING AND 0 FOLLOWING, the same frame. |
