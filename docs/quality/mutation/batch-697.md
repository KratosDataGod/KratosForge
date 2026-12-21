# Mutation testing, batch 697

A re-score of `incident_service.py`, incidents in the app: reading, evaluating and handling an environment's incidents, the agents and queue pages, and product status for the catalog. It was last scored in batch 254 at **98.0%** before and **99.0%** after (all 100 mutants, `--kinds all`), with one equivalent mutant left. Batch 109 scored it first, at **76.0%** before and **99.0%** after. No commit has changed it since batch 254's `main` (ddc89182d, 2026-11-20), and no open fix on `main` touches it. It still has 100 mutants (all point, no boundary).

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 100 mutants, under the cap, so all of them ran. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy. Two of the fastest kills were run again by hand in a fresh copy, and each failed on a real assertion.

The test set was batch 254's, including test_incident_service_uncapped, with test_incident_service_errors added: it is on `main` since #3244 and tests the incident watch and SLA error paths. None of these files reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `incident_service.py` | test_incident_service_mutation, test_incident_service_paths, test_incident_partial_work, test_alert_to_incident_e2e, test_notice_locked_outbox, test_incidents, test_incident_desk, test_agent_fleet, test_agent_status_mutation, test_agent_takeover, test_product_status, test_run_as, test_shortcut_fixes, test_workload_queue, test_incident_service_uncapped, test_incident_service_errors | 100 of 100 (100 + 0) | 99 / 1 | **99.0%** | 99/100 → no change needed | none | 99 / 1 | **99.0%** | 1 equivalent |

No bugs were found. No new tests were needed: the one survivor is the mutant batch 254 already left as equivalent.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `incident_service.py` | 214 | `outbox is not None and post is not None` to `or` | Equivalent, as batch 254 said: both are set when `notify` is true and both are `None` when it isn't, and `_notice_post` never returns `None`. |
