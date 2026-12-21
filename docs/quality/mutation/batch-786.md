# Mutation testing, batch 786

One module, scored for the first time in the debugger lane: the Warehouse page's query history kept on this PC, and the History tab (`app/ui/sqlhistory.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 78 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (1 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/sqlhistory.js` | `sqlhistory-coverage.test.cjs`, `query-history.test.cjs` (+ `sqlhistory-mut786.test.cjs`) | 60 of 78 | 38 / 22 | **63.3%** | 58 / 2 | **96.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A run's SQL is kept whole up to 20,000 characters and cut after, marked cut only then; an error keeps its first 120 characters; entries that aren't runs are skipped.
- History at exactly 500,000 characters keeps every run, and one more character drops the oldest; a warehouse's own older runs go down to its newest.
- Over the budget the run with the oldest time goes first, a run with time 0 counting as oldest, whichever order the storage lists its keys in.
- A full storage with no older run to drop is given up on after one write; a full storage is tried 500 times, dropping a run each time, and no more.
- The History list keeps its filter, shows a run's time and a change's affected rows; Clear history asks in red, naming "1 run"; the insights' icons are 14 pixels.
- → `app/tests/browser/sqlhistory-mut786.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/sqlhistory.js` | 33 | `<` to `<=` | `i <= localStorage.length` asks for one key past the end, which is null, and `null?.startsWith` skips it. |
| `app/ui/sqlhistory.js` | 46 | `return false;` to `return;` | `return false` to `return`: the callers test `!dropOldest()` and `&& dropOldest()`, where undefined acts as false. |
