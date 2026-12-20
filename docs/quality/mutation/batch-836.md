# Mutation testing, batch 836

A targeted batch: it mutates only the lines that two Databricks and Spark SQL commits last changed on `main`. #4016 (WR-982, commit 6c78447) added `ansi_float_widening` to `databricks_builtins_sql.py`: Databricks SQL (ANSI on) widens a FLOAT next to a whole number, a decimal or text in `+`, `-`, `*`, `/`, `%`, pmod, greatest and least to a DOUBLE, so `CAST(0.1 AS FLOAT) * 3` is 0.30000000447034836, not 0.3. It finds the FLOAT side from a copy of the statement typed against the session's tables. #4017 (WR-983, commit c31b8fb) runs the same pass for Spark SQL (ANSI off), where a FLOAT stays a FLOAT beside a whole number, and adds `/` (always a DOUBLE), comparisons (`=`, `<`, IN, BETWEEN and the rest) and branches (coalesce, if, CASE, array()). Both commits also call the pass from `engines/local_sql.py`, one for each dialect.

The modules were last scored as:
- `databricks_builtins_sql.py`: batch 796 at **66.7%** (targeted, 4 of 6), with 2 equivalent mutants on other lines. Before that, batch 577 at **78.0%** before and **96.0%** after (kinds all, 150 of 937).
- `engines/local_sql.py`: batch 796 at **100%** (targeted, 2 of 2), and batch 652 at **88.7%** before and **96.7%** after.

Later commits (#4019, WR-984, and #4020, WR-985) changed other lines of the same function; batch 838 scores those. This batch takes only the lines whose last change is #4016 or #4017.

The run was at `main` eebb71b (2026-12-19), with `sidecar/tools/mutate.py`, `--cap 100000 --seed 7 --kinds all` and `--only`, so the plan held every mutant and nothing was sampled. `--only` gave the mutants on the two commits' lines (found with `git blame` at HEAD): 91 of 1,572 in `databricks_builtins_sql.py` (130 lines) and 1 of 360 in `engines/local_sql.py` (6 lines). All 92 are point mutants. DuckDB was 1.5.6. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The 91 mutants were run as two `--only` sets, side by side.

The test set was the commits' own tests (test_databricks_float_widening_wr982, test_spark_float_widening_wr983), the later FLOAT tests that run the same function (test_spark_float_compares_wr984, test_spark_float_in_set_subquery_wr985), and four files of the same week that type FLOATs in arrays, lambdas and branches (test_databricks_ansi_common_type_wr979, test_spark_map_lambda_built_arrays_wr976, test_spark_lambda_array_set_types_wr978, test_spark_float_keys). None of them reads `docs/`, `examples/` or `app/`, so nothing was deselected. The set runs in about 105 seconds. test_spark_float_text was left out: it takes 90 seconds on its own. The "after" run reran the 20 survivors with `--only`, with the new file added.

The new tests pass on DuckDB 1.5.6 and 2.0.1, on sqlglot 30.23 and 30.27, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. Each fails on the mutants it was written for.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_builtins_sql.py` | the eight files above (+ test_databricks_builtins_sql_mutation_c) | 91 of 1,572, on the commits' lines (91 + 0) | 71 / 20 | **78.0%** | 71/91 → 83/91 | none | 83 / 8 | **91.2%** | 5 equivalent, 3 behind a bug |
| `engines/local_sql.py` | the same | 1 of 360, on the commits' lines (1 + 0) | 1 / 0 | **100%** | 1/1 → 1/1 | none | 1 / 0 | **100%** | none |

Two bugs were found; neither is fixed or pinned here.
- **An element of an array that a function returns is not widened.** Outside a lambda, sqlglot can't type `reverse(a)[0]`, `filter(a, ...)[0]`, `transform(a, ...)[0]`, `concat(a, a)[0]` or `array_sort(a)[0]`, and the pass asks spark_complex for the type only inside a lambda. So in Spark SQL `reverse(array(CAST(0.1 AS FLOAT)))[0] = 0.1` is true, where `array(CAST(0.1 AS FLOAT))[0] = 0.1` is false, as in Spark; and its `/ 2` is 0.05, not 0.05000000074505806. In Databricks SQL its `* 3` is 0.3, not 0.30000000447034836.
- **Databricks SQL's map() keeps a FLOAT beside a whole number.** The pass leaves out map()'s key and value arrays, so `map('a', CAST(0.1 AS FLOAT), 'b', 1)` is written `{a -> 0.1, b -> 1.0}`, where `array(CAST(0.1 AS FLOAT), 1)` is widened to `[0.10000000149011612, 1.0]`. Spark's ANSI coercion gives a whole number and a FLOAT the common type DOUBLE for a map's values and keys as for an array's, so the map should read `{a -> 0.10000000149011612, b -> 1.0}`. (That answer is from Spark's coercion rule; it was not run on PySpark.) Spark SQL keeps a FLOAT there, and its answer is right.

### What the survivors were, and the tests that now kill them

- **databricks_builtins_sql.py**:
  - pmod with two values is widened like `%`, in Databricks SQL beside a whole number and in both dialects beside a decimal. In a cell the pmod rewrite has made it a `%` before this pass runs, so no cell reaches the pass's own pmod branch; a direct call does (line 1875, `== "PMOD"` and `== 2` swapped and `2` to `3`; line 2021, the last `return` of `_float_parts` dropped).
  - pmod with three values, and any other unknown call with two values, is left alone (line 1875, `and` to `or`).
  - A widened value with no name keeps the name DuckDB gave it before, as a quoted alias: `f * 3` is still `(f * 3)`; a value that is not widened gets no alias. In a cell the session names columns by Spark's rules, so only a direct call shows it (line 1965, the condition negated, `and` to `or` and `!=` to `==`; line 1966, the alias's `quoted=True` to `False`).
  - `_guarded_type` keeps a CASE's own type when sqlglot knows it (line 1975, `or` to `and`, and `is not None` to `is None`), and reads past `ERROR(...)` only, not past another unknown call (line 1978, `and` to `or`).
  - → `test_databricks_builtins_sql_mutation_c.py`.
- **engines/local_sql.py**: nothing survived.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `databricks_builtins_sql.py` | 1874 | `n.expressions and n.args.get("query") is None` to `or` | Equivalent: an IN that has a list has no query, and an IN with a query has no list, so both forms agree. An IN with neither would have one part, and a FLOAT alone is never widened. |
| `databricks_builtins_sql.py` | 1902 | qualify's `quote_identifiers=False` to `True` | Equivalent: the typed copy is read only for its types, and qualify puts names in lower case before it quotes them. Mixed-case, spaced and reserved column names gave the same answers. |
| `databricks_builtins_sql.py` | 1902 | qualify's `identify=False` to `True` | Equivalent, for the same reason. |
| `databricks_builtins_sql.py` | 1964 | `zip(..., strict=True)` to `strict=False` | Equivalent: `_output_names_now` gives names only when there is one for each output. |
| `databricks_builtins_sql.py` | 1916 | `kind is None or ...` to `kind is not None or ...` | Equivalent: after annotate_types every part has a type, so the change only sends known types inside a lambda to spark_complex's `_value_type`, which starts from sqlglot's type and agrees with it there. Twelve lambda bodies of FLOATs, whole numbers, decimals and text gave the same answers in both dialects. |
| `databricks_builtins_sql.py` | 1916 | `(...) and part.find_ancestor(exp.Lambda)` to `or` | Behind the first bug: asking `_value_type` outside lambdas too gives Spark's answers for `reverse(a)[0]` and the rest. A test for it would pin the bug. |
| `databricks_builtins_sql.py` | 1871 | `not (If in a CASE) and not (Array in a map ...)` to `or` | Behind the second bug: it keeps map()'s arrays, and gives Databricks' answer for a FLOAT beside a whole number in a map. The If inside a CASE it also keeps has one value, which is never widened alone. |
| `databricks_builtins_sql.py` | 1872 | `parent is a map or the array is empty` to `and` | Behind the second bug, as above; an empty array has no values to widen. |

These are new lines, so no earlier batch's reason is reused or withdrawn.
