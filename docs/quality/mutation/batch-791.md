# Mutation testing, batch 791

A targeted re-score of `spark_complex.py`, aimed at the code merged since batches 790 and 792. The module types a Spark SQL statement once its tables are bound. It gives Spark's answers for `size` and `explode` of maps, `sequence`, `array_contains` and `array_position`, `element_at` and subscripts. This batch takes the mutants on the lines that seven commits last changed:
- ab00a35a44 (#3897, WR-370): the remaining MAP forms. A size inside another size, a map a function builds, and a size inside Spark's overflow-checked arithmetic are typed as maps (`_placed`, and the fresh typing pass in `spark_complex_results`).
- ddee66e992 (#3896, WR-372): size of NULL is NULL in Databricks SQL (ANSI) and -1 in Spark SQL (`_size_tree`'s `ansi`).
- eec3f58f32 (#3919, WR-374): an inner array_position or array_contains answers as Spark (`_innermost_first`).
- 90ff986732 (#3920, WR-375): sequence counts as Spark does: down without a step, by a day for dates, and a date step added to the start once per element (`_sequence`).
- a54921312d (#3925, WR-377): element_at out of range stops under Databricks ANSI, and index 0 is refused for try_element_at.
- 283c1319b3 (#3928, WR-380): nested array_contains, array_position, size and sequence take linear time.
- 814d0d7075 (#3930, WR-378): a subscript of concat answers as Spark.

The module's earlier pages are batches 86, 176, 187, 238, 531, 752, 790, 792, 796 and 800. Batches 790 and 792 took this module's lines from earlier in the week (WR-367 and WR-369, at `main` a4096fea8). These lines came later.

Lane B's open branch (`claude/project-thread-0549ny-mut824`, not yet on `main`) scores some of the same lines in parallel. Its batches 824 and 826 take #3919, #3920 and #3928, and its batch 828 takes #3896, #3925 and #3930. Its test files there are `test_spark_complex_mutation_d.py` and `_e`, so this batch adds none under those names. Both runs were made independently at about the same time, and the numbers here are this run's only. #3897 (WR-370) is in no lane B batch.

The run was at `main` 814d0d7075 (2026-12-13), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 96 of the module's 670 mutants, on 173 lines. Since then, `main` c8dae2bc90 (#3932, WR-381) changed `_sequence` again: a step that can't reach stop now stops. The score above is for 814d0d7075. The run was split into two `--only` runs of 48, added up here. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set was batch 752's (test_spark_complex, test_spark_higher_order, test_spark_complex_mutation, test_spark_complex_cov3, test_spark_complex_rescore, test_spark_builtins_sql_boundary, test_spark_complex_text, test_spark_nested_decimal_text, test_spark_decimal_text, test_databricks_reverse_array, test_spark_complex_mutation_b), with test_spark_complex_mutation_c, test_databricks_array_index_bounds and test_databricks_index_offset. It also took the files that came with these commits: test_databricks_map_forms_wr370 (#3897), test_databricks_size_of_null and test_databricks_map_size_explode (#3896), test_spark_nested_array_position (#3919), test_spark_sequence_forms (#3920), test_spark_element_at_bounds (#3925, #3930), test_spark_concat_subscript (#3930) and test_spark_element_at_key_rewrites (#3910). `test_spark_complex.py::test_docs_list_what_still_differs` reads `docs/`, so it was deselected, as in batches 238, 531, 752 and 790. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The kills took 12 to 177 s, and the survivors 103 to 162 s. The kills' times showed no late streak of quick kills. Three killed mutants picked at random (168, 231, 278) were run again by hand without `-x`, and each failed real tests.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_complex.py` | the 22 files above | 96 of 670, targeted (96 + 0) | 80 / 16 | **83.3%** | 80/96 → 80/96 | none | 80 / 16 | **83.3%** | 6 equivalent, 10 not killed |

No test was added, so there was no "after" run. Each of the 16 survivors is below. Six are equivalent, for the reason given. Ten are not killed. For each of those, the mutant was run against 12 to 42 queries aimed at it, on both cell kinds (Databricks SQL and Spark SQL). Every query gave the same answer or the same error as the original. A gap in the tests can't be ruled out, so they aren't counted as equivalent.

## Bugs found

While the survivors were being checked, four answers differed from Spark's on `main`. None of them comes from a mutant, and none is pinned here. The mutation ledger gave each an id, and the owning thread has a test that lands with the fix:
- **WR-387** (Dbx parity): size() of a MAP column inside sequence(...) or flatten(...) isn't typed as a map. `SELECT sequence(1, size(mm)) FROM m` stops with DuckDB's Binder Error for `array_length(MAP(VARCHAR, INTEGER))`. Spark gives [1, 2].
- **WR-389** (Dbx parity): a sequence with a NULL date end, `sequence(DATE'2024-01-01', CAST(NULL AS DATE))`, stops with a Binder Error for `generate_series(DATE, DATE)`. Spark gives NULL.
- **WR-390** (Dbx parity): a date sequence with a step under a day, `sequence(DATE'2024-01-01', DATE'2024-01-02', INTERVAL 6 HOURS)`, gives 2024-01-01 four times and then 2024-01-02. Spark stops on a step that isn't whole days for dates.

WR-930 (batch 793) is the fourth, in `spark_aggregates.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_complex.py` | 95 | `_placed`'s `read_once: bool = False` default to `True` | Equivalent: all four callers pass `read_once`, so the default is never used. |
| `spark_complex.py` | 120 | `_size_tree`'s `ansi: bool = False` default to `True` | Equivalent: the one caller that leaves `ansi` out passes `is_map=None` (`array_size`). There, `empty` is NULL whatever `ansi` is (`is_map is None or ansi`). |
| `spark_complex.py` | 108 | `not column.table and column.name.startswith("kf_part_")` to `or` | Equivalent: in a template's tree the only columns are the `kf_part_` placeholders. The lambda variables (`kf_i`, `kf_v`) and `kf_once.kf_<name>` don't parse as columns, as checked, so the first part never decides. The parts themselves go in after the list of columns is taken. |
| `spark_complex.py` | 161 | `_innermost_first`'s `count = 0` to `1` | Equivalent: every depth is one more, so the sort by depth gives the same order. |
| `spark_complex.py` | 341, 355 | `a.meta.get(_ARG) and _ID in a.meta` to `or` (two places) | Equivalent: every node with `_ARG` is given an `_ID` just before (line 309), and nothing else sets `_ID`, so both parts are true or both false. |
| `spark_complex.py` | 855 | `point = "TIMESTAMPTZ" if kind == "TIMESTAMPTZ" else "TIMESTAMP"` negated | Not killed. The engine runs a cell's DuckDB session in UTC: answers came back in UTC even after another TimeZone was set on the connection. In UTC, a day or an hour added to a TIMESTAMP and to a TIMESTAMPTZ gives the same instant. Sequences of dates, TIMESTAMP_NTZ and TIMESTAMP_LTZ, by days, hours, seconds and months, gave the same answers with either cast. |
| `spark_complex.py` | 855 | `kind == "TIMESTAMPTZ"` to `!=` | Not killed, for the same reason. |
| `spark_complex.py` | 842 | `start.is_type(*_WHOLE) and end.is_type(*_WHOLE)` to `or` | Not killed: when one bound is a whole number and the other isn't (a decimal, a double, a date), Spark and the original both stop, and the mutant stopped with the same DuckDB error in every query tried. |
| `spark_complex.py` | 847 | `start.is_type(*_DATES) and end.is_type(*_DATES)` to `or` | Not killed, for the same reason, with a date and an int or a string. |
| `spark_complex.py` | 112 | `parts[name].copy() if name in placed else parts[name]` negated, and `name in placed` to `not in` | Not killed: the part's own node goes in a later place and copies elsewhere, so in a template that names a part three or more times, the same node sits in two places. The SQL written is the same. A later rewrite that replaced a node inside it would change only one place, but none was found: nested size, flatten, sequence, map_concat and array forms inside array_contains and array_position gave the same answers. |
| `spark_complex.py` | 312 | `worked_out`'s `alike: bool = False` default to `True` | Not killed: every statement would also type an untyped column from a column of the same text elsewhere. The 42 map and array queries tried gave the same answers; the fresh pass below types the same columns. |
| `spark_complex.py` | 340 | `n.meta[_KEY] in ("size", "explode", "lateral") and any(...)` to `or` | Not killed: more nodes go to the fresh typing pass, which fills only a type that is still missing and is a MAP. The 42 map and array queries tried gave the same answers. |
| `spark_complex.py` | 353 | `worked_out(lambda n: False, overwrite=True)` to `lambda n: True` | Not killed: the pass keeps the types rewrites gave before it types afresh, with `overwrite=True`. The same queries gave the same answers. |
| `spark_complex.py` | 356 | `types.get(i) is None and fresh.get(i) is not None and fresh[i].is_type(MAP)` to `or` | Not killed: a type worked out afresh can then replace one already known, or fill one that isn't a MAP. The same queries gave the same answers. |

The not-killed mutants in the typing pass (lines 312 to 356) are where WR-387 also lies. Its fix is likely to change this code, and the fix's tests may then kill them.
