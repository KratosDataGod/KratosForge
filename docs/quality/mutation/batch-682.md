# Mutation testing, batch 682

This batch scores one module for the first time: `availability.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately. This module has no boundary mutants.
- The module answers whether an action can run here and on which engine, for one capability, one connection and the runtime the person asked for, and says what the connection is missing when it can't (`availability.py`).

The run was at `main` aa25ca38e (2026-12-03), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`). The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder that was removed when the session ended, and no folder 40 or more levels deep was left behind. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected. No mutant's run timed out.

Before the "before" run, the tests passed in a copy of `sidecar/` on its own. The module doesn't use DuckDB.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `availability.py` | test_availability (+ test_availability_mut682) | 93 of 93 (93 + 0) | 87 / 6 | **93.5%** | 87/93 → 92/93 | none | 92 / 1 | **98.9%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- When a connection lacks both a workspace and a lakehouse, the reason says the engine needs "both", and the next step joins the two actions with "and", starting the second in lower case.
- When it lacks one of them, the reason says the engine needs "one", and the next step is that one action.
- These tests are in `test_availability_mut682.py`.

### Mutants left, and why

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `availability.py` | 65 | `return ""` dropped (gives `None`) | Equivalent: both callers only test the value with `not`, and `None` and `""` are both false. |
