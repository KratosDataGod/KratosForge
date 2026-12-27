# Mutation testing, batch 780

One module, scored for the first time in the debugger lane: go to definition (F12), find references (Shift+F12) and rename (F2) for a notebook's Python names (`app/ui/nbsymbols.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 40 of 94 candidates (`--cap 40 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here). A killed mutant here often took two to five minutes, so 60 would have passed three hours: the cap was lowered to 40.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbsymbols.js` | `nbsymbols-coverage`, `notebook-symbols`, `ui.test.cjs` (+ `nbsymbols-mut780`) | 40 of 94 | 28 / 12 | **70.0%** | 36 / 4 | **90.0%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- F12 on a use of a name goes to the definition in an earlier cell, not to one further down the same cell (line 103).
- F12 on a definition stays on that definition, not on one at the same offsets in another cell (line 104).
- With no definition before the cursor, F12 goes to the first one after it (line 105).
- An engine that fails shows its reason as an error toast (an alert) (line 37).
- F2's rename box opens just under the cursor, not under the whole editor, and says "Renames 2 places." (lines 141 and 146).
- F12 is taken by the editor: the key event reaches the window already handled, so the window (WebView2's own F12 included) doesn't act on it too (line 185, two mutants).
- → `app/tests/browser/nbsymbols-mut780.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbsymbols.js` | 27 | `return null;` to `return;` in `symCellOf` | Its callers test it with `if (!cell)`, and `symDefinition` calls it only after `symLookup` has found the cell. `undefined` and `null` act the same. |
| `app/ui/nbsymbols.js` | 32 | `return null;` to `return;` in `symLookup` | Every caller tests the result with `if (!found)` or `if (!taken)`. `undefined` and `null` act the same. |
| `app/ui/nbsymbols.js` | 51 | the outside-click listener's `true` (capture) to `false` (bubble) | It would differ only if a mousedown listener stopped the event on its way up. None in app/ui does, and CodeMirror's two `stopPropagation` calls are in its key handling. The SQL grid's resize handle stops `pointerdown`, but it also cancels it, so no mousedown follows at all. |
| `app/ui/nbsymbols.js` | 104 | `p.from <= head` to `<` in `here` | Only a definition that starts right at the cursor changes. `here` then misses it, but `before` (line 103, `<=`) still has it, and as the engine lists places in order (`sorted` in nbsymbols.py) it is `before`'s last, so F12 goes to the same place. |
