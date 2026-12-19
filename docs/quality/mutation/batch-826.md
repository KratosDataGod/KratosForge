# Mutation testing, batch 826

A targeted re-score of `spark_complex.py` and `engines/local_sql.py`, aimed at the code merged this week. `spark_complex.py` types a Spark SQL statement once its tables are bound and gives Spark's answers for the map forms of `size` and `explode`, `reverse`, `sequence`, nested `array_contains` and `array_position`, text casts and the array index from 0; `engines/local_sql.py` runs a SQL cell on DuckDB. For `spark_complex.py`, batch 86 left it at **92.5%**, batch 238 at **93.3%**, batch 531 at **92.7%** and batch 752 at **88.0%** (kinds all, 150 of 296), with 18 equivalent; the targeted batches 790 and 792 reached **95.1%** of their lines and batch 800 **93.2%** (44 targeted, 3 equivalent). Batch 824 has more on the module. This batch takes the lines last changed by three commits of this week: #3919 (WR-374: an inner `array_position` or `array_contains` answers as Spark, written innermost first), #3920 (WR-375: `sequence` in a SQL cell counts as Spark does, down as well as up, by a day for dates, with the wider of its two types) and #3928 (WR-380: nested `array_contains`, `array_position`, `size` and `sequence` take linear time, through `_placed` putting a part itself in its first place). Those 85 lines of `spark_complex.py` hold 38 of its 670 mutants: `_innermost_first`, the WR-374 loop in `spark_complex_results`, the sequence marks, `_placed`'s part placing, the sequence branch of `_complex_types` and `_sequence`. #3920's one line in `engines/local_sql.py` adds `"sequence"` to `_MAP_FORMS`, a tuple of strings, which holds no mutants. No open fix on `main` touches these lines.

The run was at `main` 4d1251cf07 (2026-12-13), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the 38 mutants were picked with `--only`, so no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module's full test set is slow, so the run used batch 824's 14 files, which reach the targeted functions (found with grep): test_spark_complex, test_spark_complex_mutation, test_spark_complex_mutation_b, test_spark_complex_mutation_c, test_spark_complex_cov3, test_spark_complex_rescore, test_spark_higher_order, test_databricks_reverse_array, test_databricks_map_size_explode, test_spark_posexplode_map, test_databricks_map_forms_wr370, test_databricks_size_of_null, and this week's test_spark_nested_array_position (#3919) and test_spark_sequence_forms (#3920); #3928 added no test file. `test_spark_complex.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 238, 531 and 752. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy (438 tests). The kills' times showed no late streak of quick kills. The "after" run reran the 7 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.0, with sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. They assert on tree nodes, not on SQL text, since the two sqlglot versions write some types differently.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_complex.py` | batch 824's 14 files (test_spark_complex with 1 test deselected) (+ test_spark_complex_mutation_e) | 38 of 670, targeted (38 + 0) | 31 / 7 | **81.6%** | 31/38 → 37/38 | none | 37 / 1 | **97.4%** | 1 equivalent |
| `engines/local_sql.py` | none needed | 0 (its one changed line holds no mutants) | none | none | none | none | none | none | none |

No bugs were found in these lines. Batch 824 found one in the map forms of `size`.

### What the survivors were, and the tests that now kill them

- **spark_complex.py**:
  - `_sequence`: a whole number with a type that is not a whole number (`INT` and `DOUBLE`), or a date with a number (`DATE` and `INT`), is left to DuckDB; with `or` for `and` the first raised a ValueError and the second wrote casts of a number to a timestamp.
  - `_sequence`: dates and timestamps without a zone are counted as `TIMESTAMP`, and a timestamp with a zone as `TIMESTAMPTZ` (the condition negated or its `==` turned to `!=` swaps them; the answers only differ across a daylight-saving change in the session's time zone, so the test reads the casts in the tree).
  - `_placed`: the part itself goes in its first place and a copy in any other (the condition negated, or `in` turned to `not in`, put the copy first).
  - → `test_spark_complex_mutation_e.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_complex.py` | 161 | `_innermost_first`'s `depth` starts counting at 1, not 0 | Equivalent: every node's depth grows by the same 1, so the order the nodes are sorted in is the same. |
