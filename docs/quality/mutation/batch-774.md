# Mutation testing, batch 774

One module, scored for the first time in the debugger lane: Format code in a notebook, for one cell or the whole notebook (`app/ui/nbformat.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 38 of 38 candidates (`--cap 60 --seed 7`, all of them, since there are fewer). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (2 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbformat.js` | `nbformat-coverage`, `notebook-format`, `ui.test.cjs` (+ `nbformat-mut774`) | 38 of 38 | 34 / 4 | **89.5%** | 38 / 0 | **100.0%** | 0 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Format cell on a cell Python can't read shows the reason as an error toast (an alert), not as a plain status message (line 31).
- Format notebook that leaves a cell as written reports that as an error toast too (line 39).
- A Format cell whose answer comes back after another notebook was opened says nothing in the new notebook (line 19, `||` to `&&`: with it, the second notebook got "The cell is already formatted.").
- Shift+Alt+F is listed in the Keyboard shortcuts dialog on the notebook page, and not on Home (line 52).
- → `app/tests/browser/nbformat-mut774.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbformat.js` | - | - | None left. |
