# Mutation testing, batch 797

A targeted re-score of two modules, aimed at the code merged this week. This batch takes the mutants on the lines that two commits last changed:
- e8815f02f6 (#3906, WR-696): Windows sweep. A notebook rename now waits out a virus scanner or the indexer, as a file replace already did. The new `jsonfile.rename` tries again while Windows refuses it (PermissionError) for about 1.5 s. Then it raises the error that names the file and, where Windows says, the program holding it.
- c5832ef9e2 (#3883, WR-920): the agent's crash log is kept small too, and a trim keeps reports written while it reads (`logs.trim_crash_log`'s second read).

The same two commits also changed `notebook.py`, `notebook_resources.py`, `notebook_versions.py`, `server.py` and `support_bundle.py`. Their changed lines are calls, docstrings and comments, which give no mutant, so those modules aren't in this batch.

The modules' earlier pages are `jsonfile.py`'s batches 3, 207, 215 and 657, and `logs.py`'s batch 58. None of them ran these lines, which came later.

Lane B's open branch (`claude/project-thread-0549ny-mut824`, not yet on `main`) also takes #3906's `jsonfile.py` lines in its batch 834, in parallel, and adds `test_jsonfile_mutation_c.py`. So this batch's file is `test_jsonfile_mutation_d.py`. The numbers here are this run's only. `logs.py`'s WR-920 line is in no lane B batch.

The run was at `main` 814d0d7075 (2026-12-13), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 11 of `jsonfile.py`'s 134 mutants (18 lines) and 1 of `logs.py`'s 56 (12 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set, the same for both modules, was test_file_replace (#3906), the jsonfile files (test_jsonfile_boundary, test_jsonfile_cov3, test_jsonfile_cov4, test_jsonfile_mutation, test_jsonfile_mutation_b, test_jsonfile_set_aside_same_tick, test_jsonfile_uncapped), test_logs_json, test_logs_mutation, test_agent_crash_report and test_engine_crash_report (#3883). One test was deselected: `test_engine_crash_report.py::test_crash_reports_are_never_sent_anywhere` reads `app/src-tauri/src/crash.rs`, which isn't in the copy of `sidecar/` the tool runs in. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivor with `--only`, with the new file added.

The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. It was also run against its mutant by hand, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `jsonfile.py` | the 12 files above (+ test_jsonfile_mutation_d) | 11 of 134, targeted (11 + 0) | 10 / 1 | **90.9%** | 10/11 → 11/11 | none | 11 / 0 | **100%** | none |
| `logs.py` | the 12 files above | 1 of 56, targeted (1 + 0) | 1 / 0 | **100%** | 1/1 | none | 1 / 0 | **100%** | none |

No bugs were found.

### What the survivor was, and the test that now kills it

- `jsonfile.py` line 165, `raise held from exc` removed in `rename`: the tests that run out of tries got None back from `file_locks.locked_error`. That is what it gives for a PermissionError without Windows' error code, so the raise on the line before ran instead. With the raise removed, a rename still refused after its last try returns as if it had worked. The new test gives `locked_error` the error that names the file and the program. It checks that this is the error raised, that the PermissionError is its cause, and that it named the file being renamed. `locked_error` is patched on the `file_locks` module, not on `time` or `os`, so the shared-clock guard has nothing to say.
  - → `test_jsonfile_mutation_d.py`.

The one `logs.py` mutant (line 136, the `while more := f.read()` loop negated) was killed by the tests that came with #3883.

### Left

None.
