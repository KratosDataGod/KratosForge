# Mutation testing, batch 631

One module, run uncapped: every mutant, not a sample. This is the first mutation run of this module.
- Capacity headroom (measure B) and estimated capacity value (measure C) of the CU avoided (`savings/headroom.py`, ESI-402).

The run was at `main` 98695d645 (2026-12-05), with `sidecar/tools/mutate.py` and `--cap 100000 --seed 7 --kinds all`, so all 355 of 355 mutants ran (334 point + 21 boundary). Test files were given as paths relative to `sidecar/`, and the tests first passed once on the unmutated copy. Each pytest session got a new temporary folder of its own, removed when the session ended, and a second small plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The set is test_savings_headroom, about 1 s a session. It is the only test file that imports the module, and no other module imports it yet. It doesn't read `docs/`, `examples/` or `app/`, so nothing was left out, and no `-k` filter was used. No mutant's run timed out.

The "after" run used a small wrapper that sets `mutate.TIMEOUT` to 600 s; the tool is unchanged. Before it, the new tests were run in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it, on DuckDB 1.5.6 and 2.0.0. They passed every way. Three killed mutants picked at random were also run again by hand without `-x`, and each failed a real assertion.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `savings/headroom.py` | test_savings_headroom (+ test_savings_headroom_mutation) | 355 of 355 (334 + 21) | 290 / 65 | **81.7%** | 280/334 → 328/334 | 10/21 → 21/21 | 349 / 6 | **98.3%** | 6 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **savings/headroom.py**:
  - Bad input is refused in a sentence: usage, SKU spans, runs and the SKU history that aren't lists, or whose rows aren't dicts; a span with no capacity or no SKU, or no length; a usage row or run with a classification that isn't one; a run whose figure and classification disagree; a run with no `execution_id`; a period that isn't a dict, whose start isn't a time, or with no length; a capacity-less SKU history row; and SKU history that goes back in time, naming the row that did.
  - SKU history read at the same moment it was last seen is fine, and a chain of three SKUs is checked against the next row.
  - Overlapping spans of one SKU are fine; of two SKUs, and overlapping timepoints, they are named in full.
  - A measured row with no figure is Unknown, not an error; a run's events without a capacity are passed over; the same run given twice counts once; runs outside the period are counted.
  - A timepoint lists its sources and its label; figures are rounded to six places; the peak gain is the gap between the peaks, not the largest gain; an Unknown figure isn't complete and says why; missing windows are counted in words, one and several.
  - A capacity's SKU spans say when they end and where they came from; a SKU that only touches a timepoint's edge isn't in it; a span one microsecond short still covers the timepoint, within the tolerance.
  - Runs at the period's and timepoints' edges land on the right side, and a run on a SKU boundary is priced at the SKU that starts there, or at none when the old one just ended.
  - A partly priced capacity value says what it leaves out.
  - → `test_savings_headroom_mutation.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `savings/headroom.py` | 434 | the "more than one currency" raise removed | Equivalent: `pricing.value_runs` already refuses a scenario whose versions mix currencies, whatever their SKUs, so this check can't be reached. |
| `savings/headroom.py` | 341 | a run's `reason` condition negated | Equivalent: a placed run's `reason` is never read; a run outside every timepoint gets its own fixed reason. |
| `savings/headroom.py` | 341 | the same condition's `is not None` → `is None` | Equivalent, for the same reason. |
| `savings/headroom.py` | 366 | `round(value, 6)` → `round(value, 7)` in `_figure` | Equivalent: every value it is given is already rounded to six places (the timepoints' figures), a difference of two of them, or `_down`'s six-place value, so a seventh place adds nothing. |
| `savings/headroom.py` | 525 | `round(limit, 6)` → `round(limit, 7)` | Equivalent: a limit is a whole number of CU (`costs.sku_cu`) times seconds that come from times in whole microseconds, so it has at most six places. |
| `savings/headroom.py` | 441 | `total.get("complete", True)` → `False` | Equivalent: `measurement.total` always sets `complete`, so the default is never used. |
