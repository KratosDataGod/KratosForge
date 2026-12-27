# Mutation testing, batch 772

One module, scored for the first time in the debugger lane: notebook environments, the Environment dialog in the notebook's status bar that picks, makes and deletes an environment and installs or removes its packages with pip (`app/ui/nbenv.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran all 28 candidates (`--cap 60 --seed 7`, fewer than the cap). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (3 here).

`environments.test.cjs` runs the dialog against the real engine. `tests/ui.test.cjs` only matches the module's source text and never calls it, so it is not in the set. axe-core is not installed where this ran, so the one nbenv-sessions test that runs axe was skipped.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/nbenv.js` | environments, nbenv-coverage, nbenv-sessions (+ nbenv-mut772) | 28 of 28 | 22 / 6 | **78.6%** | 26 / 2 | **92.9%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- "Shared with" names the other notebooks that use the environment (one, then two), never this one, and isn't shown when only this notebook uses it.
- An install that is still running when the person closes the dialog doesn't open the dialog again when its check comes back.
- → `app/tests/browser/nbenv-mut772.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/nbenv.js` | 31 | `disabled: data.allowed ? null : true` to `false` | The packages box is only put in the dialog when `data.allowed` is true (line 75), so the disabled case is never drawn. |
| `app/ui/nbenv.js` | 87 | `1000` to `1001` | The install is checked one millisecond later. Nothing the person sees depends on that. |
