# Mutation testing, batch 565

A re-score of `kernel_sessions.py`, which keeps a kernel session per notebook: lookups, the session cap, idle sessions, renaming, stopping, deleting, shared sessions and the Sessions list. It was last scored in batch 94 at **99.3%** (kinds all, 148 of 148 mutants, 3 of them boundary mutants), with 1 equivalent mutant. Since batch 94's `main` 7be2906d5, one commit changed it: ea4b9a580 (notebook debugger hardening, round 6b: shared-session guests while paused). It grew from 148 to 150 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 150 mutants, so all of them ran. The test set was batch 94's: test_kernel_sessions, test_shared_sessions, test_engines, test_frames, test_wrangler, test_kernel_default and test_kernel_sessions_mutation. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/` (the `app` folder they name is made under the test's temporary folder), so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `kernel_sessions.py` | test_kernel_sessions, test_shared_sessions, test_engines, test_frames, test_wrangler, test_kernel_default, test_kernel_sessions_mutation | 150 of 150 (147 + 3) | 149 / 1 | **99.3%** | 146/147, no change needed | 3/3, no change needed | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Only the mutant batch 94 explained as equivalent survived, so no new tests were needed.

### Left

| Module | Line | Mutant | Why |
| --- | --- | --- | --- |
| `kernel_sessions.py` | 187 | `self.in_process and new not in self._sessions` to `or` in rename | Equivalent, as batch 94 said (line 186 then): in the engine no session is kept under a notebook's name, so nothing moves, and when the new name has a session the check inside the loop moves nothing. |
