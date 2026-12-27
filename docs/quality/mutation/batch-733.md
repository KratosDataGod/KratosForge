# Mutation testing, batch 733

A re-score of `central/governance_service.py`, what the Governance page calls on this PC: policies and their versions, drafts, status, assignment and resolution, a project's `governance.toml`, and the policy exceptions, including which are about to end, whom they concern and the one Teams notice per organization for them. It was scored twice on the same day, by two lanes. Batch 371 scored it at **70.1%** before and **97.7%** after (87 of 87, `--kinds all`), with two equivalent mutants left. Batch 379 ran every mutant (uncapped) and scored it at **69.0%** before and **96.6%** after, with three left as equivalent. Since batch 371's `main` (ea988e99, 2026-11-23) and batch 379's (293fb38daa, 2026-11-23), git shows no commit on it. It still has 87 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 87 mutants, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set is every file either earlier page used, whole: test_governance, test_audit, test_checks_service_cov2, test_governance_notices and test_best_practice_checkers (batch 379), test_best_practice_checks, test_central_roles, test_approvals_guard and test_policy_package (batch 371), test_requests_core_four (both; batch 379 ran 14 of its tests, this run all of them), and both pages' new files, test_central_governance_service_mutation (batch 371) and test_governance_service_mutation (batch 379). It runs in about 22 seconds. None of these files reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `central/governance_service.py` | test_governance, test_audit, test_checks_service_cov2, test_governance_notices, test_best_practice_checkers, test_requests_core_four, test_best_practice_checks, test_central_roles, test_approvals_guard, test_policy_package, test_central_governance_service_mutation, test_governance_service_mutation | 87 of 87 (86 + 1) | 85 / 2 | **97.7%** | 84/86 → no change needed | 1/1 → no change needed | 85 / 2 | **97.7%** | 2 equivalent |

No bugs were found. No new tests were needed: both survivors are mutants both earlier pages already left as equivalent.

Batch 379 also left mutant 84 (line 94, the exception's end date cut to 11 characters instead of 10) as equivalent, because the platform always returns `until` as a 10-character date. That no longer holds for the test set: batch 371's test_central_governance_service_mutation, which batch 379 didn't run, gives an `until` with a time after the date (`2026-11-25T23:59:00Z`), and the mutant then reads `2026-11-25T` and fails. It is killed in this run.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `central/governance_service.py` | 217 | `return []` to a bare `return` in `_claim_warnings` when the Teams routes can't be read | Equivalent, as batches 371 and 379 said: its only caller tests the result for truth (`if events:`), and None and `[]` are both false. |
| `central/governance_service.py` | 230 | `return []` to a bare `return` in `_claim_warnings` when the platform can't claim | Equivalent, as batches 371 and 379 said, for the same reason. |
