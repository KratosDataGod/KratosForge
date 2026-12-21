# Mutation testing, batch 554

A re-score of `model_directlake.py`, the Direct Lake check over a semantic model's definition and its Delta tables' numbers: guardrails per capacity SKU, schema drift, calculated columns and relationship keys, and since #3343 the fallback predictor (one verdict for the model, a growth forecast from the Delta log's history and a SKU what-if). It was last scored in batch 65 at **99.3%** (kinds all, 150 of 172 mutants, 1 equivalent). Since batch 65's `main` (81d17063d, 2026-11-16), two commits changed it: 266bade15 (product data check) and c1b0a646f (Direct Lake fallback risk, #3343). The module grew from 172 to 542 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 542 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 65's (test_model_directlake, test_model_directlake_service_edges, test_model_directlake_mutation), plus test_model_directlake_service_mutation, which is on `main` today, and the two files added since that call the module: test_model_directlake_cov3 and test_model_directlake_predict. Two tests in test_model_directlake_predict read files outside `sidecar/` and were deselected: `test_the_docs_limits_table_says_what_the_guardrail_table_says` (reads `docs/direct-lake-check.md`) and `test_the_cards_browser_fixture_is_the_engines_output` (reads `app/tests/browser/directlake-risk.json`).

The new tests call the predictor and its helpers directly with small hand-made models and numbers. They pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 26 survivors with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `model_directlake.py` | test_model_directlake, test_model_directlake_service_edges, test_model_directlake_mutation, test_model_directlake_service_mutation, test_model_directlake_cov3, test_model_directlake_predict (2 deselected) (+ test_model_directlake_mutation_b) | 150 of 542 (145 + 5) | 124 / 26 | **82.7%** | 123/145 → 143/145 | 1/5 → 4/5 | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **model_directlake.py**:
  - A forecast: three commits over exactly seven days are enough, and a millisecond less isn't. A repeated value isn't a compaction. Two flat commits after a compaction are no growth, not too little history. Growth compares values, not times, even when the values are larger than the times.
  - "DirectQuery only" and "Automatic" each say what they mean.
  - A table's Delta name has its schema only when it has one.
  - A number already past its limit is "past", even while it grows. One commit is "1 commit". A past forecast is picked over no growth.
  - A table's checks are ordered over, near, within, then not checked, and keep their order within a level.
  - Too many rows are fixed by filtering or aggregating, with no compact fix. Too many files are fixed by compacting. Near files say each small append adds one and to batch the appends; too many row groups say to compact so they are larger.
  - A checked table gives no reason; one with no capacity picked says to pick one.
  - The model's size counts only tables with bytes (a view adds nothing).
  - The verdict for a view says its queries go to DirectQuery, or fail under Direct Lake only.
  - Eleven unread tables name the first ten and "and 1 more"; ten name all ten.
  - → `test_model_directlake_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `model_directlake.py` | 308 | `t - points[0][0]` to `t + points[0][0]` in `_slope` | Equivalent: every x moves by the same amount, and a least-squares slope doesn't change when every x moves together. |
| `model_directlake.py` | 308 | `points[0][0]` to `points[1][0]` in `_slope` | Equivalent: the same; the x values are counted from another point, which only moves them all together. A slope is taken over at least three points, so `points[1]` exists. |
| `model_directlake.py` | 303 | `len(points) > 1` to `>= 1` in `_days_of` | Equivalent: with one point, the last and first are the same, so the days are 0 either way. |

Batch 65's one equivalent mutant (`"info": 2` to `3` in the sort order, line 256 then) wasn't in this sample.
