# Mutation testing, batch 748

A re-score of `sql_exec.py`, the SQL page's runs: starting a lakehouse, warehouse or local project run and refusing what it may not do, the run's process and what it reports, its snapshot, pages and exports, and the clean-up of old results. It was last scored in batch 538 at **84.0%** before and **92.0%** after (kinds all), with 12 equivalent mutants, and before that in batch 263 at **76.0%** before and **94.7%** after. Since batch 538's `main` (be5ef815c, 2026-11-28), two commits changed it: #3443 (Windows hardening rounds 7 and 8: closing the app waits for every stopped run against one shared 10-second deadline, and a local run's thread is kept so the close waits for its audit line), which batch 538 named as landing after its run, and #3437 (Compare data on the warehouse SQL page: a lakehouse run keeps each table's Delta version it read). None is an open bug fix. The module grew from 946 to 949 mutants.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 949 mutants, so 150 were sampled (143 point and 7 boundary). A surviving mutant takes about 150 seconds with this test set, so the sample was run in three parts, one after the other, and their results added up: the first 34 mutants of the sample in one run (stopped there so it stayed inside the 2-hour limit for a background job), then the other 116 as two `--only` runs of 58 each.

The test set was batch 538's (test_sql_exec, test_sql_exec_cov3, test_sql_exec_edges, test_sql_exec_more_edges, test_sql_params, test_sql_statements, test_sql_page_hardening, test_export_exact, test_local_sql_stop, test_sql_exec_mutation and test_sql_exec_mutation_b) and the two files for the module added on `main` since: test_sql_exec_mutation3 (#3508) and test_sql_exec_cov5 (#3198). `test_sql_exec.py::test_service_calls_are_wired_and_audited_as_intended` reads `app/src-tauri/src/watchdog.rs`, so it was deselected, as in batches 263 and 538. The set first passed once on the unmutated copy. Six kills that came late in a run (after about 150 seconds or more) were run again with `--only` and the same set; all six were killed again. The "after" run reran the 18 survivors with `--only`, with the new file added. One of them (line 1266) still survived it, so a test was added and that mutant was run again on its own, and killed.

The new tests use a `SqlExecutions` with no worker, a stand-in worker process whose output is a list of events, and for the precondition test a warehouse lookup that fails, so no run reaches Fabric. Before the "after" run, they passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql_exec.py` | test_sql_exec (one test deselected), test_sql_exec_cov3, test_sql_exec_edges, test_sql_exec_more_edges, test_sql_params, test_sql_statements, test_sql_page_hardening, test_export_exact, test_local_sql_stop, test_sql_exec_mutation, test_sql_exec_mutation_b, test_sql_exec_mutation3, test_sql_exec_cov5 (+ test_sql_exec_mutation_c) | 150 of 949 (143 + 7) | 132 / 18 | **88.0%** | 130/143 → 135/143 | 2/7 → 3/7 | 138 / 12 | **92.0%** | 12 equivalent |

No bugs were found. The score stays below 95% because each mutant left is equivalent; most are flags (`daemon=True`, `ignore_errors=True`, `missing_ok=True`, `bufsize=1`) or a search result's `< 0` test of the kinds batches 263 and 538 left.

### What the survivors were, and the tests that now kill them

- **sql_exec.py**:
  - An export cancelled once its rows are written is stopped, not completed, and the file that reserved its name stays as it was (line 1103, the `raise` removed).
  - A script that was stopped names no failed statement (line 797, `else 0` to `else 1`). A script whose process ends before its first statement names none either, and a failed script names the one that failed.
  - A warehouse change's precondition keeps only the keys it gives, of those the app knows (line 462, `k in precondition` to `not in`).
  - A finished run just past an hour's retention loses its result, and one just inside it keeps it (line 1152, 3600 to 3601).
  - Reading goes on after a comment's `*/`: a quote just before the `*/` is part of the comment, so the `;` after it ends the statement and an `EXPORT DATABASE` after it is found (line 1266, `j + 2` to `j - 2`). A comment right after a star (`2*/* ... */`) hides what is in it.
  - A run takes exactly `MAX_STATEMENTS` (200) statements, and refuses 201 (line 386, `>` to `>=`).
  - → `test_sql_exec_mutation_c.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql_exec.py` | 657 | the worker's `bufsize=1` to `0` | Equivalent, as batch 538 said (its line 646): each line written to the worker's stdin is flushed at once, and its stdout is read line by line either way. |
| `sql_exec.py` | 673 | `minutes > 0` to `>= 0` when naming where a worker run's time limit comes from | Equivalent: with no limit (0 minutes) the run's time limit is 0, so the name is never used; a timed-out run then reports the worker's own message, and a worker run's status doesn't show the name. |
| `sql_exec.py` | 806 (×2) | `ignore_errors=True` or `missing_ok=True` to `False` when a failed script's other files are removed | Equivalent, as batches 263 and 538 said: the files were just listed, so they are there to remove. |
| `sql_exec.py` | 1023 | the export's thread `daemon=True` to `False` | Equivalent, as batch 538 said (its line 1009): the thread ends once its export is done. |
| `sql_exec.py` | 1149 | `r.ended or 0` to `or 1` in the clean-up's order | Equivalent, as batch 538 said (its line 1135): every finished run has its end time set, so the fallback is never used. |
| `sql_exec.py` | 1172 | `age > hours * 3600` to `>=` | Equivalent, as batch 538 said (its line 1158): the age is read from the clock in fractions of a second, so it is never exactly the retention time. |
| `sql_exec.py` | 1173 | `ignore_errors=True` to `False` when an earlier session's folder is removed | Equivalent, as batch 538 said (its line 1159): the folder was just listed, so it is there to remove. |
| `sql_exec.py` | 1260, 1264, 1266 (×3) | a search's `j < 0` to `j < 1` or `j <= 0` (a closing quote, a line end, a comment's `*/`) | Equivalent, as batch 263 said of the comment search (its line 1215): each search starts past the character it begins with, so what it finds is never at 0. |
