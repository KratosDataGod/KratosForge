# Mutation testing, batch 766

One module, scored for the first time in the debugger lane: Home's mesh map, which draws every domain with its subdomains, the projects in each, the data products they publish and arrows from a product to the projects that read it (`app/ui/meshmap.js`). There is no JS mutation tool in the repository, so the mutants were made by a script (`jsmutate.py`, kept in the project files), as described below.

The run was at `main` 5d5a87c0e (2026-12-07). The script lists every candidate mutant outside comments, strings, template text and regex literals, of these kinds: equality (`===`/`!==`, `==`/`!=`), boundary (`<`/`<=`, `>`/`>=`), logical (`&&`/`||`, `??` to `||`), bool, a removed `!`, arithmetic (`+`/`-`, `*` to `/`), an integer `n` to `n + 1`, and `return EXPR;` to `return;`. It ran 60 of 69 candidates (`--cap 60 --seed 7`). Each mutant was written to the file and the test set run with `node --test --test-concurrency=1` against the real browser harness; a failing run is a kill, and the file was put back after each. Mutants that no longer compile are dropped (0 here). A run that passed 300 seconds counts as killed (0 here).

`tests/ui.test.cjs` only matches the module's source text and never calls it, so it is not in the set. No other browser test draws the map.

## Results

| Module | Test files run | Mutants | Before: killed / survived | Before | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `app/ui/meshmap.js` | meshmap-coverage (+ meshmap-mut766) | 60 of 69 | 23 / 37 | **38.3%** | 56 / 4 | **93.3%** | 4 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- A catalog that can't be read says why, with the engine's own words, and no error on the page.
- A platform with no domains and no projects says "No domains yet" and where they come from; a platform with domains but no projects still draws them, each saying it has no projects yet.
- The summary line counts domains, subdomains, projects, data products and links, each spelled right for one and for two, and says when domains come from Fabric.
- A subdomain is drawn inside its domain's box, as a subdomain.
- A product's tooltip says who it is open to in words ("Everyone"), not the catalog's code.
- Each arrow leaves the product on the side facing its reader and ends 18 px into the reader's box: to the right, to the left, and for a reader in the same column, a 36 px loop on the right. Arrows to readers in other columns bend at least 40 px.
- A link from a project that isn't drawn draws no arrow and raises no error.
- → `app/tests/browser/meshmap-mut766.test.cjs`.

Each "after" figure is a re-run with `--only` of every survivor, with the new test file in the set. Adding a test can't revive a killed mutant.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `app/ui/meshmap.js` | 8 | `return null;` to `return;` | `meshMapCard()`'s only caller passes it to `h()` as a child (app.js Home), and `h()` skips `null` and `undefined` alike. |
| `app/ui/meshmap.js` | 17 | `\|\|` to `&&` in the guard after `mesh_map` answers | Leaving Home replaces the page, so the card's loading line is no longer connected; both versions then stop or draw into a page no one sees. While Home stays open, both draw. |
| `app/ui/meshmap.js` | 71 | `b.right <= a.left` to `<` | Differs only when a reader's box ends exactly where the product begins. Boxes in different domains are 48 px apart (`.mesh-domains { gap: 24px 48px }`), and boxes in one domain share a column, so the edges never touch. |
| `app/ui/meshmap.js` | 71 | `b.left >= a.right` to `>` | The same, on the other side. |
