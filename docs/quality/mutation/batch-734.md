# Mutation testing, batch 734

A re-score of `meta/compare.py`, which compares one table in two places (Dev against Test or Prod, or now against an earlier Delta version): row counts, keys on one side only, changed columns, numeric totals and, for a table larger than memory, a checksum of every row. It was last scored in batch 66 at **81.5%** before and **96.8%** after (`--kinds all`, 124 of 124 mutants, 4 left, all equivalent). Since batch 66's `main` (3ca056487, 2026-11-16), one commit changed it: a4b2d4a852 (#3521, local DuckDB runs take their memory limit from what is free and spill outside OneDrive), which bounds the hashed compare's DuckDB connection with `free_memory.bound`. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 124 mutants, fewer than 150, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 66's: test_meta_compare_edges, test_meta_compare_totals, test_dataops and test_meta_compare_mutation (the file batch 66 added). No other test_meta_compare mutation, re-score or uncapped file is on `main`. None of these files reads `docs/`, `examples/` or `app/`, so nothing was deselected.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `meta/compare.py` | test_meta_compare_edges, test_meta_compare_totals, test_dataops, test_meta_compare_mutation | 124 of 124 (122 + 2) | 120 / 4 | **96.8%** | 118/122 → 118/122 | 2/2 → 2/2 | 120 / 4 | **96.8%** | 4 equivalent |

No new tests were needed: today's run kills every mutant but the four batch 66 already explained as equivalent, so the "after" figure is the "before" one.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **meta/compare.py**: the same four mutants batch 66 left, now one line lower because of the `free_memory` import (#3521). The new `free_memory.bound` call gave no mutant of its own. Batch 66's tests still kill everything else. No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `meta/compare.py` | 27 | `if TYPE_CHECKING` negated | Equivalent, as batch 66 said: it only imports `pyarrow.dataset` at module load instead of for type checking; the annotations are strings, and the functions import it themselves. |
| `meta/compare.py` | 187 | `left or 0` to `left or 1` | Equivalent, as batch 66 said: while `FLOAT_TOLERANCE` equals `FLOAT_FLOOR` (both 1e-9), with a zero or missing left total the scale `max(1, abs(right))` times the tolerance is never below the floor the original takes anyway. |
| `meta/compare.py` | 187 | `right or 0` to `right or 1` | Equivalent for the same reason, with a zero or missing right total (as batch 66 said). |
| `meta/compare.py` | 220 | `strict=True` to `strict=False` | Equivalent, as batch 66 said: both sides' totals come from the same list of columns, so the lists always have the same length. |

Every reason batch 66 gave still holds.
