# Mutation testing, batch 830

A targeted re-score of `spark_windows.py`, aimed at the code merged this week. This batch takes the mutants on the lines that one commit last changed: 1413d04a06 (#3924, WR-376), window frames the wrong way round. Spark reads ROWS BETWEEN CURRENT ROW AND 1 PRECEDING, and 1 FOLLOWING AND CURRENT ROW, as an empty frame, where DuckDB stopped with a parser error; CURRENT ROW there is now written as 0 PRECEDING (or 0 FOLLOWING). A frame whose bounds are otherwise the wrong way round, which Spark stops on and DuckDB answered as empty, now stops by name. This is `FRAME_BOUND`, `FRAME_ORDER`, `_offset`, `_check_frame_order` and its call in `check_windows`.

The module's earlier pages: `spark_windows.py`, Spark's window functions and the windows Spark stops on, was last scored in batch 113 at **100%** (kinds all, 45 of 45), batch 800 at **100%** (5 of 192, targeted), and batch 814 at **73.3%**, then **94.1%** (101 of 192, targeted), with 6 equivalent.

Since batch 814's `main` (56edebf67), two commits changed `spark_windows.py`: #3924 above and #3923 (WR-925, a window named in a WINDOW clause gets the same checks as OVER (...)). No open fix on `main` touches the targeted lines.

The run was at `main` 4d1251cf07 (2026-12-13), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 57 of the module's 262 mutants (48 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. No test was deselected.

The test set was batch 814's (test_spark_windows, test_spark_window_wrapped, test_spark_distinct_window, test_spark_dataframe_expr_median, test_spark_windows_mutation_b) and the file that came with #3924 (test_spark_reversed_frames). Mutant 255 (a `0` in `_offset` to `1`) was run again by hand on a mutated copy, and it fails `test_bounds_the_wrong_way_round_stop_by_name`. The "after" run reran the 6 survivors with `--only`, with the new file added. The new tests pass on DuckDB 1.5.6 and 2.0.0, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The new file is `test_spark_windows_mutation_c.py`, as `_b` exists.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_windows.py` | test_spark_windows, test_spark_window_wrapped, test_spark_distinct_window, test_spark_dataframe_expr_median, test_spark_windows_mutation_b, test_spark_reversed_frames (+ test_spark_windows_mutation_c) | 57 of 262, targeted (54 + 3) | 51 / 6 | **89.5%** | 50/54 → 53/54 | 1/3 → 1/3 | 54 / 3 | **94.7%** | 3 equivalent |

`spark_windows.py` stays under 95% because its survivors are equivalent.

No bugs were found.

### What the survivors were, and the tests that now kill them

- `_check_frame_order` moves a bound of 0 that is on the wrong side: 0 FOLLOWING as the start becomes 0 PRECEDING, and 0 PRECEDING as the end becomes 0 FOLLOWING. The existing tests gave only 0 FOLLOWING AND 0 PRECEDING, which DuckDB reads as the current row once either bound is moved, so each move alone could be lost.
  - Line 165, `start_side == "FOLLOWING"` to `!=`: 0 FOLLOWING AND CURRENT ROW is the current row. DuckDB refuses it as written (a frame from a following row can't end at the current row).
  - Line 167, `end_side == "PRECEDING"` to `!=`, and `last == 0` to `last == 1`: CURRENT ROW AND 0 PRECEDING is the current row. DuckDB refuses it as written (a frame from the current row can't end at a preceding row).
  - → `test_spark_windows_mutation_c.py`. Each test checks the rows, and the bound's side in the tree.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_windows.py` | 169 | `last < 0` to `last < 1`, and to `last <= 0` | Equivalent: they differ only when the frame is CURRENT ROW AND 0 PRECEDING or 0 FOLLOWING; the mutant then also writes the start as 0 PRECEDING, and 0 PRECEDING AND 0 FOLLOWING holds the same rows as CURRENT ROW AND 0 FOLLOWING, in ROWS and in RANGE. A RANGE frame over a text column stops on DuckDB either way (only the operator its binder error names differs, + or -). |
| `spark_windows.py` | 172 | `first > 0` to `first >= 0` | Equivalent, the same way round: it differs only for 0 PRECEDING or 0 FOLLOWING AND CURRENT ROW, where the mutant also writes the end as 0 FOLLOWING, which holds the same rows. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
