# Mutation testing, batch 751

A re-score of `central/udf.py`, the UDF_Platform function app and the definition files it is uploaded as. It was last scored in batch 518 at **92.7%** (kinds all; the module has no boundary mutants), and before that in batches 17 and 245, each at **92.7%**, with 3 equivalent mutants. Batch 170 found nothing to re-score. The module hasn't changed on `main` since batch 518, and no open fix touches it.

The run was at `main` 6b421d441 (2026-12-06), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 41 mutants, so all of them ran. The test set was batch 518's: test_udf_parity, test_central_udf_mutation, test_central_udf_rescore, test_requests_core_four, test_platform_setup_steps, test_platform_retries, test_platform_refusals, test_platform, test_best_practice_checks, test_product_groups, test_trust_badges, test_shared_keys and test_governance. There are no newer mutation, rescore or uncapped files for it on `main`. The files first passed once on the unmutated copy, and none of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `central/udf.py` | the 13 files above | 41 of 41 (41 + 0) | 38 / 3 | **92.7%** | 38/41 → 38/41 | none | 38 / 3 | **92.7%** | 3 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

No new tests needed: each survivor is one that batches 17, 245 and 518 found equivalent.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `central/udf.py` | 1018, 1019 | `indent=2` to `3` in the definition's JSON | Equivalent, as batches 17, 245 and 518 said: the JSON reads back the same, and nothing compares the text. |
| `central/udf.py` | 925 | `"-" * 60` to `61` in a separator comment | Equivalent, as batches 17, 245 and 518 said: the line is a comment in the generated code. |
