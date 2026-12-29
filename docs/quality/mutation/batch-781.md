# Mutation testing, batch 781

One module, scored for the first time in the debugger lane: the Variables pane's table in a notebook, with its filter, sort, sizes and the items of a variable (`app/ui/nbvars.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran all 43 candidates (`--cap 60 --seed 7`, which takes them all when there are 60 or fewer). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbvars.js` | `nbvars-coverage.test.cjs`, `notebook-variables.test.cjs`, `tests/ui.test.cjs` (+ `nbvars-mut781.test.cjs`) | 43 of 43 | 29 / 14 | **67.4%** | 43 / 0 | **100.0%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- The footer counts the variables ("1 variable", "2 variables") and adds up their memory exactly; a row with no size shows its memory, with "About ... in memory" on hover only when the memory is known.
- A value that couldn't be read ("?") says why on hover, and other values have no hover text.
- Only the sorted column carries the arrow; sorting by size puts a size of 1 before a size of 0; the open chevron is 12 pixels.
- A list shown whole has no "Showing the first" note, and a fresh list of variables from the kernel is read again when a variable is opened.
- → `app/tests/browser/nbvars-mut781.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

None: every survivor is now killed.
