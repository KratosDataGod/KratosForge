# Mutation testing, batch 792

The second half of a targeted re-score of `spark_complex.py`, aimed at the code merged this week; batch 790 is the first half and says more. The module types a Spark SQL statement once its tables are bound, for the map forms of `size` and `explode`, Spark's `reverse`, text casts of arrays, maps and structs, and now Spark's array index from 0. Batch 86 left it at **92.5%**, batch 238 at **93.3%** (kinds all), batch 531 at **92.7%** (kinds all) and batch 752 at **88.0%** (kinds all, 150 of 296), with 18 equivalent. Since batch 752's `main` (6b421d441, 2026-12-06), eight commits changed it: three SQL translator sweeps (#3827, #3833, #3834), the WR-350 follow-up #3854, and this week's #3848 (WR-354, WR-355, WR-357, WR-360), #3853 (WR-361), #3856 (WR-362) and #3859 (WR-363, WR-364). The lines those four WR commits last changed (304 of them) hold 244 of the module's 556 mutants. This batch runs the second half of them (122): mostly `_index_offsets`' typing and guard, `_value_type`'s branches for transform, CASE, struct fields, map keys, MAP_CONCAT and the map rewrites, `_lambda_host`, `_map_entries_type`, the accumulator helpers and `_lambda_fields`. The other WR commits of the week (#3864, #3867, #3872) added only tests for this module. No open fix on `main` touches it.

The run was at `main` a4096fea8 (2026-12-11), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the 122 mutants were picked with `--only`, so no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The run was split into two `--only` runs of 61 mutants, added up here. The test set was batch 790's: batch 752's 11 files and the 10 that came with this week's code (test_databricks_array_index_bounds, test_databricks_index_offset, test_databricks_reverse_lambda, test_databricks_lambda_result_index, test_databricks_aggregate_accumulator_type, test_databricks_aggregate_start_type, test_databricks_lambda_struct_name, test_databricks_struct_field_index, test_spark_percentile_distinct and test_databricks_map_size_explode). `test_spark_complex.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 238, 531 and 752. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The kills' times showed no late streak of quick kills. The "after" run reran the 31 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each was also run against the mutants it was written for, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_complex.py` | batch 752's 11 files (test_spark_complex with 1 test deselected) and the 10 files above (+ test_spark_complex_mutation_c) | 122 of 556, targeted (122 + 0) | 91 / 31 | **74.6%** | 91/122 → 116/122 | none | 116 / 6 | **95.1%** | 6 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Most of these survivors are in `_value_type`'s helpers, whose cases the end-to-end tests reach only through a few shapes of query. They are pinned with small sqlglot trees.

- **spark_complex.py**:
  - `_index_offsets`: an index that is no whole number (a DOUBLE or a text column) is left to sqlglot, with no guard and no offset.
  - `_lambda_host`: aggregate's element is read from its array and its accumulator isn't (the place and the merge lambda both count).
  - `_lambda_fields` keeps a lambda name as written: `n` stays bare and `` `N` `` stays quoted (`"N"`).
  - `_value_type`: `sort_array` of a lambda's variable is an array of that variable's elements; `array(x)` and `transform(x, y -> z)` of an untyped value are untyped; a field is read only from a dot (`f().l`), not from `f() + l`; a CASE is typed from any branch, not only its ELSE; MAP_CONCAT is typed from its first map and only MAP_CONCAT (another call holding a map is not); `map_keys` of a map is an array of its key type, and of an array, an untyped value or a MAP without its types it is untyped; a struct of name and value pairs is `STRUCT<k INT>`.
  - `_map_entries_type` writes `MAP<INT, TEXT>` and `ARRAY<STRUCT<key INT, value TEXT>>` (nested types, not `MAP(INT, TEXT)`).
  - `_reduce_of_accumulator`: only `kf_a.s` is the accumulator, not `kf_b.s` or `kf_a.x`; `_reduce_start` finds the field `s` wherever it is in the start struct.
  - → `test_spark_complex_mutation_c.py` (the same file as batch 790's).

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_complex.py` | 396, 397 (2) | `validate_qualify_columns`, `quote_identifiers` or `identify` to `True` in `_index_offsets`' typed copy | Equivalent, as batch 752 said of the same arguments in `_reverse_arrays` and `frame_text_casts` (its lines 307 and 308): the copy is only read for types and dropped, and the statement's tables are bound first. |
| `spark_complex.py` | 422 | `index is not None` to `is None` when picking the index's type | Equivalent: annotate_types always types the index, so the mutant always notes INT, never the index's own whole-number type. The note only tells sqlglot to add its 1, which it does for any whole-number type, so the SQL is the same (checked for INT, BIGINT, SMALLINT and an expression). |
| `spark_complex.py` | 597 | `zip(..., strict=True)` to `strict=False` in `_map_entries_type` | Equivalent: the map was checked to have exactly two types just before, and they are zipped with the two names `key` and `value`. |
| `spark_complex.py` | 525 | `zip(..., strict=True)` to `strict=False` in the struct branch of `_value_type` | Equivalent: `kinds` is built from the same `node.expressions`, so the two always have the same length. |

Main changed `spark_complex.py` after this run (#3877, WR-369), and this batch scores only the lines from the WR-354..367 commits. The new tests also pass on main 56edebf67.

The "after" run, of the survivors of batches 790 and 792 together with the new test file, was cut short by a machine restart. It was run again on a4096fea8 in parts, and the results were added up.
