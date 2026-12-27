# Mutation testing, batch 530

A re-score of `git/ops.py` on today's `main`, with `--kinds all`. It runs Git's clone, fetch, pull and push in the background, with progress, cancel and how a run ends. It was last scored in batch 272 at **93.3%** (kinds all). Since then, #3240 made the run's time limit an awake-time timer (`AwakeTimer`), so a PC that slept doesn't stop a clone for time it didn't run. That is not an open bug fix, and it took the old timer's mutants away, so the module now has 147 mutants, not 153.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6, with each test set run with `-x`. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 147 mutants, so all of them ran. The test set was batch 272's (test_git, test_git_ops_edges and test_git_ops_mutation) and test_subprocess_timeouts, which #3240 added and which checks this module's timer. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out. As in test_git_ops_edges.py, a small Python program stands in for git, so no network is needed.

Before the "after" run, the new test passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. It also passes on DuckDB 2.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `git/ops.py` | test_git, test_git_ops_edges, test_git_ops_mutation, test_subprocess_timeouts (+ test_git_ops_mutation_b) | 147 of 147 (147 + 0) | 137 / 10 | **93.2%** | 137/147 → 138/147 | none | 138 / 9 | **93.9%** | 7 equivalent, 2 Windows only |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **git/ops.py**:
  - The timeout message divides the limit by 60. Batch 272's test used a limit of 150 seconds, which is 2 minutes whether a minute is 60 or 61 seconds. A limit of 180 seconds is said as 3 minutes, and as 2 with 61.
  - → `test_git_ops_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `git/ops.py` | 216 | the stdout reader's `daemon=True` to `False` | Equivalent, as batch 272 said: the reader is joined before the run ends. |
| `git/ops.py` | 221 (×3) | `read1` not used, or 4096 to 4097 | Equivalent, as batch 272 said: only how much of stderr is read at a time changes; every line is still read. |
| `git/ops.py` | 235 | the stderr tail kept at 41 lines, not 40 | Equivalent, as batch 272 said: the details are cut to the last 40 lines afterwards. |
| `git/ops.py` | 239 | the reader's join timeout 5 to 6 seconds | Equivalent, as batch 272 said: git has ended, so its output is already closed. |
| `git/ops.py` | 254 | `ok = True` to `False` on success | Equivalent, as batch 272 said: `ok` isn't read again on that path. |
| `git/ops.py` | 297 (×2) | `taskkill`'s `capture_output` and timeout | Windows only, as batch 272 said: this branch runs only where `CREATE_NEW_PROCESS_GROUP` exists. |

**Main changed after this run (2026-11-29):** #3443 (Windows hardening rounds 7 and 8) changed `git/ops.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
