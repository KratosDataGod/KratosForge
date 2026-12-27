# Mutation testing, batch 852

A targeted re-score of eight modules, aimed at the code merged this week. The batch takes every mutant on the lines that four commits last changed:
- #3974 (WR-746, 7f663a48f): grouping and totals give Fabric's answer locally. `GROUPING` is a tinyint and `GROUPING_ID` an int (the new `localdata/tsql_grouping.py`, called from `localdata/tsql_parts.py`). In `localdata/engine.py`, an OSError that pyarrow's reader raises while a T-SQL result streams is put in SQL Server's words when its text is DuckDB's own error (`_DUCKDB_ERROR`, `_as_warehouse_says`); an interrupt or an error of the system's own goes on as it was.
- #3968 (WR-798, 4356dfe09): DATEADD of a datetime2(7) value works on DuckDB 2.0.1. The WR-719 overflow check in `localdata/tsql.py` reads a value that isn't a date as a TIMESTAMP, since DuckDB 2.0.1 can't compare a TIMESTAMP_NS with a DATE.
- #3975 (WR-960, fb8ac3112): Optimize's skipped pill. In `cloud_service.py` a table not in OneLake yet is Skipped, not Failed, and a run's maintenance state is "skipped" (a capacity warning nobody accepted), "not_started", "Failed" or "queued". In `fabric_compute.py` a table not in OneLake yet, or one another maintenance run has (`MAINTENANCE_BUSY`), is "not_started".
- #3977 (WR-932, 8cb91a870): a part-read `spark.conn` result no longer blocks the notebook Spark session on DuckDB 2.0. The new `spark_connection.py` wraps the session's connection and drops a result that `execute` left part read before it runs anything else, and a DataFrame's relation does the same first. `spark_local.py` puts the wrapper in place from DuckDB 2 on.

`localdata/tsql_parts.py` and `localdata/tsql_grouping.py` have no targeted mutants: #3974's lines in `tsql_parts.py` are an import and a call, and `tsql_grouping.py` has no mutants at all (a mapping and a loop, nothing the tool changes). They are named here and not scored.

The modules' earlier pages:
- `localdata/engine.py`: batch 515 (a sample of 150, kinds all), **74.0%** before and **96.7%** after.
- `localdata/tsql.py`: batch 223 (uncapped, kinds all), **66.9%** before and **93.9%** after.
- `cloud_service.py`: batch 822 (targeted at #3824), **100%**.
- `fabric_compute.py`: batch 79 (59 of 59), **83.1%** before and **100%** after.
- `spark_local.py`: batch 822 (targeted at #3813), **100%**.
- `spark_connection.py` is new and is scored here for the first time.

The run was at `main` b668b078c (2026-12-19), with `sidecar/tools/mutate.py` and the method of earlier batches (seed 7, `--kinds all`), on DuckDB 1.5.6. The cap was raised to 100000 and the targeted mutants were picked with `--only`; no sample was drawn. The per-mutant timeout was raised from 120 to 600 seconds by a wrapper that sets `mutate.TIMEOUT`, with the tool unchanged; no mutant's run timed out. Each pytest session got a fresh temporary folder. WR-932 and WR-798 are about DuckDB 2.0, so `spark_connection.py`, `spark_local.py` and `tsql.py` were also run with DuckDB 2.0.1 first on the path of each pytest session; the table gives both. None of the test files reads `docs/`, `examples/` or `app/`, so nothing was left out. The "after" run reran the survivors with `--only`, with the new files added.

The new tests pass on DuckDB 1.5.6 and 2.0.1, on sqlglot 30.23 and 30.27, and against the modules as `ast.unparse` writes them.

## Results

| Module | Test files run | Mutants (point + boundary) | Before: killed / survived | Before | Point before → after | Boundary before → after | After: killed / survived | After | Left |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `localdata/engine.py` | test_tsql_grouping_values, test_tsql_window_values, test_localdata_engine_mutation_b, test_local_data (+ test_localdata_engine_mutation_c) | 5 of 1,352, targeted (5 + 0) | 3 / 2 | **60.0%** | 3/5 → 5/5 | none | 5 / 0 | **100%** | none |
| `localdata/tsql.py`, DuckDB 1.5.6 | test_tsql_dateadd_datetime2_7_wr798, test_tsql_dates, test_tsql_datetimeoffset, test_local_tsql | 2 of 3,412, targeted (2 + 0) | 0 / 2 | **0%** | 0/2 → 0/2 | none | 0 / 2 | **0%** | 2 equivalent on 1.5.6 |
| `localdata/tsql.py`, DuckDB 2.0.1 | the same | the same | 2 / 0 | **100%** | 2/2 → 2/2 | none | 2 / 0 | **100%** | none |
| `cloud_service.py` | test_maintain_skipped, test_fabric_job_keep_days, test_capacity_hard_stop_matrix, test_maintenance_entry_points, test_fabric_compute, test_fabric_compute_edges, test_fabric_compute_mutation, test_cloud, test_cloud_service_mutation, test_cloud_service_uncapped | 6 of 577, targeted (6 + 0) | 6 / 0 | **100%** | 6/6 → 6/6 | none | 6 / 0 | **100%** | none |
| `fabric_compute.py` | the same | 2 of 61, targeted (2 + 0) | 2 / 0 | **100%** | 2/2 → 2/2 | none | 2 / 0 | **100%** | none |
| `spark_connection.py`, DuckDB 1.5.6 | test_spark_conn_open_result, test_spark_local_mutation_b, test_spark_explain_modes, test_query_progress, test_spark_timezone_state, test_spark_local, test_spark_local_edges (+ test_spark_connection_mutation_b, test_spark_local_mutation_c) | 19 of 19, targeted (19 + 0) | 8 / 11 | **42.1%** | 8/19 → 19/19 | none | 19 / 0 | **100%** | none |
| `spark_connection.py`, DuckDB 2.0.1 | the same | the same | 13 / 6 | **68.4%** | 13/19 → 19/19 | none | 19 / 0 | **100%** | none |
| `spark_local.py`, DuckDB 1.5.6 | the same | 4 of 1,535, targeted (3 + 1) | 2 / 2 | **50.0%** | 2/3 → 3/3 | 0/1 → 1/1 | 4 / 0 | **100%** | none |
| `spark_local.py`, DuckDB 2.0.1 | the same | the same | 4 / 0 | **100%** | 3/3 → 3/3 | 1/1 → 1/1 | 4 / 0 | **100%** | none |

One bug was found, outside the targeted lines. DATEADD past the year 294247 (`DATEADD(year, 300000, CAST('2000-01-01' AS date))`, or the same of a datetime2(3)) stops with DuckDB's "Conversion Error: Date and time not in timestamp range", and `DATEADD(day, 2147483647, ...)` of a date with "Out of Range Error: Date out of range". T-SQL stops both with error 517, "Adding a value to a 'date' column caused an overflow.", as `DATEADD(year, 8000, ...)` already does here. The sum goes through a TIMESTAMP before the 517 check sees it. It is still an error, so no data is wrong; only the words and the number differ. It is the same on DuckDB 1.5.6 and 2.0.1.

### What the survivors were, and the tests that now kill them

- **localdata/engine.py**:
  - An OSError raised while a T-SQL result streams goes on as it was when its text isn't DuckDB's own error. Before, the tests' OS errors had text the translation leaves alone, so removing the `raise` (or `or` to `and` in its condition) changed nothing they saw. The new test gives an OS error whose text holds DuckDB's "Did you mean" hint for a system table inside a file name; it must come out word for word, as the same error, alone and in a script.
  - → `test_localdata_engine_mutation_c.py`.
- **spark_connection.py**: on DuckDB 1.5.6 the session keeps DuckDB's own connection, so most of the module was reached only by one test, and on DuckDB 2.0.1 a dropped result twice or none at all looked the same. The new tests use a stand-in connection that records each call, so they read the same on both:
  - nothing is dropped before the first result, and a result is dropped once, not again on the next call;
  - `executemany` drops its result too, and both `execute` and `executemany` give back the wrapper;
  - `with spark.conn as c` gives the wrapper, and `repr` is the connection's;
  - `settle(session)` drops the result, and does nothing for a session whose connection isn't wrapped or for none;
  - the installed `relation` is a property, a second install keeps the first, it reads back what was set after dropping the result, and one never set is an AttributeError (so `getattr(frame, "relation", default)` gives the default).
  - → `test_spark_connection_mutation_b.py`.
  - Added after review (in batch 854's PR): a second `execute` drops the first one's result, so `execute` without its `settle()` call now fails a test too. That change is outside the tool's mutant kinds, so the score above is unchanged.
- **spark_local.py**: on DuckDB 1.5.6, `duckdb_major() >= 2` to `>= 3` or `> 2` gave the same answer. The new test fakes the major version (1, 2 and 3) and checks the session wraps its connection from 2 on and puts the relation property in place then, and not on 1.
  - → `test_spark_local_mutation_c.py`.
- **localdata/tsql.py**, **cloud_service.py**, **fabric_compute.py**: nothing new. `tsql.py`'s two survivors are left (below); WR-798's own test kills both on DuckDB 2.0.1.

### Left

| Module | Line | Mutant | Why it is left |
| --- | --- | --- | --- |
| `localdata/tsql.py` | 4839 | `"kf_value" if kind == "date" else "CAST(kf_value AS TIMESTAMP)"` with the condition negated (`not kind == "date"`) | Equivalent on DuckDB 1.5.6, killed on 2.0.1 by test_tsql_dateadd_datetime2_7_wr798. A date's sum always fits a TIMESTAMP (one past it stops before the check, see the bug above), so the cast can't fail and compares the same. DuckDB 1.5.6 compares a TIMESTAMP_NS with a DATE, so leaving the cast out changes nothing there. |
| `localdata/tsql.py` | 4839 | the same with `==` to `!=` | Equivalent on DuckDB 1.5.6, killed on 2.0.1, for the same reasons. |
