# Mutation testing, batch 563

A re-score of `engines/databricks_auth.py`, the access tokens for an Azure Databricks connection: CLI profiles, the Databricks CLI's own token, OAuth machine-to-machine, secret references, Windows Credential Manager, the refresh before expiry and the memory of refused tokens. It was last scored in batch 131 at **100%** (kinds all, 150 of 190 mutants, none left). Since batch 131's `main` (5865db95, 2026-11-18), one commit changed it: 9877fe65b (fuzzed readers refuse what crashed them by name, #3176). It still has 190 mutants. No open fix touches it.

The run was at `main` 42631cfc5 (2026-11-28), with `sidecar/tools/mutate.py` and the method of earlier batches (sample cap 150, seed 7, `--kinds all`), on DuckDB 1.5.6. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The module has 190 mutants, so a sample of 150 was run. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

The test set was batch 131's: test_databricks_auth_errors, test_databricks_auth_replies, test_databricks_credman, test_databricks_host, test_databricks_profile_host, test_credential_expiry, test_databricks_sql, test_credman_dpapi_calls, test_databricks_discovery, test_databricks_jobs, test_dbconnect_env, test_engines_service_edges and test_databricks_auth_mutation. No other test_databricks_auth mutation, rescore or uncapped file is on `main`. None of them reads `docs/`, `examples/` or `app/`, so nothing was left out.

Every mutant was killed, so no new tests were needed. The kill times show no late streak of quick kills, and two late kills were checked by hand in a copy of `sidecar/`: the `and`/`or` swap at mutant 140 fails `test_a_cli_answer_that_isnt_json_asks_for_a_newer_cli`, and the refresh boundary at mutant 189 fails `test_a_token_is_fetched_again_from_exactly_refresh_seconds_before_it_expires`.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `engines/databricks_auth.py` | the 13 files of batch 131 | 150 of 190 (147 + 3) | 150 / 0 | **100%** | 147/147 → 147/147 | 3/3 → 3/3 | 150 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

None survived, so no new tests were needed.

### Left

None.
