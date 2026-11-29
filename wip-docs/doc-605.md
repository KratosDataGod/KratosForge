# Mutation testing, batch 605

A re-score of `file_locks.py`, which names the program that holds a file open when Windows refuses to replace it (the Restart Manager session, its sizes and retries, and the message), and now also says when a file is read-only, when Windows Security blocked it, and when Windows won't let the app write in a folder. It was last scored in batch 96 at **97.3%** (kinds all, 74 of 74), with 2 equivalent mutants. Since that run's `main` (5f0b593e2, 2026-11-18), two commits changed it: f9d39cdf9d (read-only and blocked saves, #3012) and 859a4a30a8 (held table files and long-path messages, #3240). It now has 96 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 96 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 96's: test_file_locks and test_file_locks_mutation. Neither reads `docs/`, `examples/` or `app/`. The Restart Manager is only on Windows, so the tests answer its calls with a stand-in for `rstrtmgr.dll`, as in batch 96. New tests were written for 3 of the 6 survivors; the other 3 are equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 6 survivors with both files above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `file_locks.py` | test_file_locks, test_file_locks_mutation (+ test_file_locks_mutation_b) | 96 of 96 (95 + 1) | 90 / 6 | **93.8%** | 89/95 → 92/95 | 1/1 → 1/1 | 93 / 3 | **96.9%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **file_locks.py**:
  - A new file that Windows Security stops in a folder is named as blocked by Windows Security, as an `OSError` that keeps its code and the path.
  - Both of Defender's codes, 225 and 226, count as blocked, and 224 and 227 don't.
  - Only a `PermissionError` with "Access is denied" (5) is named as a folder the app can't write in. An `OSError` with code 5, or a `PermissionError` for a held file (32), is not.
  - → `test_file_locks_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `file_locks.py` | 79 | the needed count's start value 0 to 1 | Equivalent, as batch 96 said (line 76 then): Restart Manager only writes this value, and it is read only after a call has set it. |
| `file_locks.py` | 79 | the returned count's start value 0 to 1 | Equivalent, as batch 96 said (line 76 then): it is set to the buffer's length before every call. |
| `file_locks.py` | 115 | `return False` to `return None` in `_read_only` when the file can't be read | Equivalent: its one caller, `explain`, only tests the result's truth. |
