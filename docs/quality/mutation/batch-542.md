# Mutation testing, batch 542

A re-score of `spark_udf.py` on today's `main`. It gives Python UDFs on this PC's Spark: `udf`, `pandas_udf`, `spark.udf.register` and `call_udf`, how each return type fits, and the Arrow type of a `pandas_udf`'s result. It was last scored in batch 88 at **98.7%** (kinds all, 150 of 240 sampled), with 2 equivalent mutants. Since batch 88's `main` (e80b1a87c, 2026-11-17) it has changed in five commits: #2944, #2991 (a `pandas_udf`'s numpy arrays as lists for an `ArrayType`), #3028 (numpy datetime arrays as datetimes), #3118 (numbers keep their rows beside a null) and #3190 (text returned for a number type stops, as in Spark).

The run was at `main` be5ef815c (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The module has 260 mutants, so a sample of 150 was run.

The test set was batch 88's (test_spark_udf, test_spark_api_mutation, test_spark_udf_mutation), and test_spark_udf_cov3 from `main`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_udf.py` | test_spark_udf, test_spark_udf_cov3, test_spark_api_mutation, test_spark_udf_mutation (+ test_spark_udf_mutation_b) | 150 of 260 (149 + 1) | 145 / 5 | **96.7%** | 144/149 → 146/149 | 1/1 → 1/1 | 147 / 3 | **98.0%** | 3 equivalent |

No bug was found. The "after" figures come from re-running the 5 survivors with `--only` once the new tests were in.

### What the survivors were, and the tests that now kill them

- A `pandas_udf`'s kind is read from type hints that are real types, not only text. `-> float` is an aggregate, a Series or a DataFrame is scalar, and an `Iterator` argument is an iterator. The other test files use `from __future__ import annotations`, so their hints are all text. The new file doesn't, on purpose.
- A numpy scalar goes by its `item()`. Only an array goes by the array path, which lists datetimes in microseconds. So a `datetime64[ns]` scalar is its whole number of nanoseconds, as numpy gives it.
- → `test_spark_udf_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_udf.py` | 157 | `ignore_index=True` to `False` when joining an iterator `pandas_udf`'s parts | Equivalent, as batch 88 said: only the values are read (`list(out)`), never the index. |
| `spark_udf.py` | 363 | `return False` to `return None` for a name already registered | Equivalent, as batch 88 said (then line 331): `_taken`'s answer is only used as a condition. |
| `spark_udf.py` | 75 | `zip(..., strict=True)` to `strict=False` for a struct from a sequence | Equivalent: the line before checks that the sequence has as many values as the struct has fields. |
