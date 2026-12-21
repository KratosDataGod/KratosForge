# Mutation testing, batch 728

This batch scores one module for the first time: `excellence/coverage.py`. It ran with `--kinds all`, so the score includes the boundary mutants (`<` to `<=`, `>` to `>=`) along with the earlier kinds, and the table shows each part separately.
- The module gives every item in a workspace's inventory one coverage state (inspected, not inspected with a reason, or unsupported) and sums them per item type (FEA-306). Unsupported never reads as passing (`excellence/coverage.py`).

Its recent PR is 14e12601be (#3394, excellence coverage per item type), the only commit that touched it. Its own tests are in test_excellence_coverage_types. The assessment (`excellence/assess.py`) is the module's only caller, so test_excellence_assess_mutation and test_excellence, which run whole assessments, were added to the set.

The run was at `main` 7b3a5e67a (2026-12-05), using `sidecar/tools/mutate.py` with the same method as earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. The module has fewer than 150 mutants, so every one ran. Test files were passed to the tool as paths relative to `sidecar/`. The tests passed once on the unmutated copy first. Each pytest session got a new temporary folder. No `-k` filter was used. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was deselected.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it, so the run can't score a false 100%. The "after" figure is from a run of the 7 survivors with the new file added (`--only`).

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `excellence/coverage.py` | test_excellence_coverage_types, test_excellence_assess_mutation, test_excellence (+ test_excellence_coverage_mutation_b) | 58 of 58 (57 + 1) | 51 / 7 | **87.9%** | 51/57 → 57/57 | 0/1 → 1/1 | 58 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- Text of exactly 256 characters is kept whole, and 257 is cut to 255 and an ellipsis.
- A value that isn't text (a number, `None`) is written as text.
- A type lists 10 reasons and counts the rest; with only two reasons, none are counted as more.
- Reasons with the same count are in text order.
- 50 unlisted workspaces are listed and the rest counted.
- A not-applicable outcome with no text adds nothing to the reason: the next one's text is used.
- These tests are in `test_excellence_coverage_mutation_b.py`.

### Mutants left, and why

None.
