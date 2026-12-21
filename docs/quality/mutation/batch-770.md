# Mutation testing, batch 770

One module, scored for the first time in the debugger lane: the notebook's scratch console, which runs lines in the notebook's own session without adding cells, with a history for Up and Down and Copy to a new cell (`app/ui/nbconsole.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 69 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

axe-core is not installed where this ran, so the two notebook-console tests that run axe (Scratch runs in the session and keeps a history; Copy and Clear) were skipped. That is much of why the "before" figure is low. The new tests check those behaviours without axe.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbconsole.js` | nbconsole-coverage, notebook-console (+ nbconsole-mut770) | 60 of 69 | 14 / 46 | **23.3%** | 58 / 2 | **96.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Scratch starts closed. Its button opens it with the focus in the box, and Close Scratch (a 14 px icon) closes it. Clear is greyed out until something ran.
- Shift+Enter runs. Enter alone adds a line, and another key with Shift doesn't run anything.
- After a run the kernel shows as idle, not stopped.
- Up steps back through what ran only when the caret is at the very start with nothing selected; a line run twice in a row is kept once, and the oldest line stays put.
- Down steps forward only from the end of the box, and past the newest line gives an empty box. No other key steps.
- Up reaches back 50 lines and no further.
- Copy to a new cell adds what's typed, or else the last line that ran, as a new cell at the end of the notebook, not after the selected cell.
- A console that can't run here (the notebook runs in Fabric) has a box that can't be typed in.
- → `app/tests/browser/nbconsole-mut770.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbconsole.js` | 33 | `return null;` to `return;` | `consolePanel()` returns early only when Scratch is closed. Its caller in notebook.js passes it to `h()` as a child, which skips `null` and `undefined` alike, and `consoleRedraw` only calls it when the pane is open. |
| `app/ui/nbconsole.js` | 76 | `setSelectionRange(0, 0)` to `setSelectionRange(1, 0)` | When the end is before the start, the browser moves the start back to the end, so the caret still lands at 0 (HTML `setSelectionRange`). |
