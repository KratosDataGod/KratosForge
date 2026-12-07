# Mutation testing, batch 743

A re-score of `spark_time_zone.py`, Spark's timestamps in the session time zone on this PC (WR-120). It was last scored in batch 326 at **88.7%** (kinds all, uncapped: 159 of 159, with 18 equivalent), its first score. `main` hasn't changed the module since batch 326's `main` (ea988e99e, 2026-11-20): its two commits since 2026-11-19 (#3073 and #3151) are older than that run.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 159 mutants, so a sample of 150 was run (143 point, 7 boundary); batch 326 ran all of them. The test set was batch 326's after set: test_spark_time_zone_cov2, test_spark_timezone_state, test_spark_timezone_values and test_spark_time_zone_mutation. Two tests of test_spark_timezone_values read `docs/sql-compatibility.md`, outside `sidecar/`, so they were left out with `--deselect`: `test_spark_time_zone_answers_as_spark_3_5_or_is_refused_by_name` (as in batch 326) and `test_each_refusal_of_timezone_is_still_needed_and_listed`, which is new since. A first "before" run stopped on the unmutated copy because of the second one. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_time_zone.py` | test_spark_time_zone_cov2, test_spark_timezone_state, test_spark_timezone_values (two tests deselected), test_spark_time_zone_mutation | 150 of 159 (143 + 7) | 132 / 18 | **88.0%** | 126/143 → 126/143 | 6/7 → 6/7 | 132 / 18 | **88.0%** | 18 equivalent |

No bugs were found. No new tests were needed: the 18 survivors are the 18 that batch 326 found equivalent. The score is a little lower than batch 326's 88.7% only because this sample leaves out 9 mutants that are killed.

### What the survivors were, and the tests that now kill them

- **spark_time_zone.py**: no new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_time_zone.py` | 60 (2) | `minutes or 0` or `seconds or 0` → `or 1` in the `> 59` tests | Equivalent, as batch 326 said: 1 is not more than 59 either. |
| `spark_time_zone.py` | 86 | `lru_cache(maxsize=64)` → 65 | Equivalent, as batch 326 said: only how many zones are kept. |
| `spark_time_zone.py` | 99 (4) | years to 2101 → 2102; months 4, 7 or 10 → 5, 8 or 11 | Equivalent on this tz database, as batch 326 said: every zone it has gives the same gaps either way. |
| `spark_time_zone.py` | 140 (2) | the default gaps `[3600, 1800]` → 3601 or 1801 | Equivalent, as batch 326 said: fix runs the passes only when the session has gaps, so the default is never used. |
| `spark_time_zone.py` | 140 | gaps tried shortest first | Equivalent, as batch 326 said: at most one WHEN holds. |
| `spark_time_zone.py` | 162 | `_put` returns None | Equivalent, as batch 326 said: its callers don't read what it returns. |
| `spark_time_zone.py` | 176 (4) | `_depth` returns None, `1 - …`, `0 + …`, `default=1` | Equivalent, as batch 326 said: two wrappers' names are never in scope together. |
| `spark_time_zone.py` | 242 (3) | `* (sign)` → `// (sign)`, `seconds >= 0` → `>= 1` or `> 0` | Equivalent, as batch 326 said: `n // -1` is `-n`, and at 0 seconds there are 0 days either way. |
