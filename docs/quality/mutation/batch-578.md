# Mutation testing, batch 578

A re-score of `kernel_proc.py`, the notebook's own Python process: starting it, requests and their answers, polls (its own and another notebook's in a shared session), stop, restart and close, guests, the result viewer's and widgets' requests, proofs, its memory and time limits, and the process tree it ends on Stop or after a crash. Batch 21 scored it at **67.3%** (point mutants, sampled), then **95.3%** with 2 Windows-only and 5 equivalent or timing mutants, and batch 163 scored its 11 boundary mutants at **45.5%**, then **100%**. Since batch 163's `main` (4ddd3662, 2026-11-18), seven commits changed it: abede28e6 (#3011) and cf9db0eaa (#3090), the debugger surviving malformed messages and a dead process; f16caef61 (#3005, Prod changes asked from threads outside the cell); 859a4a30a (#3240, Windows hardening, time limits that ignore sleep); ea4b9a580 (#3243, debugger hardening round 6b); cc5b679a1 (#3314, a crashed kernel leaves no process behind); and e490bd44a (#3354, an ended process is marked gone). It grew from 505 to 557 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 557 mutants, so a sample of 150 was run (147 point, 3 boundary). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 21's and batch 163's: test_kernel_process, test_kernel_process_edges, test_kernel_proc_mutation, test_kernel_proc_boundary, test_integrations_executions and test_notebook_out_of_room (about 90 seconds together). None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" figure re-ran the 19 survivors with `--only` and test_kernel_proc_mutation_b added. The last kills of the full run took between 5 and 85 seconds each, so no late streak of false kills was seen.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The ps test is skipped where there is no `/bin/ps` (Windows).

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `kernel_proc.py` | the 6 files above (+ test_kernel_proc_mutation_b) | 150 of 557 (147 + 3) | 131 / 19 | **87.3%** | 128/147 → 140/147 | 3/3 → 3/3 | 143 / 7 | **95.3%** | 3 Windows only, 3 equivalent, 1 not killed |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **kernel_proc.py**:
  - Renaming the notebook whose cell is running renames the owner, even with no process; renaming another notebook leaves it. With a running process, a rename and a forget are the process's answers.
  - A frame's profile, its query profile, the proof log and a finished proof are the process's answers, not None.
  - When the process ends, its reader reaps the process tree only when the tree is that process's own (`tree is not None and tree.proc is proc`); with no tree it does nothing.
  - The lakehouse is sent to the process with `guard` true when the engine has a write guard or this kernel has a write check, and false when neither.
  - A cell started plainly is not stepped and has its time limit; a cell with breakpoints or stepped has none.
  - Another notebook polling before any process has started sees the session idle (`or`, not `and`, which would read a process that isn't there).
  - A proof is unbound only in a running process.
  - A Prod change from a thread outside the cell is asked under no notebook (`lakehouse.NO_CELL`), and its answer is returned.
  - Without `/proc` (macOS), the parent links come from `ps`, with its output captured.
  - → `test_kernel_proc_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `kernel_proc.py` | 861 | `IoInfo` `c_uint64 * 6` → `* 7` | Windows only: the job object's limit structure. |
| `kernel_proc.py` | 900 | `PROCESS_QUERY_LIMITED_INFORMATION` `0x1000` → `0x1001` | Windows only, as batch 21 said (line 838 then): `OpenProcess` access rights. |
| `kernel_proc.py` | 913 | `GetProcessTimes.argtypes` `* 4` → `* 5` | Windows only: kernel32's argument types. |
| `kernel_proc.py` | 569, 674, 679 | `spawn=False` → `True` for interrupt, a widget event and `frame_wrangle` | Equivalent, as batch 21 said for `frame_wrangle` (line 630 then): the process is checked to be running just before, so there is always one and none is started. |
| `kernel_proc.py` | 278 | `daemon=True` → `False` for the thread that answers a call from the process | Not killed: it changes only whether the app waits for that thread when it exits, which no test here can see without ending its own process. |

**Main changed after this run (2026-12-03):** #3503 changed `kernel_proc.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
