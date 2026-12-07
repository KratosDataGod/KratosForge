# Mutation testing, batch 762

A re-score of `spark_datetime.py` on today's `main`. It turns Spark's datetime patterns into DuckDB SQL for `date_format`, `from_unixtime`, `to_date`, `to_timestamp` and `unix_timestamp`, and reads a zone given as a fixed offset. Batch 83 scored it at **98.0%** (kinds all), batch 187 its boundary mutants, and batch 545 at **94.0%** (kinds all, 150 of 399 sampled), with 9 equivalent mutants. The module hasn't changed on `main` since batch 545.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 399 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 545's:
- test_spark_datetime, test_spark_local, test_sqlcompat_rules_mutation, test_spark_datetime_mutation and test_spark_datetime_mutation_b.
- From test_spark_compat, its four date and time tests, by node id: `test_dates_and_times` and the three `test_unix_timestamp_*` tests.
- `test_spark_datetime.py::test_what_still_differs_is_listed_in_the_compatibility_docs` reads `docs/`, so it was left out with `--deselect`.

One mutant (line 78, `end += 1` to `end += 0` in `tokens`) never ends and fills memory. The kernel stopped it for lack of memory and it counts as killed, as in batches 83 and 545.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_datetime.py` | test_spark_datetime (one test deselected), test_spark_local, test_sqlcompat_rules_mutation, the four date and time tests of test_spark_compat, test_spark_datetime_mutation, test_spark_datetime_mutation_b | 150 of 399 (140 + 10) | 141 / 9 | **94.0%** | 134/140 → 134/140 | 7/10 → 7/10 | 141 / 9 | **94.0%** | 9 equivalent |

No bugs were found. The sample is the same as batch 545's, and its 9 survivors are the same 9, so no new tests were needed.

### What the survivors were, and the tests that now kill them

- **spark_datetime.py**: no new tests needed. Each survivor is one that batch 545 (and, for the `_pad` ones, batch 83) found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_datetime.py` | 24 (three) | a text letter's most in `_MOST` from 5 to 6 | Equivalent, as batch 545 said: `_SPARK_MOST` stops each of these letters at five, before `_MOST` is checked. |
| `spark_datetime.py` | 120 | `_MOST.get(c, 99)` to `100` | Equivalent, as batch 545 said: the only letters not in `_MOST` are y, V and z, and those stop earlier. |
| `spark_datetime.py` | 256 | `len(run) <= 4` to `<= 5` for L | Equivalent, as batch 545 said: `tokens` already refuses five L (`_SPARK_MOST`). |
| `spark_datetime.py` | 173 | `n > 1` to `n > 0` for y | Equivalent, as batches 83 and 545 said: one letter then goes through `_pad` with 1, which gives the same unpadded text. |
| `spark_datetime.py` | 178, 180, 192 | `n > 1` to `n >= 1` for d, D and h, K, k, H | Equivalent, as batches 83 and 545 said: `_pad` with 1 gives the same text. |
