# Mutation testing, batch 768

One module, scored for the first time in the debugger lane: Data mesh > Home, the mesh as each of its people sees it, with My team, On call and Organization views (`app/ui/mesh-home.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran all 38 candidates (`--cap 60 --seed 7`, fewer than the cap). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (3 here).

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/mesh-home.js` | mesh-home, mesh-home-coverage, mesh-home-coverage3 (+ mesh-home-mut768) | 38 of 38 | 34 / 4 | **89.5%** | 38 / 0 | **100.0%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Home opens on the view chosen last time on this PC (Organization here), even when My team would be the first choice, and the view it opens on is drawn as on.
- An answer that comes back after you moved to Requests doesn't put Home's views (My team, On call, Organization) on the Requests tab.
- An answer from an earlier drawing of Home, coming back after the newer one, doesn't replace the newer one's project line.
- → `app/tests/browser/mesh-home-mut768.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| | | | None. |
