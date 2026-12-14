# Mutation testing, batch 793

A targeted re-score of `sql.py` and `spark_aggregates.py`, aimed at the code merged this week. This batch takes the mutants on the lines that these commits last changed:
- `sql.py`, the Spark and Databricks SQL rewrites for DuckDB:
  - 814d0d7075 (#3930, WR-378): a subscript of concat answers as Spark, and the smallest BIGINT index stops by name.
  - a54921312d (#3925, WR-377): element_at out of range stops under Databricks ANSI.
  - a61c772245 (#3918, WR-924): IGNORE NULLS keeps Spark's decimal type and stops on ANSI division by zero. The value goes back in as its node, not as text read again.
  - 2cf8d1c6a2 (#3910, WR-373): element_at keeps the rewrites inside its index.
  - ddee66e992 (#3896, WR-372): size of NULL is NULL in Databricks SQL.
- `spark_aggregates.py`: a4043b07c2 (#3915, WR-923): count_if and regr_count give 0 where no row counts, as in Spark (`_counted`).

The modules' earlier pages are `sql.py`'s batches 7, 9, 157, 176, 531 and 794, and `spark_aggregates.py`'s batches 113, 176, 796, 800, 802, 814 and 816. None of them ran these lines, which came later. Batches 790 and 792 took the same week's `spark_complex.py` lines, and batch 791 takes this week's later ones.

Lane B's open branch (`claude/project-thread-0549ny-mut824`, not yet on `main`) also takes this week's `sql.py` lines in its batch 828 (#3910, #3918, #3925 and #3930), in parallel. The numbers here are this run's only. `spark_aggregates.py`'s WR-923 lines are in no lane B batch.

The run was at `main` 814d0d7075 (2026-12-13), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every targeted mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only` (found with `git blame` at HEAD), so no sample was drawn: 14 of `sql.py`'s 2,277 mutants (34 lines) and 4 of `spark_aggregates.py`'s 326 (15 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test sets:
- `sql.py`: the files that came with these commits: test_spark_concat_subscript and test_spark_element_at_bounds (#3930, #3925), test_ignore_nulls_value_types (#3918), test_spark_element_at_key_rewrites (#3910), test_databricks_size_of_null and test_databricks_map_size_explode (#3896), and test_spark_query_corpus. test_sql_uncapped is added too, for the rest of `sql.py`'s rewrites. No test was deselected.
- `spark_aggregates.py`: batch 816's (test_spark_aggregates, test_spark_dataframe_decimals, test_spark_dataframe_interval_median, test_spark_interval_percentiles, test_spark_percentile_distinct, test_spark_percentile_range), with test_spark_query_corpus (#3915). One test was deselected: `test_spark_aggregates.py::test_docs_list_what_still_differs` reads `docs/`, as in earlier batches.

Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The "after" run reran the survivor with `--only`, with the new file added.

The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. It was also run against its mutant by hand, and failed.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sql.py` | the 7 files above, test_sql_uncapped | 14 of 2,277, targeted (14 + 0) | 11 / 3 | **78.6%** | 11/14 → 11/14 | none | 11 / 3 | **78.6%** | 3 equivalent |
| `spark_aggregates.py` | batch 816's 6 files, test_spark_query_corpus (+ test_spark_aggregates_mutation_e) | 4 of 326, targeted (4 + 0) | 3 / 1 | **75.0%** | 3/4 → 4/4 | none | 4 / 0 | **100%** | none |

`sql.py` stays at 78.6% because its 3 survivors are equivalent. They are the same choice on one line, so on a sample this small that line weighs a lot.

## Bugs found

- **WR-930: count_if first in a COALESCE the user wrote counts NULL, not 0.** `_counted` leaves a count alone when it is the first argument of a COALESCE, because F.count_if writes `coalesce(count_if(x), 0)` itself. A COALESCE the user wrote looks the same. So `SELECT coalesce(count_if(x > 5), 7) FROM t WHERE false`, on a Spark SQL or Databricks SQL cell, gives 7 where Spark gives 0. regr_count in the same place already gives 0. A count later in a COALESCE, as in `coalesce(NULL, count_if(...))`, is counted right; the new test checks that. The mutation ledger gave the bug its id, and Local engine has a test for it, to land with the fix. It isn't pinned here.

### What the survivor was, and the test that now kills it

- `spark_aggregates.py` line 58, `parent.this is outer` to `is not`: no test put a count inside a COALESCE that this engine didn't write. With the mutant, a count that is a later argument of the user's COALESCE is left alone, and `coalesce(NULL, count_if(x > 5))` over no counted rows gives NULL. The new test checks it gives 0, with and without rows, for count_if and regr_count, on both cell kinds.
  - → `test_spark_aggregates_mutation_e.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql.py` | 3043 | `agg.this if n == 0 else agg.this.copy()` negated | Equivalent: the IGNORE NULLS rewrite writes the placeholder for the value once (in a window) or twice (`FILTER (WHERE ... IS NOT NULL)`), so there are at most two places. The original puts the value's own node in the first and a copy in the second, and the mutant does it the other way round. Each place still holds its own node, the SQL written is the same, and the old aggregate, the only other holder of the node, is replaced right after. |
| `sql.py` | 3043 | `n == 0` to `n != 0` | Equivalent, for the same reason. |
| `sql.py` | 3043 | `n == 0` to `n == 1` | Equivalent, for the same reason: with two places, `n == 1` is the same as `n != 0`. |
