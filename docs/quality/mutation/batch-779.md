# Mutation testing, batch 779

One module, scored for the first time in the debugger lane: several selected cells in a notebook: Shift and Ctrl clicks, the selection bar, and the keys that act on the selection (`app/ui/nbselect.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 40 of 243 candidates (`--cap 40 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here). A killed mutant here often took two to five minutes, so 60 would have passed three hours: the cap was lowered to 40.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbselect.js` | `nbselect-coverage`, `notebook-select`, `notebook-command-mode`, `ui.test.cjs` (+ `nbselect-mut779`) | 40 of 243 | 27 / 13 | **67.5%** | 34 / 6 | **85.0%** | 6 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Run selected on the selection bar is greyed out while the kernel is busy and comes back when it is idle (line 30).
- Clicking into the current cell's editor ends the selection (line 82).
- Deleting the last cells of a notebook moves to the cell just before them (line 128, two mutants).
- Delete typed in the find box edits the box and deletes no cell, even with cells selected (line 303).
- Shift+Down with the focus on a ribbon button doesn't grow the selection (line 304).
- The several-cells keys are listed in Keyboard shortcuts on the notebook page and not on Home (line 274).
- → `app/tests/browser/nbselect-mut779.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbselect.js` | 60 | `nbSel.ids.size > 1` to `>= 1` in `toggleInSelection` | The selection is never left holding one cell (`moveCurrent` clears a set of one), so on entry it is empty or has two or more. It has one only when it was empty and the current cell was just added. Ctrl+click on that cell then removes it with the mutant and keeps it without. Either way `moveCurrent` gets the current cell and leaves the selection empty. |
| `app/ui/nbselect.js` | 249 | `split(/\s/, 1)[0]` to `split(/\s/, 2)[0]` | A limit of 1 or 2 gives the same first piece, and only `[0]` is read. |
| `app/ui/nbselect.js` | 312 | the `!` removed in `key === "j" && !e.shiftKey` | A plain J with several cells selected then isn't a move here, so this handler doesn't clear the selection. It passes the key on (`handled = false`), and notebook.js moves the current cell with `selectCell`, which clears a selection itself (notebook.js line 636). Shift+J gives the key `J`, so the mutant's `key === "j" && e.shiftKey` is never true. |
| `app/ui/nbselect.js` | 326 | `Date.now() - nbSel.lastD < 600` to `<= 600` | The two presses of D D would have to be exactly 600 ms apart. No test can time a key press to the millisecond. |
| `app/ui/nbselect.js` | 326 | `600` to `601` | As above: one millisecond more for the second D. |
| `app/ui/nbselect.js` | 331 | `moveSelected(-1)` to `moveSelected(-2)` on Alt+Up | `moveShown` (nbcells.js) reads only the sign of `delta` (`delta < 0`, `delta > 0`), so -2 moves the cells up one place, as -1 does. |
