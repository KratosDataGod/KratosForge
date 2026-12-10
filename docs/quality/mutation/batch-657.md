# Mutation testing, batch 657

A re-score of `jsonfile.py`, which saves shared JSON and text files (settings, schedules, favorites) by swapping in a finished temporary file, reads them back, sets an unreadable file aside as `<name>.corrupt-<timestamp>`, and waits out Windows holding a file for a moment. Batch 3 first scored it (95.0% after), batch 207 its boundary mutants, and batch 215 last scored it at **98.8%** (kinds all, uncapped), with 1 equivalent mutant. Since that run's `main` (ddc89182d, 2026-11-20), two commits changed it: #3240 (Windows hardening: held table files, long-path messages) and #3419 (a damaged file is "failed" in the MCP server). They added `damaged`, `path_too_long`, `long_path_named` and `read_bytes`, and the module grew from 83 to 105 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 105 mutants, so all of them ran. The test set was batch 215's (its ten files and test_jsonfile_uncapped), plus test_jsonfile_cov3 and test_jsonfile_cov4, which are on `main` today and test this module. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 19 survivors with `--only`, with the new test file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `jsonfile.py` | test_json_files, test_file_replace, test_state_writes, test_meta_atomic_save, test_jsonfile_mutation, test_jsonfile_set_aside_same_tick, test_jsonfile_boundary, test_file_locks, test_startup_after_power_loss, test_settings_files_fuzz, test_jsonfile_uncapped, test_jsonfile_cov3, test_jsonfile_cov4 (+ test_jsonfile_mutation_b) | 105 of 105 (102 + 3) | 86 / 19 | **81.9%** | 84/102 → 101/102 | 2/3 → 2/3 | 103 / 2 | **98.1%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **jsonfile.py**:
  - The error for a damaged file is a plain `ValueError` marked `damaged_file = True`.
  - A path past Windows' 260 characters on a PC with long paths turned off is refused in words that name the file and its length, keeping `errno`. A failure that isn't an `OSError` is not a long path.
  - `long_path_named` raises those words in place of the `OSError`, from it, and lets any other `OSError` through as it is.
  - `read_bytes` gives the whole file, or its first `limit` bytes. A file held for a moment is opened again after 0.05, 0.1, 0.2, 0.4 and 0.8 seconds. Still refused after six tries, the error names the file (asked as "read"), or is the error itself when there are no words for it.
  - → `test_jsonfile_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `jsonfile.py` | 188 | `when > newest` to `>=` in naming a set-aside copy | Equivalent, as batches 207 and 215 said (their line 151): a stamp equal to the newest so far leaves the newest the same. |
| `jsonfile.py` | 239 | `raise AssertionError("unreachable")` removed at the end of `read_bytes` | Equivalent: the loop's last try always returns or raises, so the line is never reached. |
