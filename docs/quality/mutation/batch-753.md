# Mutation testing, batch 753

A re-score of `spark_text_compare.py` on today's `main`. It writes Spark's comparisons of text with a number for Spark SQL and the DataFrame API on this PC, and, since #3584, a decimal joined by `concat` or `||` as Spark writes it as text. It was last scored in batch 325 at **92.7%** (kinds all, uncapped: all 206 mutants), with 14 equivalent and 1 not reached. Since batch 325's `main` (ea988e99e, 2026-11-20), four commits changed it:
- #3387 gives the DataFrame API's `eqNullSafe` (`<=>`) of text with a number Spark's answer. That is the bug batch 325 pinned with a strict xfail, and the xfail is gone from `main`.
- #3584 (WR-161) adds `spark_concat_decimals`.
- #3600 (WR-165) reads a DataFrame's `Column.cast("string")` back from DuckDB's text, so arrays, maps and structs are cast as Spark writes them.
- #3603 (WR-166) leaves a column with a dollar-quoted string as it is.

The module grew from 206 to 336 mutants.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. Batch 325 ran every mutant; this run samples 150 of 336, as the brief for this round asks. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test set was batch 325's (test_spark_text_comparisons and test_spark_text_compare_mutation), the module's other mutation and coverage files on `main` (test_spark_text_compare_mutation3, test_spark_text_compare_cov6, test_spark_text_compare_cov9), and the files the four commits above added for the module (test_spark_complex_text, test_spark_concat_decimals). Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the 15 survivors with `--only`, with the new test file added.

Before the "after" run, the new tests passed in a copy of `sidecar/` on its own and against the module as `ast.unparse` writes it. They also pass on DuckDB 2.0.0.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_text_compare.py` | the 7 files above (+ test_spark_text_compare_mutation_b) | 150 of 336 (149 + 1) | 135 / 15 | **90.0%** | 134/149 → 142/149 | 1/1 → 1/1 | 143 / 7 | **95.3%** | 7 equivalent |

No bugs were found. Most survivors were in the DataFrame API's code that #3600 added.

### What the survivors were, and the tests that now kill them

- **spark_text_compare.py**:
  - When one of several DataFrame columns can't be read, the others are still fixed, and the one that can't be read gives None.
  - The head of a cast inside a comment, with no closing bracket, doesn't stop the fix of the column it is in.
  - A cast to string alone, or another call of one argument (`upper(s)`), is no change.
  - A cast written as DuckDB 1.5 writes it back and one written as DuckDB 2 writes it, in one column beside a decimal concat, both run.
  - An `E'...'` string is found after a bracket, a comma or a space, and not after a letter or `_` (`se'a'` is a name and a string).
  - When the decimals of a `concat` can't be typed, the same statement comes back, with no marks left on it.
  - → `test_spark_text_compare_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_text_compare.py` | 138 | `query … or unnest …` to `and` | Equivalent, as batch 325 said (its line 137): an IN over a query or UNNEST has no listed values, so its sides are only `this` either way. |
| `spark_text_compare.py` | 156 (2) | `quote_identifiers=False` or `identify=False` to `True` | Equivalent, as batch 325 said (its line 155): they only change how the typed copy writes names; the types read back are the same. |
| `spark_text_compare.py` | 293 | `zip(..., strict=True)` to `strict=False` in IN | Equivalent, as batch 325 said (its line 292): the lists are built from each other and are always the same length. |
| `spark_text_compare.py` | 370 | `value_end < 0` or `call_end < 0` to `< 1` | Equivalent: both ends are found after the cast's head, so neither can be 0. |
| `spark_text_compare.py` | 429 | the frame's alias `quoted=True` to `False` | Equivalent: the typing uses Spark's dialect, where names match without regard to case, quoted or not, and the alias is a name in the tree, never read back as text. Checked by hand with `"DF".s`, `DF.s` and `"My Frame".s`. |
| `spark_text_compare.py` | 443 | `normalize=False` to `True` | Equivalent, as batch 325 said (its line 319): the frame's column names are lowercased just before, so normalizing them changes nothing. |
