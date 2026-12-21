# Mutation testing, batch 619

A re-score of `calibration.py`, the Fabric CU a run on this PC avoided, from Fabric runs of the same workload (FINOPS-005), and since #3212 the comparison rules (ESI-201): a Fabric run counts as a baseline only when its workload, definition version and input scope match, its CU figure is valid, it is at most 90 days old, and its input volume is within 25% when both sides recorded it. It was first scored in batch 38 at **69.2%** before and **98.5%** after, and last in batch 199 at **98.5%** before and after (`--kinds all`, 65 of 65 mutants, 60 point and 5 boundary). Since batch 199's `main` (bdf2c177, 2026-11-19), one commit changed it: #3212 (ESI-201, 203, 403, 601, 603 and 107: comparison rules, accrual events, realized savings and more), which added `comparable`, `volume_check`, `check_baseline`, `select_baselines`, `calibrate_comparable` and `enrich`. The module grew from 65 to 220 mutants.

The run was at `main` c9c099163 (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 220 mutants, so 150 were sampled. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 199's: test_calibration, test_calibration_mutation and test_optimizer_properties, plus test_calibration_comparison, which #3212 added for the comparison rules and is on `main` today. None of them reads `docs/`, `examples/` or `app/`.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `calibration.py` | the 3 files of batch 199, test_calibration_comparison (+ test_calibration_mutation_b) | 150 of 220 (143 + 7) | 143 / 7 | **95.3%** | 138/143 → 142/143 | 5/7 → 7/7 | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **calibration.py**: all seven were in the comparison rules #3212 added.
  - A Fabric run exactly 90 days old counts; one a second older doesn't, with "It ran more than 90 days ago." (two mutants: `>` to `>=`, and 86400 to 86401 seconds a day).
  - A volume tolerance of 0 is allowed, and equal volumes pass it.
  - A CU figure of a classification the app doesn't know is named as such, not as an invalid figure.
  - The clock the caller passes to `calibrate_comparable` is the one used: runs from 2020 count against a clock in 2020.
  - When the Fabric runs used are estimated, not measured, the volume rule is still stated in the assumptions ("The input data volume of 1 of the 1 Fabric runs used is within 25% of this run's.").
  - → `test_calibration_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `calibration.py` | 269 | `_version`'s `value in (None, "")` to `not in` | Equivalent: `calibrate_comparable` is its only caller, and only Fabric runs that `comparable` matched reach `calibrate`, so their versions already equal the run's. The mutant makes the run's version None, and `calibrate` then skips a version check that every baseline would pass. |

Batch 38 and 199's equivalent mutant (`_usable`'s `return False` to `None`, line 34 now) wasn't in this sample.
