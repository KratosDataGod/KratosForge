# Mutation testing, batch 732

A re-score of `databricks_coverage.py`, the Databricks SQL function coverage list: values as DuckDB's types give them (`canonical`, `run`), the connection a Databricks SQL cell gets (`connect`), each function's status (`check`, the listed checks of `DATABRICKS_CHECKS`, `probe` with NULL arguments), the list (`coverage`) and the page it writes (`markdown`). It was last scored in batch 383 at **58.9%** before and **81.6%** after (141 of 141, kinds all, uncapped, 26 equivalent), and by lane B at the same time in batch 366 at **59.6%** before and **81.6%** after. Since batch 383's `main` (9c7201ae45, 2026-11-24), five commits changed it: 25b96ffbda (#3247, SQL text fuzzing), 8d4b5a629f (#3266, functions marked Differs fixed, refused by name, or kept with a recorded reason, `stays`), 3c8df397e6 (#3533, Databricks' session functions refused by name), e19d5e2db8 (#3556, AES, zstd and the vector aggregates run as in Databricks, with their listed checks) and acffd182cf (#3587, a Databricks path on a STRING column is a STRING, so `run` now passes each statement through `string_paths`). It grew from 141 to 144 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has fewer than 150 mutants, so all 144 were run. Its comparisons are all `==`, `!=` or `in`, so it has no boundary mutants. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. The kills don't end in a streak of near-identical times. Three kills (mutants 20, 60 and 81) were run again by hand in a fresh copy without `-x`: each failed real tests (10, 5 and 2). The "after" figure is a run of the 27 survivors again (`--only`) with the new file added.

The test set was batch 383's (test_spark_try_to_date, test_databricks_coverage_cov2, test_databricks_coverage) with both earlier mutation files (test_databricks_coverage_mutation from batch 366 and test_databricks_coverage_mutation_a from batch 383). As in batch 383, the three docs tests of test_databricks_coverage read `docs/` and were left out with `--deselect`: `test_what_the_docs_say_runs_still_runs`, `test_the_docs_page_is_up_to_date` and `test_the_docs_link_the_list`. The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `databricks_coverage.py` | test_spark_try_to_date, test_databricks_coverage_cov2, test_databricks_coverage (3 deselected), test_databricks_coverage_mutation, test_databricks_coverage_mutation_a (+ test_databricks_coverage_mutation_b) | 144 of 144 (144 + 0) | 117 / 27 | **81.3%** | 117/144 → 118/144 | none | 118 / 26 | **81.9%** | 26 equivalent |

No bugs were found.

The 26 left are the same 26 batch 383 left. The new mutant that survived is in a listed check #3556 added.

### What the survivors were, and the tests that now kill them

- **databricks_coverage.py**:
  - The listed checks #3556 added for functions that now run as in Databricks give Databricks' documented answer here: `aes_encrypt`, `try_zstd_decompress`, `vector_avg`, `vector_sum`, `zstd_compress` and `zstd_decompress`. Mutant 126 (line 131) made `zstd_decompress`'s listed value 11 repeats of "Apache Spark " instead of 10, which would show it as Differs on the coverage page.
  - → `test_databricks_coverage_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `databricks_coverage.py` | 169 | `spark_partition_id`'s listed value `0` to `1` (mutant 92) | Equivalent, as batch 383 said: this PC refuses it by name, so its value is never compared. |
| `databricks_coverage.py` | 171 | `sql_keywords`' listed `False` values to `True` (mutants 93, 94) | Equivalent, as batch 383 said: refused by name here. |
| `databricks_coverage.py` | 148, 149 | `input_file_block_length` and `input_file_block_start`'s listed `-1` to `0` (mutants 127, 128) | Equivalent, as batch 383 said: refused by name here. |
| `databricks_coverage.py` | 174, 175 | the 20 numbers of `uniform(10, 20, 0)`'s listed series (mutants 95 to 114) | Equivalent. Batch 383 said a seed gives another series here, so it differs either way. That no longer holds as stated: a seeded `uniform` is now refused by name (as `randstr` is), so its values are never compared. They are still equivalent. |
| `databricks_coverage.py` | 76 | `zip(..., strict=True)` to `strict=False` (mutant 137) | Equivalent, as batch 383 said: a relation's types always number its columns. |
