# Mutation testing, batch 696

A re-score of `incident_desk.py`, the incident desk: the board's counts, the bell's For you list, reported incidents, who an incident reaches and telling them, and the incident history and measures kept in the central lakehouse. Batch 109 ran all of its 149 mutants (75.2% before, **97.3%** after, 4 equivalent), and batch 255 ran all of them again with more test files (97.3% before, **98.0%** after, 3 equivalent). Since batch 255's `main` (ddc89182d, 2026-11-20), one commit changed it: b63404899 (#3319, WR-414: the message when the organization has turned off the central lakehouse names the setting and what IT can do). The module grew from 149 to 150 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 150 mutants, so all were run (149 point, 1 boundary). The test set was batch 255's (test_incident_desk, test_incident_desk_mutation, test_alert_to_incident_e2e, test_incident_partial_work, test_incident_service_mutation, test_mesh_home, test_incident_history_mutation, test_incident_impact_mutation, test_incident_sla_mutation) and its test_incident_desk_uncapped. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out. As in batch 255, test_rpc_surface and test_central_roles were left out to keep each mutant's run short.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `incident_desk.py` | the 10 files above | 150 of 150 (149 + 1) | 147 / 3 | **98.0%** | 146/149 → 146/149 | 1/1 → 1/1 | 147 / 3 | **98.0%** | 3 equivalent |

No bugs were found, and no new tests were needed.

### What the survivors were, and the tests that now kill them

None: the three survivors are the equivalent mutants batches 109 and 255 found.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `incident_desk.py` | 95 | the bell's rank for any other SLA state from 2 to 3 | Equivalent, as batches 109 and 255 said: every ranked state is 0 or 1, so 2 and 3 sort the same. |
| `incident_desk.py` | 237 | the history's rank for `resolved` from 2 to 3 | Equivalent, as batches 109 and 255 said: it is still the highest, so the same row wins. |
| `incident_desk.py` | 258 | the measures' history limit from 5,000 to 5,001 | Equivalent, as batches 109 and 255 said: the history itself shows at most 5,000 (`min(int(limit), 5000)`). |
