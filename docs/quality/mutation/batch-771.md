# Mutation testing, batch 771

One module, scored for the first time in the debugger lane: tables and files dragged from the notebook's Explorer into a cell, or right-clicked for the ways to load them (`app/ui/nbdrag.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran all 60 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

`tests/ui.test.cjs` is in the set because it runs `dataItemDropText` and `dataItemLoads` on their own. It reads `docs/` and `zensical.toml`, so the run copy held those next to `app/` and `sidecar/`.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbdrag.js` | ui.test.cjs, nbdrag-coverage, notebook-drag (+ nbdrag-mut771) | 60 of 60 | 35 / 25 | **58.3%** | 50 / 10 | **83.3%** | 10 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The right-click menu on a table opens at the pointer.
- A drop into a cell's editor lands exactly where it's dropped: at the very start of the cell, inside a line (the rest of the line stays after it), and between the spaces of a line of spaces. The caret ends after what was dropped.
- A file dropped into a SQL cell is its path.
- Inside a Python string a name drops bare; after a string earlier in the cell it is still quoted.
- Plain text dropped into a cell still lands as text, as the editor does without the Explorer.
- Outside the editors, plain text over a cell isn't taken, and neither is an Explorer item over the Explorer. An item dropped on the cells' area but on no cell adds a cell that loads it under the selected cell, with no error.
- → `app/tests/browser/nbdrag-mut771.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

The editor's handlers are CodeMirror plugin handlers. CodeMirror's `runHandlers` (vendor/codemirror) stops at the first handler that returns true and calls `preventDefault`, and skips every later handler once `event.defaultPrevented` is set. Its drop cursor is an event observer, which runs whatever a handler returns.

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbdrag.js` | 97 | `return null;` to `return;` | Every caller of `dataItemFrom` only tests the result with `!item`. |
| `app/ui/nbdrag.js` | 108 | `return false;` to `return;` | `undefined` is falsy to `runHandlers`, as `false` is. |
| `app/ui/nbdrag.js` | 108 | `return false;` to `return true;` | For a drag that isn't an Explorer item, CodeMirror then calls `preventDefault` on dragover. No later dragover handler exists (the drop cursor is an observer), and the editor takes a text drop either way. |
| `app/ui/nbdrag.js` | 111 | `return false;` to `return;` | Falsy, as above. |
| `app/ui/nbdrag.js` | 111 | `return false;` to `return true;` | The handler has already called `preventDefault` (line 109), so CodeMirror skips later handlers either way. |
| `app/ui/nbdrag.js` | 115 | `return false;` to `return;` | Falsy, as above. |
| `app/ui/nbdrag.js` | 119 | `return true;` to `return;` | `preventDefault` ran on line 116, so the result is not used. |
| `app/ui/nbdrag.js` | 119 | `return true;` to `return false;` | The same. |
| `app/ui/nbdrag.js` | 135 | `return true;` to `return;` | The same. |
| `app/ui/nbdrag.js` | 135 | `return true;` to `return false;` | The same. |
