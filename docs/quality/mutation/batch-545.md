# Mutation testing, batch 545

A re-score of `spark_datetime.py` on today's `main`. It turns Spark's datetime patterns into DuckDB SQL for `date_format`, `from_unixtime`, `to_date`, `to_timestamp` and `unix_timestamp`, and reads a zone given as a fixed offset. It was last scored in batch 83 at **98.0%** (kinds all, 150 of 291 sampled), with 3 equivalent mutants. Since batch 83's `main` (70da27aad, 2026-11-17) it has changed in four commits: #2933 (built-ins that gave silent wrong answers), #2944, #3151 (date and time functions answer as Spark 3.5 does, which added `fixed_offset`) and #3238 (sub-second timestamps: the S letters read up to their count, `_fraction_shape`). The module now has 399 mutants.

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The module has 399 mutants, so a sample of 150 was run.

The test set was batch 83's, as batch 83 ran it:
- test_spark_datetime, test_spark_local, test_sqlcompat_rules_mutation and test_spark_datetime_mutation.
- From test_spark_compat, its four date and time tests, by node id: `test_dates_and_times` and the three `test_unix_timestamp_*` tests.
- `test_spark_datetime.py::test_what_still_differs_is_listed_in_the_compatibility_docs` reads `docs/`, so it was left out with `--deselect`.

One mutant (line 78, `end += 1` to `end += 0` in `tokens`) never ends and fills memory. It was stopped for lack of memory after 112 s and counts as killed, as in batch 83.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_datetime.py` | test_spark_datetime (one test deselected), test_spark_local, test_sqlcompat_rules_mutation, the four date and time tests of test_spark_compat, test_spark_datetime_mutation (+ test_spark_datetime_mutation_b) | 150 of 399 (140 + 10) | 109 / 41 | **72.7%** | 104/140 → 134/140 | 5/10 → 7/10 | 141 / 9 | **94.0%** | 9 equivalent |

No bug was found. The "after" figures come from re-running the 41 survivors with `--only` once the new tests were in. Most survivors were in the code #3151 and #3238 added.

### What the survivors were, and the tests that now kill them

- A fixed offset is read to the second:
  - `Z`, `+05`, `+5:30`, `+05:30`, `+0530`, `+05:30:15`, `+053015`, and `GMT+2` and `UTC-05:30`.
  - A minus sign gives a negative offset.
  - It goes up to `+05:59`, `+05:00:59` and `±18:00`.
  - `+05:60`, `+05:00:60`, `+18:00:01`, `+18:01`, `+19`, a region and empty text aren't fixed offsets.
- The zone's short name `z` is UTC in UTC.
- A year with more digits than its letters starts with `+`: `yyyy` of 9999 is `9999`, and of 10000 it is `+10000`.
- A run of 100 letters stops as Spark does ("Spark stops on it too").
- Reading text:
  - Up to six S letters read as microseconds (`%f`), and more as nanoseconds (`%n`).
  - Reading is lenient unless asked to be strict. Text with more digits of a second than the pattern has S letters is NULL, or stops when strict.
  - More than six S letters with an offset are refused by name (`'SSSSSSS'`).
  - The text must match a shape only when a run of S isn't six letters. Each letter has its piece in that shape: digits, a name (`MMM`, `a`), an offset (`X`) or a zone id (`VV`).
- → `test_spark_datetime_mutation_b.py`. The test that runs a reading's SQL first writes it in the app's DuckDB dialect (`sql.KfDuckDB`), as the app does. DuckDB 2 refuses the SQL's old `x -> body` lambdas as they are.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_datetime.py` | 24 (three) | a text letter's most in `_MOST` (G, M, L, Q, q or E) from 5 to 6 | Equivalent: `_SPARK_MOST` stops each of these letters at five, before `_MOST` is checked. |
| `spark_datetime.py` | 120 | `_MOST.get(c, 99)` to `100` | Equivalent: the only letters not in `_MOST` are y, V and z, and those stop earlier (y past six, V other than two, z past three). |
| `spark_datetime.py` | 256 | `len(run) <= 4` to `<= 5` for L | Equivalent: `tokens` already refuses five L (`_SPARK_MOST`). |
| `spark_datetime.py` | 173 | `n > 1` to `n > 0` for y | Equivalent, as batch 83 said for d, m and s: one letter then goes through `_pad` with 1, which gives the same unpadded text. |
| `spark_datetime.py` | 178, 180, 192 | `n > 1` to `n >= 1` for d, D and h, K, k, H | Equivalent, as batch 83 said for d (then line 145): `_pad` with 1 gives the same text. |
