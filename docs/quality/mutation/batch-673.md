# Mutation testing, batch 673

A re-score of `spark_api_coverage.py`, the PySpark DataFrame API list: one example run as a notebook cell, a method's status and note, rows compared in any order, and the docs page. It was last scored in batch 111 at **99.0%** (`--kinds all`, 100 of 100: 97 point and 3 boundary, 41.0% before its new tests, 1 left as equivalent). Batch 10 had covered it only through `spark_api.py`'s set. Since batch 111's `main` (5865db954, 2026-11-18), two commits changed it: b4f02fde1e (every DataFrame method checked, 24 "Not checked" to 0, and cogroup runs, #3451) and ce483c2512 (explain prints Spark's plan headings for each mode, and each method that differs records why, WR-153, #3559). It now has 146 mutants. No open fix touches it.

The run was at `main` aa25ca38e (2026-12-03), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder (`-p tests._fresh_tmp_m263`). The module has 146 mutants, fewer than 150, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 111's: test_spark_api_coverage, test_spark_api_fails_cleared and test_spark_api_coverage_mutation. As in batch 111, four tests in `test_spark_api_coverage.py` were left out with `--deselect`, because three read `docs/` and one reads the repository's `README.md`: `test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date`, `test_the_docs_link_the_list` and `test_the_readme_counts_match_spark_api_coverage`. The kills don't come in a late streak of near-identical times. Mutants 142, 96 and 119, applied to a copy of `sidecar/` and run without `-x`, each failed a real test.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" figure is from a run of the 7 survivors (`--only`) with every file above and the new one.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_api_coverage.py` | test_spark_api_coverage (4 tests deselected), test_spark_api_fails_cleared, test_spark_api_coverage_mutation (+ test_spark_api_coverage_mutation_b) | 146 of 146 (143 + 3) | 139 / 7 | **95.2%** | 136/143 → 138/143 | 3/3 → 3/3 | 141 / 5 | **96.6%** | 5 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_api_coverage.py**:
  - A method with no examples is "not checked", with no note, and so is one whose Spark results vary or stop. Nothing runs on the kernel then.
  - → `test_spark_api_coverage_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_api_coverage.py` | 473 | `return False` to `None` for source Python can't read | Equivalent, as batch 111 said (its line 144): its only caller reads it as a condition, and `None` and `False` are both false. |
| `spark_api_coverage.py` | 237 | `dropDuplicatesWithinWatermark`'s expected count `1` to `0` | Equivalent on this PC: the example's `withWatermark` step before it is refused by name, so the expected value is never compared. Checked with a real kernel: the method is "refused". |
| `spark_api_coverage.py` | 345 (×2) | `applyInPandasWithState`'s expected rows (`1` to `0`, `2` to `3`) | Equivalent on this PC: `applyInPandasWithState` is refused by name before the step that reads the rows, so the method is "refused" either way. |
| `spark_api_coverage.py` | 357 | `DataFrameWriter.jdbc`'s expected count `2` to `3` | Equivalent on this PC: JDBC is refused by name ("JDBC runs in Fabric"), so the count is never compared. |
