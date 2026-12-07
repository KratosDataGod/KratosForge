# Mutation testing, batch 767

One module, scored for the first time in the debugger lane: Data mesh > Requests, everyone's inbox, with what waits on you, what you sent and everything (`app/ui/mesh-requests.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran all 18 candidates (`--cap 60 --seed 7`, fewer than the cap). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/mesh-requests.js` | mesh-requests, data-requests, requests-core-four, platform-coverage, platform-coverage2 (+ mesh-requests-mut767) | 18 of 18 | 13 / 5 | **72.2%** | 16 / 2 | **88.9%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- With nothing waiting on you but something you sent, Requests opens on Sent by you.
- The view picked is the one drawn as on, and only that one.
- Requests that can't be read leave the error message and no error on the page (the list is not drawn from nothing).
- → `app/tests/browser/mesh-requests-mut767.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/mesh-requests.js` | 13 | `state.view !== "metadata" \|\| state.meta.tab !== "requests"` to `&&` | Each render of a Data mesh tab makes a new `body` (`meta.js`), so whenever the view or the tab has changed, `!body.isConnected` is true and the guard still returns. |
| `app/ui/mesh-requests.js` | 13 | `state.meta.tab !== "requests" \|\| !body.isConnected` to `&&` | The same: a changed tab always comes with a disconnected `body`, so the guard returns in the same cases. |
