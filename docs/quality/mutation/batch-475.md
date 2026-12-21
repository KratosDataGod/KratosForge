# Mutation testing, batch 475

The notebook debugger, scored for the first time, run with `--kinds all`:
- Breakpoints and stepping in a cell: the trace, pauses, Step into / over / out, Evaluate, Stop (`debugger.py`, the whole module).
- The debugger's parts of the kernel (`notebook.py`, only the lines listed below).
- The app side of the debugger (`app/ui/debugging.js`), by hand, since there is no JS mutation tool.

The scores below were re-measured on `main` 3b42256 (2026-11-28), after #3382 (Evaluate's assignments in a paused function kept on Python 3.12: `_SNAPSHOT_LOCALS`, `_UNSET` and the `assigned` overlay of `_evaluate`, `_scope` and `_pause` in `debugger.py`) and #3384 (breakpoints across Fabric .py round trips and line deletes: `notebook_formats.py`, and `dbgEdited` in `debugging.js`) were merged. The first run was at `main` c9716c4 (2026-11-26); the re-run used the same procedure, described here, and every mutant was run again, before and after, not only the new ones. #3382's code is in `debugger.py`, so it is scored with the module. `notebook_formats.py` isn't in the batch, and `dbgEdited` isn't among the hand mutants, but the two `dbgSpanGone` mutants run through it. The procedure: the runs used `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on Python 3.12.3 and DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged, because the test set takes about 100 seconds with four workers; no mutant's run timed out. Each test set was run with `-x` and `-n 4` (`-n 3` for notebook.py, which ran beside it), passed as extra pytest arguments after `--`. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. One test reads `examples/`, outside `sidecar/`, and was left out with `--deselect tests/test_notebook_parity.py::test_spark_reads_files_and_groups_like_pyspark`. Runs that reached the two-hour limit of the background job were carried on with `--only` and the indexes not yet run, with the same `--cap` and `--seed`, so every index was run once.

### What was run

- **debugger.py**: `--cap 300 --seed 7`. The module has 241 mutants (224 at c9716c4; #3382 added 17), so all were run.
- **notebook.py**: `--cap 3000 --seed 7` (the module has 2011 mutants, 2009 at c9716c4, so the plan is all of them), with `--only` set to the 113 mutants whose line is in these ranges, found from `mutate.points` by line number. The ranges are unchanged on 3b42256 (notebook.py's only change since c9716c4 is in `_merge_cell_metadata`, past them), though some of the mutants' indexes moved:
  - `_Run.set_paused` (404 to 407), `finish` clearing the pause (566) and `snapshot` reporting it (587, 588);
  - `_breakpoint_hook` and its install (719 to 739);
  - `Kernel.forget_guest` and `rename_guest` (815 to 835);
  - the debugger branches of `start` (1097 to 1100), `interrupt` (1140, 1141), `debug` (1162 to 1167), `_execute` (1206 to 1214) and `_exec_python` (1372 to 1378);
  - `_describe`, `_secret_preview`, `_debug_redacted`, `_secret_values` and `_frame_row` (1851 to 1904);
  - the secret and slow paths of `variable_detail` (1913 to 1916, 1928, 1932);
  - `_bounded` (2147 to 2179).

  At c9716c4 the first run was started with slightly wrong ranges; 16 of its mutants were outside these functions and weren't counted, and the 11 it missed were run on their own. The re-run took the 113 from the ranges at once.
- **Tests**: test_debugger, test_debugger_concurrency, test_debugger_engine, test_debugger_eval, test_debugger_hardening, test_debugger_language, test_debugger_midstep, test_debugger_robust, test_debugger_saved, test_debugger_secrets, test_debugger_soak, test_variables_secrets, test_notebook_cov3 and test_notebook_parity (the two notebook files with debugger and Variables pane tests, about 5 seconds), for both modules. The "after" runs add test_debugger_mutation.
- **debugging.js**: 13 hand mutants of its main guards, each applied to the file, run against `app/tests/browser/debugger.test.cjs` (`node --test --test-concurrency=1`, the real engine from the venv), and the file put back. The survivors were run again against that file and `app/tests/ui.test.cjs`. The "before" figure leaves out the test this batch added to `debugger.test.cjs` (`--test-skip-pattern`); the kills with several failing tests were run a second time, and failed the same tests. The mutants:
  - `dbgSpanGone`: `end > start` to `>=`, and `a <= start` to `<`;
  - the breakpoint limit: `dbgBpLimit` 100 to 101, and `set.size >= dbgBpLimit` to `>`;
  - `dbgSnapshot` and `dbgSent`: not cleared when the run ends, the gap never noted, and `"sent" || (sent && gap)` to `&&`;
  - saying a pause once: every snapshot of a pause counted as new, and a new pause never said;
  - `dbgCommand`: no one-command-at-a-time guard, and Evaluate's answer treated as a step's;
  - `dbgPausedIn`: `some` to `every`, and always false.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `debugger.py` | the 14 above (+ test_debugger_mutation) | 241 of 241 (228 + 13) | 195 / 46 | **80.9%** | 188/228 → 219/228 | 7/13 → 10/13 | 229 / 12 | **95.0%** | 12 equivalent |
| `notebook.py` (debugger parts) | the 14 above (+ test_debugger_mutation) | 113 of 2011 (112 + 1) | 96 / 17 | **85.0%** | 96/112 → 108/112 | 0/1 → 1/1 | 109 / 4 | **96.5%** | 4 equivalent |
| `app/ui/debugging.js` (by hand) | debugger.test.cjs (+ ui.test.cjs, and one new test in debugger.test.cjs) | 13 | 10 / 3 | **76.9%** | | | 12 / 1 | **92.3%** | 1 equivalent |
| `app/ui/debugging.js` (by hand, re-scored after #3412) | debugger.test.cjs (+ ui.test.cjs) | 18 | 13 / 5 | **72.2%** | | | 16 / 2 | **88.9%** | 2 equivalent |

At c9716c4, before #3382 and #3384, the figures were: `debugger.py` 181 / 43 of 224 (80.8%) → 215 / 9 (96.0%), `notebook.py` 96 / 17 (85.0%) → 109 / 4 (96.5%), and `debugging.js` 10 / 3 (76.9%) → 12 / 1 (92.3%). The lines #3382 added or changed have 19 mutants (the module has 17 more in all): 16 are killed by the 14 test files, which now hold the tests #3382 added to test_debugger_eval, and 3 are left, all in the version test (see Left), so `debugger.py`'s "after" figure falls to 95.0% though no mutant of the code that was there before now survives. Apart from those 3, 43 mutants survive before, as at c9716c4, and the batch's tests kill 34 of them, as they did then; no new mutant survives the batch's tests that a test could kill on 3.12, so no test was added in the re-run. Every test file passed on 3.12.3 and 3.13.18 on 3b42256.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **debugger.py**:
  - The limits are the documented ones: 100 breakpoints, 200 variables, 5 skipped names, 20 evaluations, 2000 characters, 10 and 3 seconds. Every test read them by name, so a changed number went unseen; the app states two of them to the person.
  - 100 breakpoints are taken and 101 refused; an expression of exactly 2000 characters is evaluated and one more is refused.
  - Resuming answers `{"resumed": action}`.
  - A command for a cell that isn't paused is refused, and nothing is queued for a later pause.
  - `stop()` says whether the cell was paused, queues a stop only then, and always marks the debugger as stopping. A pause reached after Stop was asked for (Cancel while the cell ran, and the cell caught the interrupt) ends the cell at once instead of waiting for a command.
  - Once Stop is asked for, an interrupt landing in an expression ends the cell; it isn't shown as the expression's answer.
  - `pause_here` (`breakpoint()`) is True once it has paused in the cell's code, and False for other code.
  - Variables past the describe time are listed unread, never expandable, and the time is up at the deadline itself.
  - A class body that has returned isn't kept by the debugger; a function a step started in lets go of its variables when it returns.
  - Step over a one-line loop that calls the cell's own function runs the whole loop.
  - A step that lands on a breakpoint line pauses as a step; Continue to one pauses as a breakpoint.
  - A skipped call whose module name isn't text (or is empty) is named by its function alone.
  - The trace's yes/no helpers (`_stops`, `_stops_on_return`, `_suspends`) answer False, not None. Their callers only test them for truth, so these four mutants are pinned by the helpers' own answers.
  - → `test_debugger_mutation.py`.
- **notebook.py**:
  - `breakpoint()` on a thread that runs no cell goes to the hook that was there before, with its arguments, and returns its answer.
  - Forgetting a guest in a kernel that ran nothing works; forgetting another guest leaves the paused cell paused, and forgetting its own cancels it.
  - Renaming a guest says it renamed something when only its variables moved, and when only its last cell did.
  - Cancel while paused answers `{"interrupted": True, "stopped": True}`.
  - `_bounded` with no time left gives the fallback without reading and without a timer. An opened variable past its time lists its items as unread.
  - A read that ends as its timer fires takes back the interrupt it sent; a quick read sends nothing; a timer that fires after the read ended sends nothing. These three use a stand-in for `ctypes.pythonapi` and for the timer, so nothing is raised in the test's thread.
  - → `test_debugger_mutation.py`.
- **debugging.js**:
  - `dbgSpanGone` with an empty span (`end > start` to `>=`) survived the browser test, and is killed by the existing `ui.test.cjs` test "a line counts as deleted only when one change takes all of it and its line break".
  - A snapshot with no pause while a step is on its way (`dbgGap`): when the next pause comes before the step's answer, it is said once, and the answer doesn't make the next poll of the same pause say it again. → a new test in `debugger.test.cjs`, which drives `dbgSnapshot` the way the engine's answers would arrive.

### debugging.js re-scored after #3412

#3412 (merged after the figures above) changed how the app ends a step or Evaluate on its way: each pause carries the engine's `seq`, and `dbgSnapshot` ends the command at the first snapshot whose pause has another `seq`. The hand mutants were re-run on `main` 5d5a87c0e (2026-12-07), with the same procedure, on Python 3.12 with the real engine:
- Two of the 13 mutants moved with the code they mutate: `"sent" || (sent && gap)` to `&&` is now in the branch for an engine without `seq`, and Evaluate's answer treated as a step's drops `action !== "eval"` from the new condition.
- Five mutants were added for #3412's code: the `seq` comparison in `dbgSnapshot` reversed (`!==` to `===`), the `moved` check in `dbgCommand` dropped, `dbgFrom` never set (so the `seq` path is never taken), `dbgCleanPause` dropping `seq`, and `dbgCommand`'s check that the answer is its own command's (`dbgCommands === n`) dropped.

Against `debugger.test.cjs` alone, 13 of the 18 are killed. Of the 5 survivors, 3 are killed by `ui.test.cjs`:
- `dbgSpanGone` with an empty span, as before.
- `dbgFrom` never set, and the `dbgCommands === n` check dropped, are both killed by "a debugger command's answer coming after the pause it led to leaves the keys working", the test #3412 added.

The other 2 are equivalent (see Left). No test was added and no bugs were found.

Each "after" figure is a re-run with `--only` of every survivor (for JS, each survivor again), with the new tests in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `debugger.py` | 52 | `sys.version_info < (3, 13)` to `(4, 13)`, and to `(3, 14)`, for `_SNAPSHOT_LOCALS` | Equivalent on the Python the batch runs on (3.12.3): `_SNAPSHOT_LOCALS` is True either way. They survive on 3.13 too (checked on 3.13.18 with the same tests): there the overlay only puts back what an expression assigned, which the write-through `f_locals` already holds, and an earlier expression's value gives way to the frame's newer one. The one difference found is a value another thread changes in the paused function while it is paused, after an expression assigned it: the overlay puts the expression's value back, as 3.12 does (see below). |
| `debugger.py` | 52 | `sys.version_info < (3, 13)` to `<=` | Equivalent on every version: `sys.version_info` has five fields, so it is never equal to `(3, 13)`. |
| `debugger.py` | 154, 165 | `return self._line` dropped to `None` in the line tracer | Equivalent on CPython: a local trace function that returns `None` for a line, return or exception event keeps the frame's tracer (only a `call` event's `None` turns tracing off for the frame). Checked on 3.12.3. |
| `debugger.py` | 82 | `self.depth = 0` to `1` | Equivalent: `depth` is read only by Step over, Step out and the return check, and is set from `_depth` on every resume before any of them runs. Before the first pause the mode is Continue (no depth test) or Step (stops at the first line). |
| `debugger.py` | 179 | `n = 0` to `1` in `_depth` | Equivalent: every depth is one more, and depths are only compared with each other (the saved `depth` comes from `_depth` too). |
| `debugger.py` | 102 | `add(..., tail=False)` default to `True` | Equivalent: `_exec_python` is the only caller. When the cell has a last expression, the second `add(tail, tail=True)` sets `_tail` again; when it has none, `_tail` is the body, whose `_top_line` is then never used. |
| `debugger.py` | 127 | `event == "call" and not ... CO_OPTIMIZED` to `or` | Equivalent: the global trace function only gets `call` events, so the test is true for every frame, and a function's own namespace is never read from `_scopes` (`_scope` returns `f_locals` for optimized code first). Its entry goes at its return. |
| `debugger.py` | 359 | `0 <= f_lasti` to `1 <= f_lasti`, and to `0 < f_lasti` | Equivalent: offset 0 of a generator's or coroutine's code is `RETURN_GENERATOR` (3.11 and later), never where a return event fires, so the answer is the same. |
| `debugger.py` | 359 | `f_lasti < len(code)` to `<=` | Equivalent: a frame's last instruction is always inside its code; the bound only guards the index. |
| `notebook.py` | 723 | `_routers()[0]` to `[1]` in `_breakpoint_hook` | Equivalent: stdout's and stderr's routers always get the same target for a thread (`_execute`, `_capture`, the Output widget), so either finds the same run. |
| `notebook.py` | 728 | `if not pause_here(frame): return None` negated | Equivalent: both branches return `None`. |
| `notebook.py` | 1861 | `("", False)` to `("", True)` for a hidden value in `_describe` | Equivalent: the flag is only used as `hidden or holds_secret`, and `hidden` is already true there. |
| `notebook.py` | 2166 | `timer.daemon = True` to `False` in `_bounded` | Equivalent: the timer is always cancelled in the `finally` before `_bounded` returns, so its thread ends at once and never holds up the process's exit. |
| `debugging.js` | 550 | `if (snap?.status !== "running") cell.dbgSent = null` removed | Equivalent: `dbgStartArgs` sets `dbgSent` to null before every run, and a cell that isn't running is never paused, so `dbgCommand` never reads the stale value. (Line 547 before #3412.) |
| `debugging.js` | 624 | `&& !moved` dropped from `dbgCommand`'s answer (after #3412) | Equivalent while the engine sends a `seq` with every pause, as it does: `moved` is true only when `cell.paused` has a `seq` other than the command's `dbgFrom`, and only `dbgSnapshot` sets such a pause. When it does, it ends the command first (`dbgSent` null), so `dbgSent` is no longer `"waiting"` when the answer comes and the line is never reached with `moved` true. A restart sets `cell.paused` to null, which makes `moved` false. It could matter only if a snapshot's pause lost its `seq` partway through a run, which would take the no-`seq` branch, and that branch doesn't end a waiting command. The check guards against that, and against a future change that sets a pause elsewhere. |

On Python 3.12, a function's local that another thread changes while the function is paused, after an Evaluate assigned it in the same pause, ends with the Evaluate's value: the frame's newer value wins only when it changed during an expression (a function the expression called). On 3.13 the other thread's value wins. This needs a thread started by the cell to write the paused function's variable during the pause; it is how 3.12's snapshot of `f_locals` is written back, not a mutant's survivor, and the batch leaves it as it is. To see it, pause at `r = 2` in a function `f` that sets `q = 1` and starts a thread running a nested `bump` (`nonlocal q`, waiting on an event, then `q += 10`), Evaluate `(q := 5)`, then `ev.set()`, then `q`: 3.12 answers 5 and `f` returns 5; 3.13 answers 15 and returns 15.
