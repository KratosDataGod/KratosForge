# Mutation testing, batch 773

One module, scored for the first time in the debugger lane: the notebook's find and replace bar, which searches every cell and, when asked, the cells' outputs (`app/ui/nbfind.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 40 of 311 candidates (`--cap 40 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (8 here). A killed mutant here often took two to five minutes, so 60 would have passed three hours: the cap was lowered to 40. The eight timeouts were run a second time on their own and timed out again.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbfind.js` | `nbfind-coverage`, `nbfind-coverage3`, `notebook-find`, `notebook-find-edges`, `ui.test.cjs` (+ `nbfind-mut773`) | 40 of 311 | 24 / 16 | **60.0%** | 33 / 7 | **82.5%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- With Outputs ticked, a table output that has no rows is skipped and the search still counts, with no page error (line 30).
- When the 5,000 cap is reached in one output and the next output has a match too, the count reads "1 of 5000+", not 5,001 (line 57).
- Typing in another cell keeps the current match where it was when it is in the first cell ("2 of 3" stays "2 of 3") (line 106).
- The count is red only when nothing matches (line 206), and Previous, Next, Replace and Replace all are greyed out until there is a match (lines 416 and 425).
- The bar's Previous and Next icons are drawn at 14 px (line 416).
- Closing the bar (Esc) takes the match marks out of the cells (line 241).
- Ctrl+S in command mode saves the notebook and doesn't open the find bar (line 453).
- → `app/tests/browser/nbfind-mut773.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbfind.js` | 38 | `opts.limit ?? 5000` to `opts.limit \|\| 5000` | They differ only for a limit of 0 (or another falsy number). The bar passes no limit and Replace all passes `Infinity`; nothing passes 0. |
| `app/ui/nbfind.js` | 61 | `m.index + m[0].length` to `-` in an output match's `to` | An output match's `to` is never read: the editor marks skip output matches (line 178), Show returns before it selects text for one, Replace and Replace all skip them, and keeping the current match (line 107) compares `from`. |
| `app/ui/nbfind.js` | 136 | `return null;` to `return;` in `findOutputMarks` | Its one caller that uses the result tests it with `if (range)`. `undefined` and `null` act the same. |
| `app/ui/nbfind.js` | 154 | `: -1` to `: -2` for the current output match's place | `at` is only compared with a range's index (`i === at`), which is never negative, so -1 and -2 both match nothing. |
| `app/ui/nbfind.js` | 214 | `openFind(replace = false)` default to `true` | Every caller passes the argument: the keydown handler (`key === "h"`) and the Find and replace button (`true`). The default is never used. |
| `app/ui/nbfind.js` | 290 | `(delta > 0 ? -1 : 0)` to `: 1` in `findStep` | That branch runs only when there are matches and `current` is -1. `findRecompute` sets `current` to 0 or more whenever there is a match (lines 102 to 110), and -1 only when there are none, where `findStep` returns first. |
| `app/ui/nbfind.js` | 435 | `focus({ preventScroll: true })` to `false` when the bar is redrawn | The control that gets focus back is in the find bar, which is sticky at the top of the cells and so always in view. A probe that stepped Next through matches in a 60-cell notebook and redrew it found the same scroll positions with and without the mutant. |
