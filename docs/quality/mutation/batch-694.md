# Mutation testing, batch 694

A re-score of `environments.py`, the notebook environments: their index, their package folders, and installing and removing packages with pip in the background. It was last scored in batch 271 at **82.7%** before and **96.7%** after (150 of 190 mutants, `--kinds all`), with five equivalent mutants left; no earlier batch scored it. Since batch 271's `main` (ea988e99, 2026-11-21), two commits changed it: b634048992 (#3319, each governance error names the setting and what IT can do) and fb6e1a338a (#3443, pip's output is read as UTF-8, so a folder named outside the ANSI code page no longer fills the log with pip's own tracebacks). It still has 190 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 190 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 271's (test_environments, test_environments_edges, test_environments_package_source and test_environments_mutation), with test_environments_mutation3 added: it is on `main` since #3508 and kills mutants the others leave. None of these files reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `environments.py` | test_environments, test_environments_edges, test_environments_package_source, test_environments_mutation, test_environments_mutation3 | 150 of 190 (149 + 1) | 147 / 3 | **98.0%** | 147/149 → no change needed | 0/1 → no change needed | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found. No new tests were needed: all three survivors are mutants batch 271 already left as equivalent.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `environments.py` | 116 | `version > best[name]` to `>=` | Equivalent, as batch 271 said: an equal version is the same version either way. |
| `environments.py` | 328 | `missing = False` to `True` before the loop | Equivalent, as batch 271 said: `install_commands` always gives at least one command, and the loop sets `missing` before it is read. |
| `environments.py` | 344 | `i == len(commands) - 1` to `- 0` | Equivalent, as batch 271 said: on the last command the loop ends anyway. |
