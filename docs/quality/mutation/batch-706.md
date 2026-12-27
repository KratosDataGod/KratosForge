# Mutation testing, batch 706

A re-score of `workloads/sla.py`, the SLA targets for incidents: the targets from the policy or the defaults, and where an incident stands against them. It was first scored in batch 138 at **75.7%** before and **98.6%** after (all 70 mutants, `--kinds all`), and last in batch 259 at **98.6%** (all 70, `--kinds all`), with one equivalent mutant left. Since batch 259's `main` (ddc89182d, 2026-11-20), one commit changed it: 4f02a00776 (#3244, a stored time with no zone is read as UTC, so it no longer breaks the board). It grew from 70 to 74 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 74 mutants, so all were run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 259's (test_incident_sla_mutation, test_incident_history_mutation, test_incident_desk), with test_workload_sla_errors added: #3244 brought it, and it tests the SLA error paths. None of these files reads `docs/`, `examples/` or `app/`, so nothing was left out.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `workloads/sla.py` | test_incident_sla_mutation, test_incident_history_mutation, test_incident_desk, test_workload_sla_errors | 74 of 74 (69 + 5) | 73 / 1 | **98.6%** | 69/69 → no change needed | 4/5 → no change needed | 73 / 1 | **98.6%** | 1 equivalent |

No bugs were found. No new tests were needed: the one survivor is the equivalent mutant batches 138 and 259 left. The new mutants on the line #3244 added (a time with no zone read as UTC) were all killed.

### What the survivors were, and the tests that now kill them

No new tests needed.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `workloads/sla.py` | 51 | `0 < value` to `0 <= value` | Equivalent, as batches 138 and 259 said: a value of 0 is taken as "no target" just before, so it never reaches this check. |
