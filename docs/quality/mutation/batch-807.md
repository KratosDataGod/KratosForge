# Mutation testing, batch 807

A targeted re-score of the Local engine's Databricks SQL typing of text beside a number, merged on 2026-12-20. This batch takes the mutants on the lines that one commit last changed:
- 1da85fc5c (#4039, WR-933): on Databricks SQL (ANSI), CASE, if, coalesce, nvl2 and UNION with text among numbers take Spark's ANSI type, a BIGINT or a DOUBLE. The text is cast as Spark casts it, where DuckDB kept the number's own type and rounded '2.5' to 3. The change is in `spark_branch_types.py` (`_ANSI_FROM_TEXT`, `_converted`, `_call_types`, `_set_types`) and the call from `engines/local_sql.py` (`_branch_types`).

The batch also reruns the one mutant that batch 799 left for #4039: `databricks_builtins_sql.py` line 1941, mutant 1512, which decides whether text in a branch is cast in the FLOAT widening.

The earlier pages are batch 482 for `spark_branch_types.py`, batches 7, 158, 241, 652, 796, 799, 826, 836 and 848 for `engines/local_sql.py`, and batch 799 for line 1941. None of them ran #4039's lines, which came later.

The run was at `main` c3804c5af (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 45 of `spark_branch_types.py`'s 335 mutants (38 lines) and 7 of `engines/local_sql.py`'s 365 (10 lines). The 45 were split into two `--only` runs (22 and 23), added up here. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set, the same for all three modules, was test_databricks_text_branch_types (#4039, with its PySpark-captured fixture), test_spark_branch_types_cov8, test_spark_branch_types_mutation_b, test_databricks_float_widening_wr982, test_databricks_float_widening_mutation, test_spark_float_widening_wr983 and test_spark_query_corpus. No test was deselected. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivors with `--only`, with the new file added.

The new test passes on DuckDB 1.5.6, 2.0.0 and 2.0.1, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. It was also run by hand against its mutants, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_branch_types.py` | the 7 files above (+ test_spark_branch_types_mutation_c) | 45 of 335, targeted (45 + 0) | 38 / 7 | **84.4%** | 38/45 → 39/45 | none | 39 / 6 | **86.7%** | 3 equivalent, 1 for WR-1065, 2 for WR-1066 |
| `engines/local_sql.py` | the 7 files above | 7 of 365, targeted (7 + 0) | 7 / 0 | **100%** | 7/7 | none | 7 / 0 | **100%** | none |
| `databricks_builtins_sql.py` (line 1941 only) | the 7 files above (+ test_spark_branch_types_mutation_c) | 1 of 1572, batch 799's survivor | 0 / 1 | **0%** | 0/1 | none | 0 / 1 | **0%** | 1 for WR-1068 |

Four possible bugs were found next to these lines and sent to the Local engine lane with repro tests: WR-1065 to WR-1068 (see "Left"). Their cases are left out of the new test, as the ledger's rule asks. The Local engine lane checked them against PySpark 3.5.3 and 4.0.1; what it found is given with each.

### What the survivors were, and the test that now kills them

- Line 261, which greatest() or least() calls keep their types (`any(k[0] == "text" ...)` to `!=`): no test had greatest or least over numbers alone. With `!=`, least(i, l, d) over INT, BIGINT and DECIMAL(4,1) was left to DuckDB, which typed it DECIMAL(20,1). Spark widens INT and BIGINT to BIGINT, a DECIMAL(20,0), and that with DECIMAL(4,1) to DECIMAL(21,1).
- → `test_spark_branch_types_mutation_c.py`.

### Left

- Line 102, `_wider_all`'s `ansi=False` default to `True`; line 254, `_call_types`' `ansi=False` default to `True`; and line 294, `_set_types`' `ansi=False` default to `True`: equivalent. Every call passes `ansi` itself.
- Line 163, `have[0] == "text" and want[0] in ("int", "double", "decimal")` to `or`: with `or`, a number widened to a DECIMAL is cast as Spark's ANSI cast, which stops past the decimal's range, instead of with TRY_CAST, which gives NULL. On Databricks SQL, coalesce(l, d), with l = 9223372036854775807 and d a DECIMAL(38,20), gives d's 1.5 on `main`, and CASE WHEN l > 0 THEN l ELSE d END gives NULL. The mutant stops, in DuckDB's words. Neither matches Spark. Spark 3.5 with ANSI stops (NUMERIC_VALUE_OUT_OF_RANGE). Spark 4.0.1 widens to DECIMAL(38,18) and answers 9223372036854775807.000000000000000000, and Local engine will follow Spark 4. This is WR-1065, so no test was written here.
- Lines 294 and 304, `_set_types`' `nested` (its default `False` to `True`, and `nested=True` to `False` for an inner set operation): the only cases found where it changes an answer put text in the outer set operation, as in (DATE'2024-01-01' UNION ALL TIMESTAMP'...') UNION ALL 'x'. On Databricks SQL, a UNION of a TIMESTAMP with text is a TIMESTAMP in Spark ANSI, and 'x' stops with CAST_INVALID_INPUT. The local engine makes it text (WR-1066), so a test here would pin that. Score these again once WR-1066 is fixed.
- `databricks_builtins_sql.py` line 1941 (batch 799's mutant 1512, `role == "value"` to `!=`): it still survives with #4039 merged. coalesce, if, CASE and nvl of a FLOAT and a STRING column now give Spark's DOUBLE on `main`, through #4039. array(f, n) still stops with DuckDB's "Cannot deduce template type" binder error, and the mutant makes it an array of DOUBLE, as Spark ANSI gives (array<double> [0.10000000149011612, 2.5], confirmed on PySpark by Local engine). #4039 doesn't type array(). This is WR-1068, sent to Local engine with a repro test.

The other two, sent with the same repro file, are on lines this batch didn't change. WR-1066: on Databricks SQL, a UNION of a TIMESTAMP with text gives text, written with +00, where Spark ANSI gives a TIMESTAMP. Spark SQL is already right. WR-1067: on the DuckDB engine's Spark SQL, an inner UNION of 1 and 2.5D isn't widened to DOUBLE before an outer UNION with text, so it gives '1' where Spark gives '1.0'. Local engine's WR-1062 fixes it.
