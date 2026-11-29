# Mutation testing, batch 538

A re-score of `sql_exec.py`, the SQL page's runs: starting a lakehouse, warehouse or local project run and refusing what it may not do, the run's process and what it reports, its snapshot, pages and exports, and the clean-up of old results. Batch 263 scored it for the first time, at **76.0%** before and **94.7%** after (kinds all), with 8 equivalent mutants. Since batch 263, `main` changed the module three times: #3191 keeps the SQL temp folder out of OneDrive (a folder set there is not used), #3240 times a run's limit on awake time only, waits for each run's reader when the app closes and names a too-long export path, and #3242 lets a DuckDB query parameter come first in the select list.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Each test set was run with `-x`. The module now has 946 mutants, so 150 were sampled (147 point and 3 boundary). The test set was batch 263's: test_sql_exec, test_sql_exec_cov3, test_sql_exec_edges, test_sql_exec_more_edges, test_sql_params, test_sql_statements, test_sql_page_hardening, test_export_exact, test_local_sql_stop and test_sql_exec_mutation. `test_sql_exec.py::test_service_calls_are_wired_and_audited_as_intended` reads `app/src-tauri/src/watchdog.rs`, so it was deselected, as in batch 263. The set first passed once on the unmutated copy. The "after" run re-ran the 24 survivors with the new file added.

The new tests use a `SqlExecutions` with no worker, a clock that only moves when the test moves it, and a stand-in process whose stdin is a text buffer. The link test makes a symbolic link and skips where that isn't allowed. Before the "after" run, they passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql_exec.py` | test_sql_exec (one test deselected), test_sql_exec_cov3, test_sql_exec_edges, test_sql_exec_more_edges, test_sql_params, test_sql_statements, test_sql_page_hardening, test_export_exact, test_local_sql_stop, test_sql_exec_mutation (+ test_sql_exec_mutation_b) | 150 of 946 (147 + 3) | 126 / 24 | **84.0%** | 124/147 → 136/147 | 2/3 → 2/3 | 138 / 12 | **92.0%** | 12 equivalent |

No bugs were found. The score stays below 95% because each mutant left is equivalent; most of them are a `daemon=True`, `ignore_errors=True` or `missing_ok=True` flag of the kind batch 263 left.

### What the survivors were, and the tests that now kill them

- **sql_exec.py**:
  - A SQL temp folder set outside OneDrive is used, and one set inside OneDrive is not (line 326, `and` to `or`).
  - A run's seconds are from its start to its end on the monotonic clock, not from when the run was made (line 224, `is not None` to `is None`).
  - A warehouse change's statements lose the BEGIN TRAN and COMMIT that wrap them, so a dry run judges one statement (line 383).
  - A warehouse change with a malformed precondition is never sent, and says why (line 432, the `raise` removed).
  - A warehouse run is given the warehouse token when its worker asks, and a lakehouse run is told the question is unknown (line 676).
  - A sorted page that reaches the last row has no next page (line 934, `+` to `-`).
  - An earlier session's run folder that is a link keeps the spill it points at (line 1156, and `_linked`'s result dropped at line 1173).
  - An earlier session's result just past an hour's retention is removed (line 1158, 3600 to 3601).
  - A spill folder that is missing or is a file is not taken as quiet (line 1175, `return False` dropped or made `True`).
  - A local run whose temp files reach the project's limit names that limit (line 1301, the `return` dropped). test_disk_full already checks this, but it isn't in the set.
  - → `test_sql_exec_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql_exec.py` | 442 | `_cleaned_at_start = True` to `False` | Equivalent, as batch 263 said: every start then repeats the earlier-sessions sweep, which only finds folders this session doesn't know, and a run's folder is made after the sweep. |
| `sql_exec.py` | 646 | the worker's `bufsize=1` to `0` | Equivalent: each line written to the worker's stdin is flushed at once, and its stdout is read line by line either way. |
| `sql_exec.py` | 819, 1009 | the local run's and the export's thread `daemon=True` to `False` | Equivalent, as batch 263 said of the call thread: the thread ends once its run or export is done. |
| `sql_exec.py` | 794 (2), 871, 1159 | `ignore_errors=True` or `missing_ok=True` to `False` when a run's files or an earlier session's folder are removed | Equivalent, as batch 263 said: the files were just listed, or the folder was made when the run started, so they are there to remove. |
| `sql_exec.py` | 945 | `zip(..., strict=True)` to `False` over a batch's columns | Equivalent, as batch 263 said: a record batch's columns all have its number of rows. |
| `sql_exec.py` | 1135 | `r.ended or 0` to `or 1` in the clean-up's order | Equivalent: every finished run has its end time set, so the fallback is never used. |
| `sql_exec.py` | 1158 | `age > hours * 3600` to `>=` | Equivalent: the age is read from the clock in fractions of a second, so it is never exactly the retention time. |
| `sql_exec.py` | 1234 | `j < 0` to `j < 1` after looking for a comment's `*/` | Equivalent, as batch 263 said: the search starts two characters past the `/*`, so it never finds `*/` at 0. |

**Main changed after this run (2026-11-29):** #3443 (Windows hardening rounds 7 and 8) changed `sql_exec.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
