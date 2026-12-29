# Mutation testing, batch 668

A re-score of `depgraph.py`, which reads how a notebook's cells depend on each other: the names each cell defines and uses, the tables and files it reads and writes, its side effects, and the edges between cells. It was last scored in batch 167, a boundary-only re-score at **75.0%** before new tests and **100%** after (4 of 4). Batch 26 first scored it at **85.3%**, then **99.3%** with 1 equivalent mutant (a sample of 150). Since batch 167's `main` (4ddd3662, 2026-11-18), two commits changed it: #3047 (Databricks magics: `%run` of a notebook's own resources, `%fs`, `%sh`) and #3549 (a cell nested more than 300 levels deep is reported as not read, rather than raising). The module grew from 191 to 212 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 212 mutants, so a sample of 150 was run. The test set was batches 26 and 167's: test_depgraph, test_depgraph_edges, test_notebook_magics, test_notebook_resources, test_depgraph_mutation and test_depgraph_boundary. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `depgraph.py` | test_depgraph, test_depgraph_edges, test_notebook_magics, test_notebook_resources, test_depgraph_mutation, test_depgraph_boundary (+ test_depgraph_mutation_b) | 150 of 212 (147 + 3) | 139 / 11 | **92.7%** | 136/147 → 145/147 | 3/3 → 3/3 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **depgraph.py**:
  - The depth limit is 300 levels, counting the cell's module as level 1: a sum of 297 terms is read, and one of 298 is reported as not read. The boundary test of batch 167 counts from `MAX_DEPTH` itself, so it couldn't see the limit move by one.
  - `_deeper_than` answers `False`, not just something false.
  - A `%%sql` cell that reads `_sqldf` uses the last result rather than a table; one that reads a table as well keeps that table, and one that reads only a table doesn't use `_sqldf`.
  - Only `notebook.run(...)` runs another notebook: `job.run()` doesn't.
  - Only Spark, a lakehouse or a reader reads a table with `.table(...)`.
  - `open()` writes only for a mode starting `w`, `a` or `x`: `r` and `rb` read.
  - → `test_depgraph_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `depgraph.py` | 274 | `exc.lineno or 1` to `or 0` | Equivalent in practice, as batch 26 said (then line 257): `ast.parse` always gives a line number for a syntax error. |
| `depgraph.py` | 316 | `zip(cells, infos, strict=True)` to `strict=False` | Equivalent: `infos` gets one entry for each cell, so the two always have the same length. |
