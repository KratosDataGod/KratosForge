# Mutation testing, batch 765

One module, scored for the first time in the debugger lane: Data mesh > Domains > Map, which starts at the organization's domains, opens one to show each project's layers, products and readers, and opens a layer of the project on this PC to show a table's whole lineage (`app/ui/meshflow.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 100 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (2 here).

`tests/ui.test.cjs` is in the set because it runs `mfLineage` on its own. It reads `docs/` and `zensical.toml`, so the run copy held those next to `app/` and `sidecar/`.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/meshflow.js` | ui.test.cjs, meshflow-cov676, meshflow-coverage, mesh-overview (+ meshflow-mut765) | 60 of 100 | 48 / 12 | **80.0%** | 59 / 1 | **98.3%** | 1 equivalent |

No bugs were found by this batch. Two issues in `mfDomains` were found elsewhere and reported to the module's owner (Central platform): opening the "No domain" card, and a project whose domain isn't in the platform's list. Their fixes are with that owner, so they are left untested here.

### What the survivors were, and the tests that now kill them

- Each domain card counts only its own projects and the products they publish, with "1 project" and "2 projects" spelled right.
- Only the open project's domain card is marked as its own, with the "This project's domain" badge.
- In a domain's table, only this project's row has the "This project" badge, and each row's Products column lists that project's own products.
- A table's lineage names the other projects that read its data product by the product's title, as the Data products column does, and leaves out this project reading its own product.
- The lineage's direction buttons highlight the one picked (Whole lineage at first, then Only what it reads).
- → `app/tests/browser/meshflow-mut765.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/meshflow.js` | 54 | `\|\|` to `&&` in the guard after `mesh_map` answers | Each render of a Data mesh tab makes a new `body` (`meta.js`), so once the person leaves the tab or the page, `body.isConnected` is false. The mutant then draws into that detached `body`, which no one sees, and the drawing has no side effects. While the person stays on the tab, both versions draw. |
