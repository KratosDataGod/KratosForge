# Mutation testing, batch 569

A re-score of `receipts.py`, the run receipts: canonical JSON and the receipt id, the store that writes each receipt once and refuses one that was changed, the list's order and limit, exports with redactions, and the Markdown and HTML reports. It was last scored in batch 96 at **99.3%** (kinds all, 150 of 177 mutants, 1 equivalent). Since batch 96's `main` (5f0b593e2, 2026-11-18), two commits changed it: 982057ac4 (activity registry and receipts, two fixes found by mutation testing, #3103) and 09588638d (damaged or changing data gives clean errors, #3235). It grew from 177 to 186 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 186 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 96's: test_receipts_edges, test_receipts_env, test_prove_service_edges, test_scorecard_cost, test_advisor, test_side_by_side, test_wizard and test_receipts_mutation. No other test_receipts mutation, rescore or uncapped file is on `main`. As in batch 96, `test_side_by_side.py::test_examples_in_the_repository_are_the_generated_notebooks` reads `examples/` and was deselected. No other test in the set reads `docs/`, `examples/` or `app/`.

The new tests use a temporary receipt folder. They pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 5 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `receipts.py` | test_receipts_edges, test_receipts_env, test_prove_service_edges, test_scorecard_cost, test_advisor, test_side_by_side (1 deselected), test_wizard, test_receipts_mutation (+ test_receipts_mutation_b) | 150 of 186 (148 + 2) | 145 / 5 | **96.7%** | 143/148 → 147/148 | 2/2 → 2/2 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **receipts.py**:
  - A file named by its own hash that holds JSON but not an object (a list, text, a number, `null`) or no JSON at all isn't a receipt that can be read, and says so.
  - A folder named like a receipt is listed as not valid, with its first 12 characters and the reason the system gives. An unreadable receipt with no reason says "error".
  - → `test_receipts_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `receipts.py` | 54 | `allow_nan=False` to `True` | Equivalent, as batch 96 said: the check before it already refuses NaN and infinity in every dict, list and tuple, and keys that aren't text. |

**Main changed after this run (2026-12-03):** #3549, #3503, #3486 changed `receipts.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
