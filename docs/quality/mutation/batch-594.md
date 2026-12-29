# Mutation testing, batch 594

A re-score of `retrying.py`, which says which errors are worth another try: the HTTP statuses, `Retry-After`, sending a request again, polling a long-running operation, remote engine calls, and the Windows errors around a Delta table (a log file being renamed, a file another program holds, a staged commit that lost the race, a dropped upload), with the messages for a held file. Batch 1 first scored it at **70.7%** (point mutants, 150 of 166, 99.3% after, 1 equivalent). Batch 37 scored its boundary mutants last, at **20.0%** (5 of 5, 100% after). Since batch 37's `main` (a9e1bd2e, 2026-11-15), four commits changed it: 266bade15 (product data check, #2944), 4b5761741 (a lost Windows commit race fails as a commit conflict, #3173), 859a4a30a (Windows hardening: held table files, #3240) and fb6e1a338 (Windows hardening rounds 7 and 8: held files, dropped OneLake uploads, #3443). It now has 197 mutants. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Each pytest session got a fresh temporary folder. The module has 197 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. One mutant timed out at 120 seconds (`poll_until`'s `raise PollTimedOut` removed, so a poll past its deadline never ends). It was run again with a 600-second limit in the "after" run, where the test suite's own 300-second limit for one test (`tests/conftest.py`) failed it, so it counts as killed.

The test set was batch 1's (test_retrying, test_retrying_more_edges, test_retry_after, test_remote_retry and test_retrying_mutation) and batch 37's test_boundary_mutation_2. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. Most of the new code (the held-file messages, `local_commit`) is tested through the stores in other files, so its survivors were killed with tests of the functions themselves.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 19 survivors and the timeout with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed + timeout / survived | Before | Point before → after | Boundary before → after | After: killed + timeout / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `retrying.py` | test_retrying, test_retrying_more_edges, test_retry_after, test_remote_retry, test_retrying_mutation, test_boundary_mutation_2 (+ test_retrying_mutation_b) | 150 of 197 (147 + 3) | 132 / 18 | **88.0%** | 129/147 → 146/147 | 3/3 → 3/3 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **retrying.py**:
  - `windows_file_held` needs an OSError and one of the two codes (32 or 33); a RuntimeError with the same text, os error 5, or no code isn't held.
  - `held_file_path` is the file the error names (the group, not the whole match), or None.
  - `held_write_message` is None for any other failure. With a path and no known holder it names the file in brackets; with holders it names them; without a path it asks nobody.
  - `held_file_message`'s text.
  - `lost_commit` turns a staged-commit race into delta-rs's CommitFailedError, and gives None for anything else; `commit_conflict` is that error.
  - `local_commit` returns the call's answer, tries six times, and after the sixth staged-commit race raises CommitFailedError from the OSError. Any other OSError, or a log race that isn't a staged commit, is raised as it is.
  - → `test_retrying_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `retrying.py` | 58 | `return min(default, cap)` after `when is None` dropped | Equivalent, as batch 1 said: `parsedate_to_datetime` raises on a bad date in every Python the app supports and never returns None, so the line can't run. |
