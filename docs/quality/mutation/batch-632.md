# Mutation testing, batch 632

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- What one workload used on this PC, Fabric, Databricks and Snowflake, each in its own unit, with money only under one pricing version (`savings/compare.py`).

The run was at `main` 98695d645 (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 328 of 328 mutants ran (316 point + 12 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_savings_compare, test_compare_service, test_compare_service_cov9 and test_compare_service_mut522, about 3 s a session. test_savings_compare is the only test file that imports the module; compare_service.py imports it, so its three test files were run as well. They don't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. No mutant's run timed out.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. Before it, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `savings/compare.py` | test_savings_compare, test_compare_service, test_compare_service_cov9, test_compare_service_mut522 (+ test_savings_compare_mutation) | 328 of 328 (316 + 12) | 259 / 69 | **79.0%** | 257/316 → 311/316 | 2/12 → 11/12 | 322 / 6 | **98.2%** | 6 equivalent |

No bugs were found. One test notes that a rate under half a millionth would be written "$0.", but no card can show one, because `pricing` keeps a rate to six places.

### What the survivors were, and the tests that now kill them

- **savings/compare.py**:
  - Words and numbers at their edges: money at 0 and at 0.01, and in a currency with no symbol; durations at 60 s and 3,600 s, with and without spare seconds; bytes under a kilobyte; rows at a million; "1 run"; names joined as one, two and three; a rate exactly 1e-9 of a cent off a whole cent.
  - A figure refuses Unknown with no reason and a known figure with no value, and by default has no runs and an empty period.
  - Zero is a figure and a negative number isn't; runs exactly at the period's start and end are in it.
  - This PC: no runs and runs with no time each say so; the figure and its details are rounded to three places; a detail some runs lacked says how many had it; rows read, or "Not recorded".
  - Fabric: the definition and input scope, or "not recorded"; three places; the CU hours; runs partly checked for volume are counted in words, and runs none checked say the check didn't run.
  - Databricks: six places, in the figure and in what is priced; a SKU, or "SKU not recorded".
  - Snowflake: warehouses named only when there are some; credits that can't be worked out give their reasons; a query with no seconds counts as none; the read's assumptions are kept; six places; bytes scanned are checked against this PC's runs, and each result of the check is worded.
  - The closing sentence orders amounts as shown (to two places, or four under a cent), so two that look the same keep the platforms' order.
  - → `test_savings_compare_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `savings/compare.py` | 201 | `_volume_text`'s `return ""` for no volume → `return None` | Equivalent: both callers always pass a volume, the Fabric card one it builds and the Snowflake card `calibration.volume_check`'s, so the line can't be reached. |
| `savings/compare.py` | 398 | `round(total["value"], 6)` → `round(..., 7)` for the money | Equivalent: `measurement.total` already rounds its value to six places. |
| `savings/compare.py` | 431 | `priced[0]`'s currency → `priced[1]`'s | Equivalent: the sentence is made only when every priced card has one pricing version, and each card's currency is that version's. |
| `savings/compare.py` | 435 | `zip(..., strict=True)` → `strict=False` | Equivalent: both lists are made from `order`, one for one. |
| `savings/compare.py` | 436 | the same swap | Equivalent, for the same reason. |
| `savings/compare.py` | 432 | `value >= 0.01` → `value > 0.01` in the sort key | Equivalent: at exactly 0.01, rounding to two places and to four both give 0.01. |
