# Mutation testing, batch 711

A re-score of `spark_sql_params.py`, which fills `spark.sql`'s parameters: `:name` markers from a dict and `?` markers from a list, each value written as a Spark literal (INT or BIGINT at the 32-bit edge, NaN and the infinities as DOUBLE, a Decimal Spark's DECIMAL can hold), `?` and colons inside strings left alone, DataFrames in `{}` fields, and `getArgument` calls. It was first scored in batch 34 at **98.7%** (point mutants, 150 of 169, 2 equivalent), its boundary mutants in batch 36 at **88.9%** (8 of 9, 1 equivalent), and both kinds together in batch 235 at **98.7%** (150 of 178, `--kinds all`, 2 equivalent). No commit has changed it since batch 235's `main` (ddc89182, 2026-11-20), and no open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 178 mutants, so a sample of 150 was run (141 point, 9 boundary), the same sample as batch 235. The test set was batch 235's: test_spark_sql_params_mutation, test_spark_sql_params and test_sql_cell_widgets. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_sql_params.py` | test_spark_sql_params_mutation, test_spark_sql_params, test_sql_cell_widgets | 150 of 178 (141 + 9) | 148 / 2 | **98.7%** | 140/141 → 140/141 | 8/9 → 8/9 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found, and no new tests were needed.

### What the survivors were, and the tests that now kill them

None: both survivors are the equivalent mutants batches 34, 36 and 235 found.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_sql_params.py` | 43 | `value > 0` to `value > 1`, and to `value >= 0` | Equivalent, as batches 34, 36 and 235 said: the value there is always an infinity, so the comparisons agree. |

Batch 34's other equivalent mutant (line 103, `zip(..., strict=True)` to `strict=False`) wasn't in this sample, as in batch 235.
