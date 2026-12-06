# Mutation testing, batch 620

A re-score of `savings/recurring.py`, the period figures (gross and net CU avoided per day, ISO week or month, each run once) and the estimated monthly benefit of one workload from its recent runs. It was last scored in batch 192 at **89.8%** before its tests and **96.6%** after (kinds all, 88 of 88), with 3 equivalent mutants. No commit has changed it since that run's `main` (bdf2c177, 2026-11-19), and it still has 88 mutants. No open fix touches it.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 88 mutants, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 192's, which is batch 191's: test_savings_attribution, test_savings_attribution_mutation, test_savings_recurring, test_savings_pricing and test_measurement, with test_savings_properties and test_savings_recurring_mutation. None of them reads `docs/`, `examples/` or `app/`.

Today's run kills every mutant but the three batch 192 called equivalent, so no new tests were needed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `savings/recurring.py` | test_savings_attribution, test_savings_attribution_mutation, test_savings_recurring, test_savings_pricing, test_measurement, test_savings_properties, test_savings_recurring_mutation | 88 of 88 (81 + 7) | 85 / 3 | **96.6%** | 78/81 → 78/81 | 7/7 → 7/7 | 85 / 3 | **96.6%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **savings/recurring.py**: no new tests needed. The three survivors are batch 192's.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `savings/recurring.py` | 36 | `ms.UNKNOWN: 2` to `3` in `_STRENGTH` | Equivalent, as batch 192 said: only the order of the strengths is used. |
| `savings/recurring.py` | 88, 90 | `round(..., 6)` to `7` for a period's gross and net | Equivalent, as batch 192 said: each run's figure is already rounded to 6 places, so their sum differs from 6 places only by float noise far below 5e-8. |
