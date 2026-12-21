# Mutation testing, batch 811

A re-score of the policy audit change merged on 2026-12-20:
- d8ae3250e (#4063, WR-452): the policy audit records name the trust-widening settings left out because their source isn't admin-only. `app_settings.policy_fingerprint` gains `ignored` ({"file" or "registry": [keys]}), and `policy_watch` writes `policy_file_changed` when that list changes, even when the file's bytes didn't.

`policy_watch.py` is a governance control, so this batch takes all 22 of its mutants, not only the 6 on #4063's lines. For `app_settings.py` it takes the 3 mutants on #4063's lines.

The ledger's ask (2026-12-21) also named #4028, #4029, #4047, #4053 and #4056. Lane B's merged batches already score the first three: batch 856 for `meta/lineage_push.py` and `meta_service.py` (#4028 and #4029), and batch 854 for `snowflake_sql.py` (#4047). This lane's run over the same changed lines agreed, with every mutant killed: 23 of `lineage_push.py`'s, 1 of `meta_service.py`'s and 109 of `snowflake_sql.py`'s, at `main` f1ad9e11a. Those are left to lane B's pages, not repeated here. #4053 (a test) and #4056 (CI) change no code in `sidecar/fabric_desktop/`.

The earlier pages are batch 6 for `policy_watch.py`, and batches 4, 6 and 7 for `app_settings.py`. None of them ran #4063's lines, which came later.

The run was at `main` f1ad9e11a (2026-12-20), with `sidecar/tools/mutate.py`, `--seed 7 --kinds all`, on DuckDB 1.5.6. To keep every mutant in the plan, the cap was raised to 100000 and the mutants were picked with `--only`, so no sample was drawn: all 22 of `policy_watch.py`'s, in three runs (the 6 on #4063's 8 lines, then 8 and 8), and 3 of `app_settings.py`'s 774 (7 lines). A wrapper raised the per-mutant timeout from 120 to 600 seconds, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder, and a second plugin refused any connection off this machine and logged it; the log stayed empty. Neither plugin is committed.

The test set, the same for both modules, was test_policy_watch_ignored (#4063), test_policy_watch, test_policy_watch_edges, test_policy_unreadable, test_registry_policy, test_app_settings, test_app_settings_edges, and the lineage files (test_lineage_push, test_lineage_send_audit, test_lineage_agent_policy_hosts, test_lineage_push_hardening, test_lineage_push_it_hosts, test_meta_lineage_push_mutation_b, test_network_hosts, test_retry_inventory). Three tests were deselected because they read files outside `sidecar/`, which aren't in the copy the tool runs in: `test_network_hosts.py::test_every_host_the_code_calls_is_in_the_firewall_list`, `test_network_hosts.py::test_the_not_called_list_stays_honest` and `test_registry_policy.py::test_only_the_machines_key_is_read`. Test files were given as paths relative to `sidecar/`, and they first passed once on the unmutated copy.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `policy_watch.py` | the 15 files above | 22 of 22, whole module (22 + 0) | 21 / 1 | **95.5%** | 21/22 | none | 21 / 1 | **95.5%** | 1 equivalent |
| `app_settings.py` | the 15 files above | 3 of 774, targeted (3 + 0) | 3 / 0 | **100%** | 3/3 | none | 3 / 0 | **100%** | none |

All 6 mutants on #4063's lines in `policy_watch.py` were killed by test_policy_watch_ignored. No new test was needed. No bugs were found.

### Left

- `policy_watch.py` line 83, `json.dumps(record, indent=2)` to `indent=3`: equivalent. Only the spacing of the saved record changes, and the record is read back with `json.loads`. (The line is older than #4063.)
