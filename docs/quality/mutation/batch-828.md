# Mutation testing, batch 828

A targeted re-score of `sql.py` and `spark_complex.py`, aimed at the code merged this week. This batch takes the mutants on the lines that four commits last changed:
- 2cf8d1c6a2 (#3910, WR-373): element_at's index goes into the index-0 check as its node, not its text, so a rewrite inside the index is kept (`spark_substring` in `sql.py`).
- a54921312d (#3925, WR-377): try_element_at refuses index 0 too (the same loop in `sql.py`), and Databricks SQL's element_at stops with INVALID_ARRAY_INDEX_IN_ELEMENT_AT for an index past either end (`mark_calls`, `_index_offsets` and the new `_ansi_element` in `spark_complex.py`).
- 814d0d7075 (#3930, WR-378): a subscript of a concat, or of another operator, is written in parentheses (the new `_bracketed_concats`, called from `duckdb_sql` in `sql.py`), and `_ansi_element` compares the index with LEN and -LEN, with no ABS, so the smallest BIGINT stops by name.
- ddee66e992 (#3896, WR-372): size of NULL is NULL in Databricks SQL. Its one line in `sql.py` passes `ansi=databricks` to `spark_complex_results` and holds no mutant. Its `spark_complex.py` lines are batch 824's.

Batches 824 and 826 take this week's other lines of `spark_complex.py`.

The modules' earlier pages:
- `sql.py`, the Spark SQL translation to DuckDB: batch 7 at **72.0%** before and **96.0%** after (150 of 894), batch 157 (boundary only, 17 of 17), batch 176 at **77.7%**, then **94.4%** (kinds all, uncapped, 1,513 of 1,513), and batch 794 at **95.5%** (22 of 2,269, targeted), with 1 equivalent.
- `spark_complex.py`, Spark's arrays, maps and structs once a statement's tables are bound: batch 752 at **81.3%**, then **88.0%** (kinds all, 150 of 296), with 18 equivalent, and batch 800 at **93.2%** (44 of 590, targeted), with 3 equivalent.

Since batch 794's `main` (a4096fea8), six commits changed `sql.py`: the four above, #3913 (map_contains_key on DuckDB 2.0.1) and #3918 (WR-924, IGNORE NULLS). No open fix on `main` touches the targeted lines.

The run was at `main` 4d1251cf07 (2026-12-13), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 9 of `sql.py`'s 2,277 mutants (23 lines) and 14 of `spark_complex.py`'s 670 (25 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The full test sets of both modules are slow, so both modules ran the same 14 files, the ones that exercise element_at, try_element_at, a[i], get(), concat subscripts and size: the files that came with the four commits (test_spark_element_at_key_rewrites, test_spark_element_at_bounds, test_spark_concat_subscript, test_databricks_size_of_null), test_databricks_map_size_explode, test_databricks_array_index_bounds, test_databricks_index_offset, test_databricks_struct_field_index, test_spark_complex, test_spark_complex_differential, test_spark_function_names and test_spark_complex_mutation, _b and _c (489 tests). `test_spark_complex.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 238, 531, 752 and 800.

Every mutant was killed. One full pass of the 14 files takes about 106 s; with `-x` most kills came well before that, as the commits' own files run first. Three kills were run again by hand on a mutated copy, and each fails a test: `sql.py` 1965 (`_with_args(..., copy=False)` to `copy=True`) fails `test_an_arrays_index_0_still_stops` for `element_at(a, element_at(a, k - 2))` (the inner element_at is copied before the loop reaches it, so its index 0 gives NULL); `spark_complex.py` 344 (`meta.pop(_ELEMENT, False)` to `True`) fails `test_spark_gives_null_for_an_index_out_of_range` for `a[-2]`; and 574 (`c.name == name` to `!=`) fails `test_index_0_stops_in_try_element_at_too`. No new tests were needed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql.py` | the 14 files above (1 test deselected) | 9 of 2,277, targeted (9 + 0) | 9 / 0 | **100%** | 9/9 → 9/9 | none | 9 / 0 | **100%** | none |
| `spark_complex.py` | the 14 files above (1 test deselected) | 14 of 670, targeted (14 + 0) | 14 / 0 | **100%** | 14/14 → 14/14 | none | 14 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed. The tests that came with #3910, #3925 and #3930 kill every mutant on their lines.

### Left

None. These are new lines, so no earlier batch's reason is reused or withdrawn.
