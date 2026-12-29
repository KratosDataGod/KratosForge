# Mutation testing, batch 568

A re-score of `validate_service.py`, the Validate notebook service: starting, cancelling and listing validations, the clean run and its summary, and the saved report. It was last scored in batch 88 at **98.7%** (kinds all, 150 of 156 mutants, 1 of them a boundary mutant), with 2 equivalent mutants. Since batch 88's `main` e80b1a87c, two commits changed it: 266bade15 (product data check) and a0489aa2c (local files stay out of OneDrive). It still has 156 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 156 mutants, so a sample of 150 was run. The test set was batch 88's: test_validate, test_validate_service_edges, test_regex_anchors, test_integrations_services_edges and test_validate_service_mutation. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/` (test_regex_anchors reads only `fabric_desktop/`, and the `app` folder test_validate names is made under the test's temporary folder), so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `validate_service.py` | test_validate, test_validate_service_edges, test_regex_anchors, test_integrations_services_edges, test_validate_service_mutation | 150 of 156 (149 + 1) | 148 / 2 | **98.7%** | 147/149, no change needed | 1/1, no change needed | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Only the two mutants batch 88 explained as equivalent survived, so no new tests were needed.

### Left

| Module | Line | Mutant | Why |
| --- | --- | --- | --- |
| `validate_service.py` | 64 | `sort_keys=True` to `False` in the clean kernel's lakehouse key | Equivalent, as batch 88 said: the key is compared only with the one made the same way from the same context, so both sort or neither does. |
| `validate_service.py` | 187 | `id[9:24]` to `id[9:25]` in the report's file name | Equivalent, as batch 88 said: the extra character is the `-` before the id's hex part, and the name's trailing `-` is stripped. |
