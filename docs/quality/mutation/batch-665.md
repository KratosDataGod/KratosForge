# Mutation testing, batch 665

A re-score of `nbsymbols.py`, rename and go-to-definition across notebook cells. It was last scored in batch 242 at **94.7%** before new tests and **96.0%** after (kinds all), with 6 equivalent mutants. Batch 27 first scored it at **98.7%** before boundary mutants existed, and batch 36's boundary-only re-score left it at **59.1%**. Since that run's `main` (ddc89182, 2026-11-20), one commit changed it: #3549 (a cell is read with a stack rather than recursion, so a long expression no longer raises `RecursionError`, and one nested past what the parser builds is skipped by name). The module grew from 294 to 295 mutants.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 295 mutants, so a sample of 150 was run. The test set was batch 242's: test_nbsymbols, test_nbsymbols_cov2, test_nbsymbols_mutation, test_boundary_mutation and test_nbsymbols_rescore. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `nbsymbols.py` | test_nbsymbols, test_nbsymbols_cov2, test_nbsymbols_mutation, test_boundary_mutation, test_nbsymbols_rescore (+ test_nbsymbols_mutation_b) | 150 of 295 (142 + 8) | 142 / 8 | **94.7%** | 137/142 → 138/142 | 5/8 → 5/8 | 143 / 7 | **95.3%** | 7 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **nbsymbols.py**:
  - A `global` statement on a cell's first line is read from its own column. With `1 < lineno`, a statement on line 1 was read from column 6 of the cell, and in `def f(): s = "v"; global v` the `v` inside the string was taken for the name.
  - → `test_nbsymbols_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `nbsymbols.py` | 27 | `[0, 0]` to `[1, 0]` | Equivalent, as batches 27 and 242 said: lines count from 1, so the first entry is never read. |
| `nbsymbols.py` | 239, 241 | `0 < node.lineno` to `1 < node.lineno` for an `except` clause and a `case` pattern | Equivalent, as batch 242 said (then lines 230 and 235): an `except` clause or a `case` pattern always comes after its `try` or `match` line, so it is never on line 1. |
| `nbsymbols.py` | 286 | `+ 6` to `+ 7` after `global` or `nonlocal`, in the name under the cursor | Equivalent, as batch 27 said of the same step elsewhere: `global` is always followed by at least one space, and `nonlocal` is longer still, so the search starts before the name either way. |
| `nbsymbols.py` | 246, 272, 284 | `0 < line` to `0 <= line` | Equivalent, as batches 36 and 242 said: Python's line numbers start at 1, so a line is never 0. |

Batch 242 called `1 < node.lineno` equivalent only for `except` and `case`. The same mutant on a `global` statement (line 231) is not: a `global` can be on line 1, and the new test kills it.
