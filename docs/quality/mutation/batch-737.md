# Mutation testing, batch 737

A re-score of `spark_coverage.py`, the Spark function coverage list: how a collected value is made comparable (`canonical`, `rows_value`), how an example's status is decided (`check`: runs, differs, refused, fails, not checked), the list itself (`coverage`) and the page it writes (`markdown`, docs/spark-functions.md). It was last scored in batch 382 at **43.5%** before and **97.6%** after (`--kinds all`, every mutant, 85 of 85, 2 left, both equivalent). Lane B scored it at the same time in batch 365, at **57.6%** before and **97.6%** after, with other tests. Since batch 382's `main` (9c7201ae45, 2026-11-24), one commit changed it: e19d5e2db8 (#3556, aes_encrypt, aes_decrypt, try_aes_decrypt, zstd and vector_sum/vector_avg run as in Databricks), which adds a note for `aes_encrypt` to the table of functions whose value can't be compared. That moved the code below it down two lines. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (`--cap 150 --seed 7 --kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 85 mutants, fewer than 150, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set joins both earlier pages' sets with the mutation files on `main`: test_spark_coverage, test_spark_unchecked_functions, test_spark_integer_values, test_spark_functions_values, test_spark_date_values, test_spark_math_values and test_spark_json_values (batch 382); test_spark_api_coverage and test_databricks_coverage (batch 365); and test_spark_coverage_mutation (batch 365), test_spark_coverage_mutation_a (batch 382) and test_spark_coverage_cov4. Tests that read `docs/`, which the tool's copy of `sidecar/` doesn't have, were left out with `--deselect`, as in both earlier batches: the three docs tests of each of test_spark_coverage, test_spark_api_coverage and test_databricks_coverage (`test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date`, `test_the_docs_link_the_list`), test_spark_api_coverage's `test_the_readme_counts_match_spark_api_coverage`, and the Spark 3.5 value check of each value file. Three more read docs/sql-compatibility.md through `check_still_needed` in tests/spark_values.py and were left out too: `test_each_refusal_of_functions_is_still_needed_and_listed`, `test_each_refusal_of_dates_is_still_needed_and_listed` and `test_each_refusal_of_json_is_still_needed_and_listed`. That can only lower the "before" score. The set runs in about 70 seconds, so the 85 mutants took about 64 minutes in one run.

The kills don't end in a streak of near-identical times. Three kills chosen by hand (mutants 6, 40 and 63) were run again with only the two mutation files, and each was killed by them.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `spark_coverage.py` | test_spark_coverage, test_spark_unchecked_functions, test_spark_integer_values, test_spark_functions_values, test_spark_date_values, test_spark_math_values, test_spark_json_values, test_spark_api_coverage, test_databricks_coverage, test_spark_coverage_mutation, test_spark_coverage_mutation_a, test_spark_coverage_cov4 (18 deselected) | 85 of 85 (84 + 1) | 83 / 2 | **97.6%** | 83/84 → 83/84 | 0/1 → 0/1 | 83 / 2 | **97.6%** | 2 equivalent |

No new tests were needed: today's run kills every mutant but the two that batches 365 and 382 already explained as equivalent, so the "after" figure is the "before" one.

No bugs were found.

### What the survivors were, and the tests that now kill them

- **spark_coverage.py**: the same two mutants batches 365 and 382 left, now on line 84 (line 82 before #3556). The mutation files of both batches kill everything else. No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `spark_coverage.py` | 84 | `value > 0` to `value > 1` for an infinite float | Equivalent, as batch 382 said: the line is reached only for an infinity, which is above 1 or below 0. |
| `spark_coverage.py` | 84 | `value > 0` to `value >= 0` (boundary) | Equivalent, as batch 365 said: zero is not an infinity. |

Every reason the earlier batches gave still holds.
