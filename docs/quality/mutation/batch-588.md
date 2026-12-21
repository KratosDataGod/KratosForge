# Mutation testing, batch 588

A re-score of `xray_service.py`, the Estate X-ray service: a scan with its cost findings, pausing it, sharing the findings with the central lakehouse, dismissing a finding, Optimize and Vacuum with their risk check and the days of history Vacuum keeps, leftover Dataflow Gen2 staging lakehouses, and adopting a lakehouse into the metadata project. Batch 15 first scored it at **72.0%** (point mutants, 150 of 298, 100% after). Batch 165 scored its boundary mutants last, at **33.3%** (6 of 6, 100% after). Since batch 165's `main` (4ddd3662, 2026-11-18), four commits changed it: ccb9de830 (VACUUM keeps files a clock-skewed version needs, #3093), 8ce1d132c (X-ray VACUUM refuses a year-plus clock skew, #3127), 64c725a06 (junk replies from Fabric refused by name, #3241) and b63404899 (governance error copy names the setting, #3319). It now has 312 mutants. No open fix touches it.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 312 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 15's (test_failed_lookups, test_optimize_service, test_paging_complete, test_xray, test_xray_service_edges, test_xray_staging, test_audit, test_estate_service_edges, test_optimize_outbox, test_risk, test_xray_edges and test_xray_service_mutation) and batch 165's test_xray_service_boundary. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 11 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `xray_service.py` | the 12 files of batch 15, test_xray_service_boundary (+ test_xray_service_mutation_b) | 150 of 312 (146 + 4) | 139 / 11 | **92.7%** | 135/146 → 146/146 | 4/4 → 4/4 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **xray_service.py**:
  - Vacuum's days with a commit dated out of step: past the bound (365 days) it is refused, naming the days; inside it the days go up with that reason; with dates in order the days and reason asked are kept, also a table's own retention past the bound.
  - Pausing with no scan running changes nothing.
  - A scan starts at "Starting", nothing done of nothing.
  - A finished scan is saved in a folder made for it, parents too. Its cost findings are for the last 30 days.
  - Sharing findings with the central lakehouse starts its progress at nothing done.
  - Past the cap, the oldest dismissals go by their time, not by the order they were saved.
  - A workspace where Fabric lists no Dataflow Gen2 items gives no rows, and says why.
  - A risk check that fails is an unknown result that may go ahead, with its reason cut to 300 characters.
  - → `test_xray_service_mutation_b.py`.

### Left

None.
