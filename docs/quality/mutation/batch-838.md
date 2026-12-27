# Mutation testing, batch 838

A targeted batch on `databricks_builtins_sql.py`, aimed at the code merged this week. Its `ansi_float_widening` casts a FLOAT to a DOUBLE where Spark and Databricks compare or combine it as one. Two commits changed it. #4019 (WR-984, commit 38c43a4718) compares a FLOAT as a DOUBLE in a simple `CASE f WHEN ...`, `decode`, `f IN (SELECT ...)`, `nullif` and `array_contains`, each with its own role, and lets text in a branch (`coalesce(f, 'x')`) keep its own type. #4020 (WR-985, commit 4184072df5) does the same for an `IN` subquery that is a `UNION`, `INTERSECT` or `EXCEPT`, through the new `_set_leaves`. This batch takes every mutant on the lines those two commits last changed: 75 of 1,572 (74 point, 1 boundary).

Batch 796 last scored this module, targeted at #3867: **66.7%** before and after (4 of 6), with 2 equivalent mutants. Batch 577 last scored it as a whole: **78.0%** before and **96.0%** after (150 of 937). The lines in this batch are new, so no earlier reason applies to them.

The run was at `main` eebb71b (2026-12-19), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. The cap was raised to 100000 and the targeted mutants were picked with `--only`, so no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was the files that run the FLOAT widening: test_spark_float_compares_wr984 and test_spark_float_in_set_subquery_wr985 (the two commits' own tests), test_spark_float_widening_wr983, test_databricks_float_widening_wr982, test_spark_float_keys, test_spark_float_keys_nested, test_spark_float_cast_range, test_spark_float_literal_range and test_spark_float_text. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. One kill was checked by hand: mutant 1477 fails test_spark_float_widening_wr983 (`CAST(0.1 AS FLOAT) * '3'`). The "after" run reran the 3 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.1, on sqlglot 30.23 and 30.27, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_builtins_sql.py` | test_spark_float_compares_wr984, test_spark_float_in_set_subquery_wr985, test_spark_float_widening_wr983, test_databricks_float_widening_wr982, test_spark_float_keys, test_spark_float_keys_nested, test_spark_float_cast_range, test_spark_float_literal_range, test_spark_float_text (+ test_databricks_builtins_sql_mutation_d) | 75 of 1,572, targeted (74 + 1) | 72 / 3 | **96.0%** | 71/74 → 72/74 | 1/1 → 1/1 | 73 / 2 | **97.3%** | 1 equivalent, 1 gap |

One gap was found, outside the lines scored here. In a Spark SQL or Databricks SQL cell on the DuckDB engine, a number next to a STRING column (not a literal) in `coalesce`, `nvl`, `if`, `CASE` or `array` stops with DuckDB's own binder error, such as "Cannot mix values of type DOUBLE and VARCHAR in COALESCE operator". Databricks gives a DOUBLE for a FLOAT and a string, as this module already does for a string literal (`coalesce(f, 'x')` is a double), and Spark SQL with ANSI off gives text. A literal works only because DuckDB casts it when it binds the query. The same stop happens before #4019, and for whole numbers, decimals and doubles too. It wasn't checked against a live Spark here.

### What the survivors were, and the tests that now kill them

- An `array_contains` whose array sqlglot can't type (`array_repeat(i, 2)`, an anonymous function to it) is left alone, and the other FLOAT compares of the same statement are still widened: `f = 0.1` is false, as in Spark. With `and` swapped for `or` on line 1919, the array's element type was read from a type with none, which stopped the whole statement's widening, so `f = 0.1` was true. Tested with the compare in a later, deeper place in the SELECT list and in the WHERE clause, on Spark SQL and Databricks SQL.
- → `test_databricks_builtins_sql_mutation_d.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `databricks_builtins_sql.py` | 1881 | `isinstance(compare, exp.DecodeCase) and len(compare.expressions) >= 3` to `or` | Equivalent: the only other node found there with 3 or more `expressions` is an `IN` list, which then also gets the decode role. Its decode parts are a subset of the parts its plain `IN` role already looks at, with the same partner types, so it widens nothing the plain role doesn't, and a second CAST to DOUBLE changes nothing. `IN` lists with FLOATs, decimals, whole numbers and text gave the same rows on both dialects. |
| `databricks_builtins_sql.py` | 1941 | text in a branch kept out of the widening `role == "value"` to `!=` | Not equivalent, but the mutant is the better answer. It also casts text in `coalesce`, `nvl`, `if`, `CASE` and `array` to DOUBLE. For a string literal that gives the same rows, because DuckDB casts the literal anyway. For a STRING column, `coalesce(f, s)` on Databricks SQL gives 0.10000000149011612 under the mutant, where main stops with DuckDB's binder error (the gap above). A test that kills it would pin that stop, so none was written. |
