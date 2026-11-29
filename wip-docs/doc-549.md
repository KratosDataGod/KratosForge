# Mutation testing, batch 549

A re-score of `opportunities/inventory.py`, which gives the optimization engine the workloads in a workspace: a summary of each item's job history, a notebook's cells and default lakehouse read from its definition (as .ipynb, or as Fabric's .py, .sql or .scala source), and a pipeline's activities. It was last scored in batch 59 at **98.8%** (kinds all), with 1 equivalent mutant. Since batch 59's `main` (732f1b5ad, 2026-11-16), four commits changed it: #2944 (product data evening check), #3098 (pipeline activities keep policy and dependsOn), #3241 (never read a damaged item definition short) and #3232 (reader fuzz round 3). It now has 108 mutants.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 108 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 59's, test_opportunities, test_opportunities_analyzers_mutation and test_opportunities_inventory_mutation, plus test_opportunities_inventory_cov3, which is on `main` today. None of them reads `docs/`, `examples/` or `app/`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Several kills were checked by hand: each fails the tests written for it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `opportunities/inventory.py` | test_opportunities, test_opportunities_analyzers_mutation, test_opportunities_inventory_mutation, test_opportunities_inventory_cov3 (+ test_opportunities_inventory_mutation_b) | 108 of 108 (105 + 3) | 88 / 20 | **81.5%** | 85/105 → 104/105 | 3/3 → 3/3 | 107 / 1 | **99.1%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **opportunities/inventory.py**:
  - A notebook in Fabric's .sql source gives its code cells (not its markdown) and the default lakehouse its metadata names, or none. A .scala one is read the same way.
  - A .sql file without Fabric's header is refused, and so is a format this doesn't read. Each message names the first 80 characters of the path.
  - A payload that is missing, not text or not whole base64 is refused as a `ValueError` that says so.
  - An .ipynb that isn't an object with a cells list is refused, and so are one nested too deep and a cell that isn't an object, each in its own words.
  - An .ipynb names its default lakehouse, and one given as empty text, a number, a list or null is none.
  - → `test_opportunities_inventory_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `opportunities/inventory.py` | 130 | `zip(..., strict=False)` to `strict=True` | Equivalent, as batch 59 said (line 110 then): splitting on n cell markers gives n + 1 chunks, so the markers and `chunks[1:]` always have the same length. |

**Main changed after this run (2026-11-28):** #3411 (an item left unread by the read limits isn't an access problem) changed `opportunities/inventory.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
