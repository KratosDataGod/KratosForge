# Mutation testing, batch 745

A re-score of `spark_map.py`, which gives this PC's Spark `mapInPandas`, `mapInArrow`, `foreach`, `foreachPartition`, `groupBy().applyInPandas` and now `groupBy().cogroup().applyInPandas`. It was last scored in batch 516 at **90.5%** (kinds all), and before that in batches 40 and 236, each at **90.5%**, with 7 equivalent mutants. Since batch 516's `main` (7b43ff88, 2026-11-26), three commits changed it: #3451 (cogroup runs), #3565 (applyInPandas grouped by an expression, as Spark groups by its value, through a hidden key column) and #3577 (that key typed as Spark types it). None is an open bug fix. The module grew from 74 to 116 mutants, so most of the new code is scored here for the first time.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 116 mutants, so all of them ran. The test set was batch 516's: test_spark_map and test_spark_map_mutation. There are no newer mutation, rescore or uncapped files for it on `main`. They first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 21 survivors with `--only`, with the new file added.

The new tests use a Kernel, as the module's other tests do, and for the grouping keys a stand-in GroupedData over a real DataFrame, so a grouping can hold a plain name and its names and expressions can differ in length. Before the "after" run, they passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_map.py` | test_spark_map, test_spark_map_mutation (+ test_spark_map_mutation_b) | 116 of 116 (113 + 3) | 95 / 21 | **81.9%** | 93/113 → 103/113 | 2/3 → 3/3 | 106 / 10 | **91.4%** | 10 equivalent |

No bugs were found. The score stays below 95% because each of the 10 mutants left is equivalent.

### What the survivors were, and the tests that now kill them

- **spark_map.py**:
  - A grouping by a plain column name uses that column, with the quotes around the name taken off (line 219, `_key_name`'s result dropped).
  - A grouping that is neither a column nor an expression is refused by name, without the name DuckDB gave the relation (line 156, the `raise` removed; line 215, `_shown`'s result dropped).
  - A name with no expression of its own, past the end of the expressions, is refused, not read past the end (line 154, `i < len(exprs)` to `<=`).
  - An expression after a column name keeps its place: a plain name takes a place (None) in the expressions (line 255, the `is not None` test negated or swapped).
  - A DataFrame that already has a `__kf_group_key_0` column, grouped by an expression, keeps that column, and the hidden key gets another name (line 161).
  - cogroup keeps a null key and calls the function in key order (line 136, `dropna=False` and `sort=True` changed).
  - cogroup with a function whose signature can't be read gives it only the two frames (line 189).
  - cogroup refuses a function that returns something other than a pandas DataFrame, by name (line 196, the `raise` removed).
  - → `test_spark_map_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_map.py` | 62, 73 | `barrier=False` to `True` | Equivalent, as batches 40, 236 and 516 said: `barrier` is accepted for Spark's signature and not used on one PC. |
| `spark_map.py` | 70, 127, 200 | `ignore_index=True` to `False` | Equivalent, as batches 40, 236 and 516 said of the first two (their lines 70 and 132): the joined frame's index isn't used. Line 200, cogroup's, is new and the same. |
| `spark_map.py` | 90, 91 | `zip(..., strict=True)` to `strict=False` | Equivalent, as batches 40, 236 and 516 said: a batch's columns have the same length. |
| `spark_map.py` | 118 | the early return for an empty frame dropped | Equivalent, as batches 40, 236 and 516 said (their line 124): an empty frame has no groups, so the same empty result comes back. |
| `spark_map.py` | 192, 193 | `left.iloc[0:0]` to `left.iloc[1:0]` (and the same for the right side) | Equivalent: both slices are empty frames with the side's columns. (The other change, to `iloc[0:1]`, is killed.) |
