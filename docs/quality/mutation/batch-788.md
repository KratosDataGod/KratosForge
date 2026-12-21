# Mutation testing, batch 788

One module, scored for the first time in the debugger lane: saved and shared queries on the Warehouse page: the Queries tab and Save query (`app/ui/sqlqueries.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 64 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (3 here). axe-core isn't installed here, so the axe case in `lakehouse-saved-queries.test.cjs` was skipped in every run.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/sqlqueries.js` | `sqlqueries-coverage.test.cjs`, `lakehouse-saved-queries.test.cjs`, `saved-queries.test.cjs`, `tests/ui.test.cjs` (+ `sqlqueries-mut788.test.cjs`) | 60 of 64 | 38 / 22 | **63.3%** | 58 / 2 | **96.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- While the list is read, the Queries tab says so without its filter.
- The filter is kept across a redraw; only another warehouse's name is shown on a query; the icons are 14 pixels.
- A refused delete and a failed save are said as errors.
- Save writes back to the tab's file with its own title, description and warehouse (an empty one stays empty), toasts where it went, and gives back the new version.
- Save as new fills its fields from the tab's file, within their limits of 100 and 200 characters, with the places read first; a new tab's name is offered; Save is held while it saves.
- → `app/tests/browser/sqlqueries-mut788.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/sqlqueries.js` | 88 | `false` to `true` | `asNew = false` to `true`: the only caller (query.js `saveQuery`) always passes `asNew` itself, so the default is never used. |
| `app/ui/sqlqueries.js` | 107 | `true` to `false` | `done = true` to `false` in `finish`: a second `resolve` on a settled promise does nothing. |
