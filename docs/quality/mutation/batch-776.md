# Mutation testing, batch 776

One module, scored for the first time in the debugger lane: IntelliSense in Python cells: hover cards, signature help, docs for the highlighted completion, and the syntax and lint underlines (`app/ui/nbintel.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 40 of 149 candidates (`--cap 40 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here). A killed mutant here often took two to five minutes, so 60 would have passed three hours: the cap was lowered to 40.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbintel.js` | `nbintel-coverage`, `notebook-intellisense`, `notebook-lint`, `ui.test.cjs` (+ `nbintel-mut776`) | 40 of 149 | 22 / 18 | **55.0%** | 33 / 7 | **82.5%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Signature help sits 4 px above the cursor's line, and a hover card that would run off the bottom of the window is shown above the name instead (line 56, three mutants).
- A hover card for a name near the right edge of the window keeps 8 px inside it (line 54).
- Moving the cursor into a call without typing (a click or an arrow key) shows the call's signature help (line 117).
- A notebook that runs in Fabric shows no signature help and doesn't ask the kernel (line 127).
- After a hover card has been shown and closed with Esc, Esc in a cell still takes it to command mode (line 26).
- A syntax error on the first line is underlined on the first line (line 227).
- A best-practice rule that the governance settings require stays underlined after someone dismissed it, whether the settings come from the engine or from the Best practices panel already open (lines 185, 186 and 190).
- → `app/tests/browser/nbintel-mut776.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbintel.js` | 41 | `300` to `301`, the delay before a hover card goes when the pointer leaves | One millisecond more before the card is hidden. No test can tell 300 ms from 301 ms reliably. |
| `app/ui/nbintel.js` | 120 | `180` to `181`, the delay before signature help asks the kernel | As above: one millisecond on a timer. |
| `app/ui/nbintel.js` | 96 | `near.left - x` to `near.left + x` | `near` is `coordsAtPos(pos)`, a caret position, so `near.left` equals `near.right`. With the mutant the left test is always true, and the condition becomes `Math.abs(near.right - x) > 16`, which is what the original's two equal tests give. |
| `app/ui/nbintel.js` | 96 | `near.right - x` to `near.right + x` | The same as the one above, the other way round. |
| `app/ui/nbintel.js` | 96 | `Math.abs(near.left - x) > 16` to `>= 16` | It differs only when the pointer is exactly 16 px from the caret. Then the unchanged `Math.abs(near.right - x) > 16` is false (left equals right), so the `&&` is false either way. |
| `app/ui/nbintel.js` | 173 | `return null;` to `return;` in `intelLintCells` | Its only caller tests the result with `ctx ? ... : ...` and `if (ctx)`. `undefined` and `null` act the same. |
| `app/ui/nbintel.js` | 178 | `n: at[index] + 1` to `+ 2` | Nothing reads `n`: the linter uses the result's `nb`, `cells` and `cell` only. |
