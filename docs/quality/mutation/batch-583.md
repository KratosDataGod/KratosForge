# Mutation testing, batch 583

A re-score of `engines_service.py`, the engine picker behind a notebook: connections and Settings > Connections, the confirm and risk check a remote engine asks for, switching engines, Databricks runs, billing, sync pairs and bundles, and now Snowflake sign-in, the Snowflake SQL warehouse and its query credits. It was last scored in batch 185 at **91.3%** before and **99.2%** after (kinds all, all 391 mutants, uncapped), with 3 equivalent mutants, after batch 15 (86.7%, a sample of 150). Since batch 185's `main` (ad1ac4cf8, 2026-11-18), five commits changed it: #3113 (Snowflake key-pair and PAT sign-in), #3172 (the read-only Snowflake SQL warehouse engine), #3319 (governance errors name the setting), #3371 (the Snowpark check) and #3376 (one workload compared across Fabric, Databricks and Snowflake, with `snowflake_query_credits`). The module grew from 391 to 434 mutants. It still has no `<` or `>` comparison, so no boundary mutants.

The run was at `main` 26c78c04d (2026-11-29), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The module has 434 mutants, so a sample of 150 was run. A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 185's: test_databricks_billing, test_databricks_bundles_service, test_databricks_runs_service, test_databricks_sync_service, test_engine_connections_settings, test_engines_service, test_engines_service_edges, test_engines_service_mutation, test_fabric_spark and test_engines_service_uncapped. None of them reads `docs/`, `examples/` or `app/`. Ten mutants survived, all but one in `snowflake_query_credits`, which is tested in other files. Those files were then run on the 10 (in brackets in the table): test_snowflake_query_credits, test_compare_service and test_fail_closed_actions. They killed 6. New tests were written for 3 of the other 4; the last is equivalent.

The new tests pass on DuckDB 1.5.6 and 2.0.0, in a copy of `sidecar/` on its own, and against the module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines_service.py` | the 10 files of batch 185 (+ test_snowflake_query_credits, test_compare_service, test_fail_closed_actions, test_engines_service_mutation_b) | 150 of 434 (150 + 0) | 140 / 10 | **93.3%** | 140/150 → 149/150 | none | 149 / 1 | **99.3%** | 1 equivalent |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **engines_service.py** (`snowflake_query_credits`, new since batch 185):
  - The days default to 30 and nothing runs without a confirm; the connection must be a Snowflake one; an odd warehouse name is refused. These were killed by test_snowflake_query_credits.
  - With no warehouse given and none on the connection, it asks for one by name ("Pick a Snowflake warehouse to read query history with."), and nothing runs.
  - A confirmed read is authorized by the signed-in user. With no signer, a signer that has no user, or one that can't say who is signed in, it is "this PC's user".
  - → `test_engines_service_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `engines_service.py` | 769 | `current is not None and current != engine` to `or` | Equivalent, as batch 185 said (line 686 then): the new cases are a notebook with no engine yet, or the same engine again. For both, `transition` answers `needed: False`, so no `SwitchNeeded` is raised either way. |

Batch 185's other two equivalent mutants (`_MAGIC.sub(..., count=1)`, lines 80 and 633 then) weren't in this sample.

**Main changed after this run (2026-12-03):** #3605, #3543, #3537, #3471 changed `engines_service.py` after the run. The score above is for the module at the run's `main`, as named on this page, and it was not run again on the new module. The new tests pass unchanged on today's main.
