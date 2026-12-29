# Mutation testing, batch 700

A re-score of `costs.py`, the cost and capacity figures: each SKU's size, which saved price settings are taken, each run as one row with its CU-seconds, what a run on this PC would have used in Fabric, the report's totals, and a capacity's share. Batch 33 scored its point mutants at **71.3%** before and **100%** after (150 of 189), and batch 168 ran its three boundary mutants at **0.0%** before and **100%** after. It has never been scored with `--kinds all` until now. Since batch 33's `main` (b76c42d29, 2026-11-15), git shows three commits on it: 266bade159 (#2944, the product data evening check, where git records the whole file as added), and since batch 168's `main` (4ddd3662, 2026-11-18) 68d9e899a4 (#3212, the price note points at Optimize > Cost and savings > Prices) and 4d5a5dddf5 (#3664, a saved price that isn't a finite number above 0 keeps the default, through a new `positive`). It now has 198 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 198 mutants, so a sample of 150 was run. A surviving run of the test set takes about 72 seconds, so the 150 sampled mutants were run as two `--only` halves of 75 each, one after the other, and their results added up. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. One late kill was run again by hand in a fresh copy and failed on a real assertion. The "after" figure is a run of the five survivors again (`--only`) with the new file added.

The test set was batch 33's 12 files (test_capacity, test_capacity_files_edges, test_capacity_history, test_capacity_repo, test_estate, test_estate_service_edges, test_measurement, test_risk_service_edges, test_usage_dates, test_usage_finite, test_usage_import, test_usage_reader_store_edges) with test_costs_mutation (batch 33) and test_costs_boundary (batch 168). None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `costs.py` | test_capacity*, test_estate*, test_measurement, test_risk_service_edges, test_usage_* (12 files), test_costs_mutation, test_costs_boundary (+ test_costs_mutation_b) | 150 of 198 (147 + 3) | 145 / 5 | **96.7%** | 142/147 → 147/147 | 3/3 → 3/3 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **costs.py**:
  - Saved settings take only the keys the app knows: an unknown key with a number is not added (#3664's `k in DEFAULTS and k != "currency"`, to `or`).
  - Each metadata run's measurements name the run they came from, and an empty run id is no run id.
  - A run on this PC with no environment, estimated from Fabric runs in another environment, says "this run was in no environment".
  - A run whose time isn't known adds no seconds to a report's total.
  - A price is kept to six decimals.
  - → `test_costs_mutation_b.py`.

### Left

None.
