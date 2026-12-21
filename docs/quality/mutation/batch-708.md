# Mutation testing, batch 708

A re-score of `workloads/incidents.py`, the incident log of an environment: one record per problem in its control area, opened, seen again, recovered, escalated, handled by hand and reported, and changed only with conditional writes. Batch 95 sampled 150 of its 229 mutants (78.0% before, **98.0%** after, 3 equivalent), and batch 253 ran all 229 (95.2% before, **98.7%** after, 3 equivalent). Since batch 253's `main` (ddc89182d, 2026-11-20), one commit changed it: 262fddfe0 (#3259, a stored time with no zone is UTC everywhere, as the SLA code reads it). The module grew from 229 to 231 mutants. No open fix on `main` touches it.

The run was at `main` 7b3a5e67a (2026-12-05), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 231 mutants, so a sample of 150 was run (146 point, 4 boundary). The test set was batch 253's (test_incidents, test_incidents_mutation, test_incident_desk, test_incident_desk_mutation, test_incident_failures, test_incident_partial_work, test_alert_to_incident_e2e, test_agent_clock_and_folder, test_product_promises, test_workload_store_faults, test_incident_service_mutation, test_incident_service_paths) and its test_incidents_uncapped. They first passed once on the unmutated copy. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

The new test passes on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it. The "after" run reran the 4 survivors with `--only`, with the new file added.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `workloads/incidents.py` | the 13 files above (+ test_workloads_incidents_mutation_b) | 150 of 231 (146 + 4) | 146 / 4 | **97.3%** | 143/146 → 145/146 | 3/4 → 3/4 | 148 / 2 | **98.7%** | 2 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

Both are in the line #3259 added to `_epoch`. The tests that came with it read times with no zone and times in UTC, where keeping a zone and putting UTC on it give the same answer.

- **workloads/incidents.py**:
  - A stored time with a zone other than UTC (`+02:00`, `-05:00`) keeps it; only a time with no zone is read as UTC. A time that can't be read is 0.
  - → `test_workloads_incidents_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `workloads/incidents.py` | 107 | `occurrences or 1` to `or 0` for the P1 rule | Equivalent, as batches 95 and 253 said (their line 105): a missing or zero count gives 1 or 0, both below 3, so the priority is P2 either way. |
| `workloads/incidents.py` | 118 | `len(events) > KEEP_EVENTS` to `>=` | Equivalent, as batches 95 and 253 said (their line 116): at exactly the limit, the slice removed is `events[1:1]`, which is empty. |
