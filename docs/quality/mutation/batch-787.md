# Mutation testing, batch 787

One module, scored for the first time in the debugger lane: the estimated plan view on the Warehouse page and DuckDB's plan on a lakehouse's SQL page (`app/ui/sqlplan.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 83 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here). axe-core isn't installed here, so the axe case in `output-views.test.cjs` was skipped in every run.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/sqlplan.js` | `sqlplan-coverage.test.cjs`, `output-views.test.cjs`, `tests/ui.test.cjs` (+ `sqlplan-mut787.test.cjs`) | 60 of 83 | 39 / 21 | **65.0%** | 59 / 1 | **98.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Rows Fabric didn't estimate, or estimated as something that isn't a number, show as "?"; a table is named once however often it appears.
- Each operator's share of the cost is never below 0% and shows nothing when the statement costs 0; the cost comes from the top operator when the statement has none; the heaviest operator is marked; each level is indented 18 pixels more.
- A copy of the XML that fails is said as an error; an answer that isn't a plan is shown up to 20,000 characters.
- DuckDB's steps are indented by level, say their level to a screen reader, and show their details on hover.
- → `app/tests/browser/sqlplan-mut787.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/sqlplan.js` | 46 | `\|\|` to `&&` | The statement's text is parsed but nothing shows it or reads it (`sqlPlanView` uses rows, cost and the operators only). |
