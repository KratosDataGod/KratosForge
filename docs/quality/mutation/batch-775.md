# Mutation testing, batch 775

One module, scored for the first time in the debugger lane: the Parameters and Widgets bar above a notebook's cells, which shows the parameter cell's values and the Databricks widgets and keeps values typed there (`app/ui/nbinputs.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 40 of 49 candidates (`--cap 40 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here). A killed mutant here often took two to four minutes, so 60 would have passed three hours: the cap was lowered to 40.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbinputs.js` | `nbinputs-coverage`, `notebook-inputs`, `ui.test.cjs` (+ `nbinputs-mut775`) | 40 of 49 | 28 / 12 | **70.0%** | 39 / 1 | **97.5%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A True/False parameter's box shows the value the code gives it, False or True (line 81).
- Each row names its kind next to its name: a parameter's type (`str`, `bool`), a widget's kind (`dropdown`) (line 98).
- Only a value changed in the bar is marked as changed, and "Set here: ..." lists only that one (lines 99 and 109).
- Reset to code is greyed out until something is changed, works after, and is greyed out again once it has put the code's value back (line 118, three mutants).
- The Hide parameters chevron is drawn at 14 px (line 122).
- A notebook with a parameter cell and no widgets gets a Parameters bar; one with neither gets no bar and no page error (line 108, three mutants).
- → `app/tests/browser/nbinputs-mut775.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbinputs.js` | 56 | `return inputsSaving;` to `return;` in `queueInputs` | Its only callers are `setInput`, whose result goes back to a change handler that ignores it, and the Reset to code click handler, which ignores it too. Runs wait on `nbInputsSaved()`, which reads `inputsSaving` itself, so nothing anyone sees changes. |
