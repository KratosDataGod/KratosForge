# Mutation testing, batch 596

A re-score of `savings/attribution.py`, the attribution waterfall: it splits what a run saved against its baseline into one layer per optimization in effect, this PC's own share and what is still unattributed, then takes off the overhead for the net figure, with the weakest classification of what it used. Batch 93 scored it at **77.7%** (kinds all), then **98.2%** after tests, and batch 191 again at **98.2%** (kinds all), each with 2 equivalent mutants. Since batch 191's `main` (bdf2c177, 2026-11-19), one commit changed it: b17f31c90 (#3155, versioned baselines and before-and-after validation), which added `_shown`, the rounding that keeps a capped figure from going over the baseline. The module grew from 112 to 118 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 118 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 191's: test_savings_attribution, test_savings_attribution_mutation, test_savings_recurring, test_savings_pricing, test_measurement and test_savings_properties. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" figure re-ran the 3 survivors with `--only` and test_savings_attribution_mutation_b added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `savings/attribution.py` | the 6 files of batch 191 (+ test_savings_attribution_mutation_b) | 118 of 118 (111 + 7) | 115 / 3 | **97.5%** | 109/111 → 109/111 | 6/7 → 7/7 | 116 / 2 | **98.3%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **savings/attribution.py**:
  - A figure exactly equal to the baseline is shown as it is (`shown > b`, not `>=`). It matters for a baseline like 0.000249 CU hours: it is on the 6-place grid, but 0.000249 × 1e6 is a hair below 249, so flooring it would show 0.000248. A run that saves its whole baseline shows that baseline as its gross and net.
  - → `test_savings_attribution_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `savings/attribution.py` | 58 | `ms.UNKNOWN: 2` to `3` in `_STRENGTH` | Equivalent, as batches 93 and 191 said: only the order of the three strengths is used, and it stays the same. |
| `savings/attribution.py` | 227 | `complete = False` to `True` when the overhead is unknown | Equivalent, as batches 93 and 191 said (line 218 then): the result's `complete` is `complete and o is not None`, and `o` is None on that branch. |
