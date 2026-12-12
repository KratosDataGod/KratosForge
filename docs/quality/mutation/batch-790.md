# Mutation testing, batch 790

A targeted re-score of `spark_complex.py`, aimed at the code merged this week. The module types a Spark SQL statement once its tables are bound and gives the map forms of `size`, `explode` and `LATERAL VIEW`, Spark's `reverse` and `sequence`, `typeof`, `to_json`, Spark's text for an array, map or struct cast to STRING, and now Spark's array index from 0. Batch 86 left it at **92.5%**, batch 238 at **93.3%** (kinds all), batch 531 at **92.7%** (kinds all) and batch 752 at **88.0%** (kinds all, 150 of 296), with 18 equivalent. Since batch 752's `main` (6b421d441, 2026-12-06), eight commits changed it: three SQL translator sweeps (#3827, #3833, #3834), the WR-350 follow-up #3854, and four WR commits of this week. This batch and batch 792 take the mutants on the lines that this week's four WR commits last changed: #3848 (WR-354, WR-355, WR-357, WR-360: an index from 0 when it isn't a literal, an index out of range as each engine answers it, a map column's literal key, a reverse of a lambda's array; `_index_offsets`, `_ansi_index`, `_whole_literal` and much of `_value_type`), #3853 (WR-361: an element of transform's, filter's, array_sort's or array_distinct's array), #3856 (WR-362: reverse and index on aggregate's accumulator; `_reduce_of_accumulator`, `_reduce_start`) and #3859 (WR-363, WR-364: an index on a lambda's struct field, and lambda arguments named like columns; `_lambda_fields`, `_lambda_field`, `_field_type`, `_map_entries_type`). The other WR commits of the week (#3864, #3867, #3872) added only tests for this module. The module has grown from 296 to 556 mutants; 304 of its lines come from those commits, and they hold 244 mutants. This batch runs the first half of them (122) and batch 792 the second half. No open fix on `main` touches the module.

The run was at `main` a4096fea8 (2026-12-11), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the 122 mutants were picked with `--only`, so no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The run was split into two `--only` runs of 61 mutants, added up here. The test set was batch 752's (test_spark_complex, test_spark_higher_order, test_spark_complex_mutation, test_spark_complex_cov3, test_spark_complex_rescore, test_spark_builtins_sql_boundary, test_spark_complex_text, test_spark_nested_decimal_text, test_spark_decimal_text, test_databricks_reverse_array, test_spark_complex_mutation_b) and the files that came with this week's code: test_databricks_array_index_bounds, test_databricks_index_offset and test_databricks_reverse_lambda (#3848), test_databricks_lambda_result_index (#3853), test_databricks_aggregate_accumulator_type (#3856), test_databricks_aggregate_start_type (#3854), test_databricks_lambda_struct_name and test_databricks_struct_field_index (#3859, #3864), test_spark_percentile_distinct (#3867) and test_databricks_map_size_explode (#3872). `test_spark_complex.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 238, 531 and 752. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The kills' times showed no late streak of quick kills. The "after" run reran the 17 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each was also run against the mutants it was written for, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_complex.py` | batch 752's 11 files (test_spark_complex with 1 test deselected) and the 10 files above (+ test_spark_complex_mutation_c) | 122 of 556, targeted (122 + 0) | 105 / 17 | **86.1%** | 105/122 → 120/122 | none | 120 / 2 | **98.4%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_complex.py**:
  - `element_at` of a lambda's struct field, where the lambda's name is also a column of the table (`transform(sa, n -> element_at(n.l, i + 1))` over a table with a column `n`): element_at's rewrite writes `n.l` as a column with table `n`, which must still be read as the lambda's `n`. A quoted lambda name (`` `x y` ``) keeps its quotes in the `STRUCT_EXTRACT` it is read with.
  - A literal index such as `a[1]` stays a literal (`a[2]` in DuckDB), with no guard against a negative index; a column index gets one. An index on what is neither an array nor a map (a DuckDB JSON column) is left to sqlglot.
  - `_lambda_fields` wraps only a struct field that is a lambda's bare name (`{'k': COALESCE(x), 'j': 2}`), and leaves a field that is no name and value pair as it is.
  - The helpers `_value_type` reads: `_element_type` of what is not an array is None; `_lambda_host` gives aggregate's element its array and its accumulator, array_sort's comparator and filter's index none; `_map_entries_type` of what is not a map is None, and MAP_FROM_ENTRIES needs both a key and a value; `_reduce_of_accumulator` finds the accumulator read inside an inner lambda of the merge, and only `kf_a.s` is the accumulator; `_reduce_start` reads the first argument's field `s` and is None for a reduce with no arguments.
  - → `test_spark_complex_mutation_c.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_complex.py` | 378 | `_index_offsets`' `ansi` default `False` to `True` | Equivalent: its one caller, `spark_complex_types`, always passes `ansi`. |
| `spark_complex.py` | 249 | `and` to `or` in the reverse type fix inside `worked_out` | Equivalent, as batch 752 said (its line 203): annotate_types gives every node a type (UNKNOWN at worst), so the type is never None, and a reverse of a non-array keeps the type it had. |

Main changed `spark_complex.py` after this run (#3877, WR-369), and this batch scores only the lines from the WR-354..367 commits. The new tests also pass on main 56edebf67.

The "after" run, of the survivors of batches 790 and 792 together with the new test file, was cut short by a machine restart. It was run again on a4096fea8 in parts, and the results were added up.
