# Mutation testing, batch 784

One module, scored for the first time in the debugger lane: a notebook's version history, with checkpoints, View, Compare and Restore (`app/ui/notebook-versions.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran all 55 candidates (`--cap 60 --seed 7`, which takes them all when there are 60 or fewer). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (2 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/notebook-versions.js` | `notebook-versions.test.cjs`, `notebook-versions-coverage.test.cjs`, `tests/ui.test.cjs` (+ `notebook-versions-mut784.test.cjs`) | 55 of 55 | 50 / 5 | **90.9%** | 54 / 1 | **98.2%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Only a checkpoint carries the Checkpoint badge, and each version's Delete icon is 16 pixels.
- A compare shows the first 40 lines of a cell's diff.
- A restore is kept in the Activity tray.
- → `app/tests/browser/notebook-versions-mut784.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/notebook-versions.js` | 12 | `86400000` to `86400001` | `/ 86400000` to `/ 86400001` inside `Math.round`: a day's difference is a whole number of days (give or take a DST hour), so the rounding is the same. |
