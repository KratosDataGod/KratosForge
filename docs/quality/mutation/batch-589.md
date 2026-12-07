# Mutation testing, batch 589

A re-score of `savings/pricing.py`, the versioned price scenarios: a rate per CU hour with what it rests on and when it applies, the version in effect at a run's time, and the Scenario value of CU avoided. Since the last score it also prices Databricks DBUs (by SKU) and Snowflake credits for the platform comparison (`rate_for`, `price_native`). It was last scored in batch 193 at **91.0%** before and **99.1%** after (kinds all, all 111 mutants), with 1 equivalent mutant. Since that run's `main` (bdf2c1775, 2026-11-19, as batch 191 says), three commits changed it: #3155 (versioned baselines and the savings property fixes), #3212 (comparison rules, accrual events, realized savings) and #3376 (Fabric CU, Databricks DBU and Snowflake credits compared for one workload). The module grew from 111 to 173 mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 173 mutants, so a sample of 150 was run. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 193's (batch 191's five files: test_savings_attribution, test_savings_attribution_mutation, test_savings_recurring, test_savings_pricing and test_measurement, plus test_savings_properties and test_savings_pricing_mutation), with test_savings_pricing_platforms, which is on `main` today. None of them reads `docs/`, `examples/` or `app/`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `savings/pricing.py` | the 7 files of batch 193, test_savings_pricing_platforms (+ test_savings_pricing_mutation_b) | 150 of 173 (141 + 9) | 139 / 11 | **92.7%** | 131/141 → 140/141 | 8/9 → 9/9 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **savings/pricing.py** (all but one in `price_native`, new since batch 193):
  - Each unit is named in the figure's method and assumption: "CU hours x rate per CU hour", "DBUs x rate per DBU" (with the SKU in brackets) and "credits x rate per credit". The unit's own word is used, never the unit's code.
  - A unit no scenario prices (`gpu_hours`) is refused by name with a ValueError.
  - A missing rate says which one: the rate per DBU for that SKU, "for this SKU" when none was given, or the rate per credit.
  - An amount of 0 is priced, at 0.
  - Rates per DBU and per credit, and the quantity priced, are rounded to six decimals.
  - → `test_savings_pricing_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `savings/pricing.py` | 268 | the "more than one currency" raise removed in `value_runs` | Equivalent, as batch 193 said (line 177 then): `check` refuses a scenario in more than one currency before any run is priced, so the line can't be reached. |
