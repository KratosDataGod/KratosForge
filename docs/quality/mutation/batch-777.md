# Mutation testing, batch 777

One module, scored for the first time in the debugger lane: the notebook's actions in the command bar and the next-step line under the ribbon after a run (`app/ui/nbnext.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 40 of 48 candidates (`--cap 40 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here). A killed mutant here often took two to five minutes, so 60 would have passed three hours: the cap was lowered to 40.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbnext.js` | `nbnext-coverage`, `nbnext-cov676`, `notebook-action-first`, `ui.test.cjs` (+ `nbnext-mut777`) | 40 of 48 | 33 / 7 | **82.5%** | 37 / 3 | **92.5%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- After a run, one error and two warnings read "Validate found 1 error and 2 warnings.", not "1 errors" or "2 warning" (line 59, two mutants).
- After a run of a notebook with unsaved changes, the line says "It has unsaved changes." and its Save the notebook button saves (line 62).
- The line's Close button is drawn at 14 px (line 82).
- → `app/tests/browser/nbnext-mut777.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbnext.js` | 13 | `primary: true` to `false` on Run all | `action.primary` is read only by `actionBar` in actions.js, and nothing in app/ui calls `actionBar` (its definition is the only match). No other code reads an action's `primary`. |
| `app/ui/nbnext.js` | 71 | `return null;` to `return;` in `nbNextLine` | Both callers treat the result as a yes or no: notebook.js keeps it with `.filter(Boolean)` and `refreshNbNextLine` tests `if (line)`. `undefined` and `null` act the same in both. |
| `app/ui/nbnext.js` | 74 | `state.kernel === "busy"` to `!==` in the context `nbNextLine` passes to `recommend` | `busy` is read only by `nbIdle` and `nbLocalIdle`, the availability checks of the run actions. The four recommendations point at Go to the failed cell, Validate, Save and Publish, whose checks don't read it, and their `when` and `why` don't either. A button press runs the action with a fresh context (`runAction`). |
