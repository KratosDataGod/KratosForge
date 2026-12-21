# Mutation testing, batch 752

A re-score of `spark_complex.py`. It types a Spark SQL statement once its tables are bound, and then gives the map forms of `size`, `explode` and `LATERAL VIEW`, Spark's `reverse` and `sequence` of arrays and integers, `typeof`, `to_json`, an int type for a shift of an int, and now Spark's text for an array, map or struct cast to STRING. Batch 86 left it at **92.5%**, batch 238 at **93.3%** (kinds all) and batch 531 at **92.7%** (kinds all, no new tests), with 11 equivalent. Since batch 531's `main` (be5ef815c, 2026-11-28), three commits changed it: #3588 (WR-163: arrays, maps and structs holding decimals cast to string as Spark writes them) and #3600 (WR-165: of any type, with `mark_text`, `_text_sql`, `_complex_text` and `frame_text_casts` for a DataFrame's `Column.cast("string")`), and #3659 (WR-348: `reverse` of an array in Databricks and Spark SQL cells, with `_reverse_arrays`, `_concat_type` and `_array_shaped`). The module grew from 162 to 296 mutants. No open fix on `main` touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 296 mutants, so a sample of 150 was run; it holds no boundary mutant. The machine restarted after the first 101 of them had run, so the other 49 of the same sample were run with `--only` and the two parts added up. The test set was batch 531's (test_spark_complex, test_spark_higher_order, test_spark_complex_mutation, test_spark_complex_cov3, test_spark_complex_rescore, test_spark_builtins_sql_boundary) and the four files that came with the new code: test_spark_complex_text (#3600), test_spark_nested_decimal_text and test_spark_decimal_text (#3588, #3600) and test_databricks_reverse_array (#3659). `test_spark_complex.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 238 and 531. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the 28 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_complex.py` | test_spark_complex (1 test deselected), test_spark_higher_order, test_spark_complex_mutation, test_spark_complex_cov3, test_spark_complex_rescore, test_spark_builtins_sql_boundary, test_spark_complex_text, test_spark_nested_decimal_text, test_spark_decimal_text, test_databricks_reverse_array (+ test_spark_complex_mutation_b) | 150 of 296 (150 + 0) | 122 / 28 | **81.3%** | 122/150 → 132/150 | none | 132 / 18 | **88.0%** | 18 equivalent |

The score stays under 95% because 18 survivors are equivalent; seven of them are ones earlier batches found.

One bug was found and written up, not fixed or pinned. A `reverse` of a lambda's array variable stops with DuckDB's binder error instead of reversing the array: `SELECT transform(array(array(1, 2)), y -> reverse(y))` gives "No function matches ... 'reverse(INTEGER[])'" in a notebook's `spark.sql` and in Spark SQL and Databricks SQL cells on the DuckDB engine, where Spark gives `[[2, 1]]`. The variable has no type from the session's tables and no array's shape, so `_reverse_arrays` leaves DuckDB's text `REVERSE`. A cast inside the lambda (`reverse(CAST(y AS ARRAY<INT>))`) works. It was found while probing the `_reverse_arrays` mutants.

### What the survivors were, and the tests that now kill them

- **spark_complex.py**:
  - A reverse of `a || b` or `concat(a, b)` of two array columns reverses the joined array, in Databricks SQL and Spark SQL; `reverse(s || 'z')` of text is still text (#3659's `_concat_type`, which finds an array on either side of a concat).
  - `_array_shaped`: a concat with an array on either side is an array, two columns aren't; a CASE is an array when every value it can give is (a missing ELSE is NULL), not when one is a column.
  - `_in_arg`: a node is in an argument only when a rewrite typed it and it is, or is inside, a fix's argument; None and an untyped node aren't.
  - `_text_sql` refuses by name a struct with a field whose type couldn't be worked out, and an array or a map without its element types.
  - → `test_spark_complex_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_complex.py` | 150 | `and` to `or` when picking the `LATERAL VIEW` calls that get the map forms | Equivalent, as batches 86, 238 and 531 said. |
| `spark_complex.py` | 197 | `quote_identifiers=False` to `True` | Equivalent, as batches 86, 238 and 531 said (531's line 189): only the typed copy, which is then dropped, is quoted. |
| `spark_complex.py` | 307, 308 (2), 504 | `validate_qualify_columns`, `quote_identifiers` or `identify` to `True` in the typed copies of `_reverse_arrays` and `frame_text_casts` | Equivalent: the copy is only read for types and dropped. Validation raises only for a column its source doesn't have, and the statement's tables (or the frame's schema) are bound first, so DuckDB refuses such a column either way. Probes (a reverse in a lambda, of a subquery's column, of an unknown column, a frame cast after a join and an aliased join, of a struct's field and of a literal array) gave the same answers. |
| `spark_complex.py` | 230, 386 | `-1` to `0` as the default id | Equivalent, as batches 86, 238 and 531 said (531's lines 201 and 261): every marked argument is given an id before the copy is typed, so the default is never read. |
| `spark_complex.py` | 384 (2) | `parent.this is arg` to `is not`, and `parent.type is not None` to `is None` | Equivalent, as batch 531 said (its line 259): the branch for an argument already cast to INT is never reached, because an outer shift is fixed before the shift inside it. |
| `spark_complex.py` | 385 | `return parent.type` dropped | Equivalent, as batch 531 said (its line 260). |
| `spark_complex.py` | 195 | `worked_out`'s `alike` default `False` to `True` | Equivalent: `alike` only types a marked column left untyped inside a typed node from the same column elsewhere, and the one such argument, a text cast's, is typed that way in the second pass anyway. Probes of to_json, typeof, size, a shift, explode and sequence inside a text cast gave the same answers. |
| `spark_complex.py` | 203 | `and` to `or` in the reverse type fix inside `worked_out` | Equivalent: annotate_types gives every node a type (UNKNOWN at worst), and a reverse of a non-array keeps the type it had. |
| `spark_complex.py` | 222 | `and` to `or` in picking a text cast's argument ids | Equivalent: every node marked as an argument is given an id, and only those, so the two tests always agree. |
| `spark_complex.py` | 237 | `node.meta.pop(_PLAIN, False)` default to `True` | Equivalent: `mark_text` always sets `_PLAIN` on a text mark, and only a text mark reads it. |
| `spark_complex.py` | 377 | `_array_shaped`'s last `return False` to `None` | Equivalent: every caller reads it as true or false. |
| `spark_complex.py` | 439 | `_text_sql`'s `depth` default 0 to 1 | Equivalent: it only numbers the lambda variables' names (`kf_tx0`, `kf_tx1`, ...), which stay distinct. |
| `spark_complex.py` | 485 | `frame_text_casts`' `text` default to `True` for every node | Equivalent: its one caller, spark_text_compare, always passes `text`. |
