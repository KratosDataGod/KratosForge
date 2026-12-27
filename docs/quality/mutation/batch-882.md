# Mutation testing, batch 882

A targeted score of the code that #4054 (WR-1091, commit 06c03470b) added: the SQL page on a Databricks SQL warehouse or a Snowflake warehouse (Preview). `platform_sql_service.py` is new. It asks before a run that may start or resume a warehouse, takes the profile's execution policy first, writes a catalog page's Preview `SELECT` with each name quoted for the platform, and hands a runner to the SQL page's runs. `sql_exec.py` gained `start_platform`: a platform run has its own thread, Stop and the time limit cancel the statement on the warehouse, and its rows become the run's snapshot, read with `page` and `export` as any other run's. `sql_queries_service.py` saves a query with a `-- platform:` line. `app_settings.py` gained the policy-only `sql_platform_remember` setting, which takes "Don't ask again" away. The commit's lines in `audit.py`, `policy_schema.py`, `server.py` and `service.py` hold no mutants (they are docstrings, a method list and a key name).

`platform_sql_service.py` has not been scored before. `sql_exec.py` was last scored in batch 748 at **88.0%** before and **92.0%** after (kinds all), with 12 equivalent mutants. `sql_queries_service.py` was last scored in batch 068 at **81.6%** before and **100%** after. This batch takes every mutant on the lines #4054 last changed: all 108 in `platform_sql_service.py` (104 point, 4 boundary), 61 in `sql_exec.py`, 8 in `sql_queries_service.py` and 3 in `app_settings.py` (all point).

The run was at `main` 5f1caa06e (2026-12-27), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. The usual cap wasn't reached, so the cap was raised to 100000 and the targeted mutants were picked with `--only`; no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. The test sets were:

- `platform_sql_service.py`: test_platform_sql (#4054's own tests) and test_fail_closed_actions.
- `sql_exec.py`: test_platform_sql and batch 748's set (test_sql_exec, test_sql_exec_cov3, test_sql_exec_edges, test_sql_exec_more_edges, test_sql_params, test_sql_statements, test_sql_page_hardening, test_export_exact, test_local_sql_stop, test_sql_exec_mutation, test_sql_exec_mutation_b, test_sql_exec_mutation3, test_sql_exec_cov5, test_sql_exec_mutation_c). `test_sql_exec.py::test_service_calls_are_wired_and_audited_as_intended` reads `app/src-tauri/src/watchdog.rs`, so it was deselected, as in batches 263, 538 and 748.
- `sql_queries_service.py`: test_platform_sql, test_sql_queries, test_sql_queries_edges, test_sql_queries_lakehouse and test_sql_queries_mutation.
- `app_settings.py`: test_platform_sql, test_app_settings, test_app_settings_edges, test_warehouse_monitoring, test_settings_tamper, test_policy_unreadable and test_policy_fail_closed.

Every kill came within a minute, so no late streak needed a second look; one kill (`minutes * 60` to `minutes // 60` in `_launch_platform`) was checked by hand and fails test_platform_sql. The "after" runs reran the survivors with `--only`, with the new files added.

The new tests run every query through a stand-in engine adapter or runner, so nothing reaches a warehouse, and the settings test points `ProgramData`, `LOCALAPPDATA` and `HOME` at its temporary folder. They pass on DuckDB 1.5.6 and 2.0.1, on sqlglot 30.23 and 30.27, and against each module as `ast.unparse` writes it.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `platform_sql_service.py` | test_platform_sql, test_fail_closed_actions (+ test_platform_sql_service_mutation_b) | 108 of 108, targeted (104 + 4) | 88 / 20 | **81.5%** | 87/104 → 104/104 | 1/4 → 4/4 | 108 / 0 | **100%** | none |
| `sql_exec.py` | test_platform_sql and batch 748's set, one test deselected (+ test_sql_exec_mutation_d) | 61 of 1009, targeted (61 + 0) | 42 / 19 | **68.9%** | 42/61 → 59/61 | none | 59 / 2 | **96.7%** | 2 equivalent |
| `sql_queries_service.py` | test_platform_sql, test_sql_queries, test_sql_queries_edges, test_sql_queries_lakehouse, test_sql_queries_mutation | 8 of 95, targeted (8 + 0) | 8 / 0 | **100%** | 8/8 → 8/8 | none | 8 / 0 | **100%** | none |
| `app_settings.py` | test_platform_sql, test_app_settings, test_app_settings_edges, test_warehouse_monitoring, test_settings_tamper, test_policy_unreadable, test_policy_fail_closed (+ test_app_settings_mutation_b) | 3 of 776, targeted (3 + 0) | 2 / 1 | **66.7%** | 2/3 → 3/3 | none | 3 / 0 | **100%** | none |

No bugs were found.

### What the survivors were, and the tests that now kill them

- **platform_sql_service.py**:
  - `select_sql` refuses a platform other than Databricks or Snowflake. No test tried one, and sqlglot writes a `fabric` or `duckdb` SELECT happily, so the refusal could go.
  - A table named by one or two parts (`orders`, `RAW.ORDERS`). No test used fewer than three, so the length checks could move by one.
  - A Snowflake connection with no warehouse says where to pick one. Only the Databricks message was tested.
  - An empty or blank query is refused by `platform_sql_start` itself. Only `start_platform`'s own check was tested.
  - A run asks the warehouse for up to 10,000 rows, as a SQL request in the platform's dialect.
  - A failed statement shows the warehouse's own words (the error output's `evalue`, not the first output), or "The warehouse didn't run the query." when it has none.
  - The audit line names the connection's label (or its id without one), the warehouse, the Databricks host or the Snowflake account, and the Snowflake role. Before, only the engine and the Databricks warehouse were read.
  - The one who said yes: a signed-in person's name, "this PC's user" when the signer names no one or has no way to, and a Preview's yes is not a remembered one unless it says so.
  - → `test_platform_sql_service_mutation_b.py`.
- **sql_exec.py**:
  - `start_platform` refuses a runner it can't call.
  - The first platform run of a session clears an earlier session's folders, and a platform run's folder has the 12-character name that a later session's sweep looks for.
  - With no time limit, a run has no timer. With one, the limit is `minutes * 60` seconds, it says whether it came from Settings › SQL or the organization, and a timed-out run's error kind is `timeout` with that message.
  - A refusal before anything is sent marks the run's permission "refused".
  - A warehouse error is cut at 4,000 characters.
  - A result bigger than one batch pages correctly in its second batch, and a statement with no rows completes with an empty result.
  - A platform run's thread is a daemon thread, so a statement still out on the warehouse never keeps the app open.
  - An `Execution`'s repr leaves out its runner and session.
  - → `test_sql_exec_mutation_d.py`.
- **sql_queries_service.py**: nothing survived (#4054's own tests cover the `-- platform:` line).
- **app_settings.py**:
  - A policy file that can't be read sets `sql_platform_remember` to false, as it does every restriction, so the SQL page's confirm comes back without "Don't ask again" and a remembered yes isn't taken. No test read that key's restricted value.
  - → `test_app_settings_mutation_b.py`.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `sql_exec.py` | 516 | `_cleaned_at_start = True` to `False` in `start_platform` | Equivalent, as batches 263 and 538 said of `start`'s line: every start then repeats the earlier-sessions sweep, which only finds folders this session doesn't know, and a run's folder is made after the sweep. |
| `sql_exec.py` | 596 | `shutil.rmtree(run.folder, ignore_errors=True)` to `False` when a platform run that didn't complete is cleared | Equivalent: `_launch` makes the run's folder before its thread starts, so it is there to remove. |
