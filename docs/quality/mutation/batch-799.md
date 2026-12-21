# Mutation testing, batch 799

A targeted re-score of the FLOAT widening merged on 2026-12-16, which makes the Local engine type a FLOAT as Spark does. This batch takes the mutants on the lines that four commits last changed:
- 6c784470e (#4016, WR-982): Databricks SQL (ANSI on) widens a FLOAT beside a whole number, a decimal or text to a DOUBLE in +, -, *, /, %, pmod, greatest and least (`databricks_builtins_sql.ansi_float_widening`, called from `engines/local_sql.py`).
- c31b8fb6d (#4017, WR-983): Spark SQL types a FLOAT as Spark does in /, with decimals, in comparisons and in branches (CASE, if, coalesce, array).
- 38c43a471 (#4019, WR-984): a FLOAT is compared as a DOUBLE in a simple CASE, decode, IN (SELECT ...), nullif and array_contains.
- 4184072df (#4020, WR-985): a FLOAT IN a UNION, INTERSECT or EXCEPT subquery compares as a DOUBLE.

The earlier pages for `databricks_builtins_sql.py` are batches 18, 166, 577 and 796. None of them ran these lines, which came later.

The run was at `main` eebb71bfb (2026-12-17), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 166 of `databricks_builtins_sql.py`'s 1572 mutants (184 lines) and 1 of `engines/local_sql.py`'s 360 (6 lines). The 166 were split into three `--only` runs (55, 55 and 56), added up here. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set, the same for both modules, was the files that came with the four commits (test_databricks_float_widening_wr982, test_spark_float_widening_wr983, test_spark_float_compares_wr984, test_spark_float_in_set_subquery_wr985), the 12 other files that import `databricks_builtins_sql` (test_databricks_builtins_sql_boundary, _cov2, _mutation, _mutation_b, test_databricks_session_functions, test_databricks_sql_cov47, test_databricks_string_paths, test_databricks_table_statements, test_databricks_typed_stops, test_databricks_variant_containers, test_databricks_variant_equal, test_int_multiply_widening) and test_spark_query_corpus. No test was deselected. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivors with `--only`, with the new file added.

The new test passes on DuckDB 1.5.6 and 2.0.0, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each part was also run by hand against the mutants it was written for, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_builtins_sql.py` | the 17 files above (+ test_databricks_float_widening_mutation) | 166 of 1572, targeted (165 + 1) | 143 / 23 | **86.1%** | 142/165 → 156/165 | 1/1 | 157 / 9 | **94.6%** | 8 equivalent, 1 for #4039 |
| `engines/local_sql.py` | the 17 files above | 1 of 360, targeted (1 + 0) | 1 / 0 | **100%** | 1/1 | none | 1 / 0 | **100%** | none |

No bugs were found. One survivor is a gap that PR #4039 (WR-933) was to close; see "Left".

### What the survivors were, and the test that now kills them

A session gives this step a statement `sql.parse` has already written out (pmod is a CASE by then), and a later step names the session's columns again. So for most of these mutants a cell's answer didn't change, and only the statement the step gives back shows them. The new test calls `ansi_float_widening` on its own, with a DuckDB table `t (f FLOAT, i INT)`, and reads that statement.

- Lines 1875 and 2021, which calls are pmod (`n.name.upper() == "PMOD" and len(n.expressions) == 2`: `and` to `or`, `==` to `!=` twice, `2` to `3`) and `_float_parts`' last `return` dropped: pmod(f, 2) widens its FLOAT on Databricks SQL and keeps it on Spark SQL; pmod(f, 2, 3) and foo(f, 2) are left as written.
- Lines 1964 to 1966, the name an unnamed value keeps (the check negated, `and` to `or`, `!=` to `==`, and `quoted=True` to `False`): f * 3 comes back as CAST(f AS DOUBLE) * 3 AS "(f * 3)", and f * 3 AS x, i comes back with no other alias.
- Lines 1871 and 1872, the filter that leaves out a map's own lists (`and` to `or` in two places): map('a', f, 'b', 1) and map(f, 'a', 1, 'b') are held as a list of keys and a list of values. Neither is an array() of the query's own, and both are left as written.
- Line 1978, which value of a CASE is passed over as one that only stops the query (`isinstance(v, exp.Anonymous) and v.name.upper() == "ERROR"` to `or`): a CASE with f and foo(i) has no known type, so (CASE ... END) * 3 is left as written. With f and error('x') it is still a DOUBLE.
- Line 1919, the element type of array_contains' array (`kind is not None and ... and kind.expressions` to `or`): with an array of unknown type, array_contains(foo(i), 0.5) is left as written and f * 3 beside it is still widened. The mutant stopped the whole statement's widening.
- Line 1881, which calls are decode's search values (`isinstance(compare, exp.DecodeCase) and len(compare.expressions) >= 3` to `or`): an IN list of three inside a CASE was read as decode too, and its FLOAT was cast twice. The test checks it is cast once, on both cell kinds.
- → `test_databricks_float_widening_mutation.py`.

The one `engines/local_sql.py` mutant (line 488, `ansi=False` to `True`) was killed by the tests that came with #4017.

### Left

- Line 1975, `_guarded_type`'s shortcut for a value whose type is known (`or` to `and`, and `is not None` to `is None`): equivalent. Without the shortcut, a CASE's type comes from its values. It is the same type where they all have one, and the CASE's own type is kept where they don't. After `annotate_types`, a node's type is never None. Probes of 14 and 21 queries (CASE with and without ELSE, with error(...), in a lambda, inside coalesce) gave the same statement each time.
- Line 1874, the IN filter (`n.expressions and n.args.get("query") is None` to `or`): equivalent. A Spark SQL IN has either a list or a subquery, and both forms give the same answer either way.
- Line 1902, `qualify`'s `quote_identifiers=False` and `identify=False` to `True`: equivalent. The typed copy is only read for its types, and `qualify` has already normalized the names it would quote. f, "f" and F gave the same statement.
- Line 1916, when a value's type is worked out from a lambda (`and` to `or`, and `kind is None` to `is not None`): equivalent. `_value_type` gives back the type `annotate_types` already gave, outside a lambda and for a typed value inside one; 14 queries with lambdas and unknown functions gave the same statement under each.
- Line 1964, `zip(..., strict=True)` to `False`: equivalent. `_output_names_now` gives one name for each of the statement's values.
- Line 1941, whether text in a branch is cast too (`role == "value"` to `!=`): on `main`, Databricks SQL coalesce(f, s), with f a FLOAT and s a STRING column, stops with DuckDB's "Cannot mix values of type DOUBLE and VARCHAR in COALESCE". With the mutant, the STRING is cast as well, and the cell gives a DOUBLE. Not a regression: DuckDB never mixed these. Open PR #4039 (WR-933, Local engine) gives text beside a number in CASE, coalesce, nvl, if and UNION Spark's ANSI type, and the case passes on its head (20185e62c): numeric text is a DOUBLE, and text that isn't a number stops with CAST_INVALID_INPUT. So no test was written here. This line should be scored again once #4039 merges. (#4039 merged on 2026-12-20. Batch 807 reran this mutant, and it still survives, now for array() of a FLOAT and a STRING: WR-1068.)
