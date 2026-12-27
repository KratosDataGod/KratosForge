# Mutation testing, batch 785

One module, scored for the first time in the debugger lane: the SQL result grid, with its selection, keys, Copy as menu, column widths, Columns... and column statistics (`app/ui/sqlgrid.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 359 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here). axe-core isn't installed here, so the axe case in `sql-exec.test.cjs` was skipped in every run.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/sqlgrid.js` | `sqlgrid-coverage.test.cjs`, `sql-exec.test.cjs`, `tests/ui.test.cjs` (+ `sqlgrid-mut785.test.cjs`) | 60 of 359 | 36 / 24 | **60.0%** | 55 / 5 | **91.7%** | 4 equivalent, 1 not proven |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A later page numbers its rows from where it starts (21, 22, 23).
- "No rows match the filters." shows only when filters leave no rows of a result that has some: not with rows on the page, not on an empty result, not without a count of every row.
- Two grids keep their own column widths; Arrow Right and Arrow Left on a width handle widen and narrow the column by 16 pixels.
- The Copy as menu starts groups at Copy as CSV and at Open value; the Copied note says "1 row"; a selection of two cells is counted; copying a block takes only its columns.
- Columns... moves a column up one place; the histogram's tallest bar is full height and the others in proportion.
- Only the focused cell carries the focus mark; a drag that started outside the grid doesn't select a block; a click on a cell or a row's number low in the grid doesn't scroll it.
- Right-click on a row's number or a header asks for no menu; right-click inside the selection keeps it, and outside it selects that cell.
- → `app/tests/browser/sqlgrid-mut785.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/sqlgrid.js` | 64 | `0` to `1` | Not proven equivalent, and left. After Enter, `timers[i]` is 1 instead of 0, and it is only passed to `clearTimeout`. Timers and intervals share one id pool, so `clearTimeout(1)` would cancel id 1 if that were still a live interval. No test here shows which timer holds id 1 when the grid's filter runs. |
| `app/ui/sqlgrid.js` | 64 | `450` to `451` | A filter box waits 451 ms in place of 450 before it filters; nothing can tell. |
| `app/ui/sqlgrid.js` | 91 | `??` to `\|\|` | `r.all_rows ?? 0` to `\|\| 0`: the two differ only for a falsy count, and every falsy count gives 0 either way. |
| `app/ui/sqlgrid.js` | 124 | `1` to `2` | The next grid id counts up by 2 in place of 1: ids stay unique, which is all they are for. |
| `app/ui/sqlgrid.js` | 299 | `-` to `+` | End sets the column to `cols + 1` (or the row to `rows + 1`) in place of `- 1`, but `sqlGridMove` clamps both to the last one. |
