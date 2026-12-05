# Platform experience parity

How close KratosForge comes to each platform, area by area, at five levels that are judged
separately. A familiar screen is not workflow parity, and a run that works on this PC is not proof of
the same answers in the cloud. The tables below are generated from `fabric_desktop/parity.py`, and a
test keeps them equal to the code, so this page can't claim more than the repository shows.

## Levels

| Level | Means |
| --- | --- |
| Visual familiarity | The app looks familiar to that platform's developers: a [skin](skins.md) targets it. |
| Workflow compatibility | Navigation and steps follow that platform's: a skin arranges the pages that way. |
| Cloud API integration | KratosForge talks to the platform's own service for this area. |
| Local execution | The area's work runs on this PC. The note says whether natively, with documented differences, or as validation only. |
| Verified runtime equivalence | Results on this PC were compared with the platform's own, in a recorded run. |

| Status | Means |
| --- | --- |
| · | Not assessed yet. It counts neither as missing nor as done. |
| Missing | Checked: KratosForge doesn't do it. |
| Partial | Does some of it. The note says what's missing or different. |
| Built | Does it, with tests in this repository. Cloud tests run against fakes of the platform's API. |
| Verified | Built, and a recorded run against the real platform backs it ([Live runs](platforms.md#live-runs)). |

Every status above Missing names the test files that back it, and the test checks they exist.
Visual and workflow stay Missing until a built-in skin targets the platform. Equivalence is only ever
Partial or Verified, from a recorded comparison. For integration depth per platform (sign-in to
enterprise ready), see [Platform support levels](platforms.md); this page doesn't repeat it.

## Where each platform stands

<!-- BEGIN GENERATED: parity -->
### Microsoft Fabric

| Area | Visual familiarity | Workflow compatibility | Cloud API integration | Local execution | Verified runtime equivalence |
| --- | --- | --- | --- | --- | --- |
| Sign-in and connections | Partial | Missing | Verified | · | · |
| Workspaces and items | Partial | Partial | Verified | · | · |
| Lakehouse tables and files | Partial | Partial | Built | Built | · |
| Warehouse and SQL analytics endpoint | Partial | Missing | Built | Partial | · |
| Notebooks and Spark | Partial | Missing | Verified | Partial | Partial |
| Data Factory pipelines | Partial | Missing | · | Partial | · |
| Dataflows Gen2 | Partial | Missing | · | · | · |
| Medallion task flows | Partial | Missing | · | · | · |
| Semantic models, TMDL and Direct Lake | Partial | Missing | · | Partial | · |
| Git integration and deployment | Partial | Missing | Built | · | · |
| Monitoring and capacity | Partial | Partial | Built | · | · |
| Security and governance | Partial | Missing | · | · | · |

Notes:

- **Every area, Visual familiarity:** The Fabric-familiar skin (Preview) gives a teal accent and Fabric's page order on the rail (Home, Create, Workspaces, OneLake and Monitor first); pages keep KratosForge's own layout.
- **Sign-in and connections, Cloud API integration:** Signing in with the developer's own identity was recorded. No app registration or service principal is used. Live: KUDP comparison, 2026-10-29, re-run 2026-11-03 (docs/platforms.md, Live runs).
- **Workspaces and items, Workflow compatibility:** The skin's rail has Workspaces third, after Home and Create, as in Fabric; inside it, the page is KratosForge's own.
- **Workspaces and items, Cloud API integration:** Listing workspaces and lakehouses was recorded; other item types were not. Live: KUDP comparison, 2026-10-29, re-run 2026-11-03 (docs/platforms.md, Live runs).
- **Lakehouse tables and files, Workflow compatibility:** The skin's rail has OneLake fourth, after Workspaces, as in Fabric; inside it, the page is KratosForge's own.
- **Lakehouse tables and files, Cloud API integration:** Tables weren't listed in the recorded live run.
- **Lakehouse tables and files, Local execution:** Notebooks on this PC read and write OneLake; used live, not recorded.
- **Warehouse and SQL analytics endpoint, Local execution:** T-SQL is translated to DuckDB; documented gaps fail loudly (docs/sql-compatibility.md).
- **Notebooks and Spark, Cloud API integration:** Spark SQL in one Livy session. Live: KUDP comparison, 2026-10-29, re-run 2026-11-03 (docs/platforms.md, Live runs).
- **Notebooks and Spark, Local execution:** PySpark and Spark SQL are simulated on DuckDB; known differences are listed in docs/audits/ENGINE_COMPATIBILITY.md.
- **Notebooks and Spark, Verified runtime equivalence:** 10 Spark SQL queries compared, and 9 matched in the 2026-11-03 re-run. Decimal division differed (Spark keeps 6 places) because that comparison runs the translated SQL on DuckDB directly. spark.sql on this PC now gives Spark's decimal types (docs/sql-compatibility.md), but the comparison hasn't been re-run live since. Live: KUDP comparison, 2026-10-29, re-run 2026-11-03 (docs/platforms.md, Live runs).
- **Data Factory pipelines, Local execution:** Pipelines run on this PC; expected outcomes come from documentation, not a recorded tenant run.
- **Semantic models, TMDL and Direct Lake, Local execution:** TMDL is read offline and the Direct Lake check runs on this PC; models aren't served here.
- **Git integration and deployment, Cloud API integration:** Publishing hasn't been recorded live.
- **Monitoring and capacity, Workflow compatibility:** The skin's rail has Monitor fifth, after OneLake, as in Fabric; inside it, the page is KratosForge's own.

### Azure Databricks

| Area | Visual familiarity | Workflow compatibility | Cloud API integration | Local execution | Verified runtime equivalence |
| --- | --- | --- | --- | --- | --- |
| Sign-in and workspace discovery | Partial | Missing | Built | · | · |
| SQL warehouses and the SQL editor | Partial | Missing | Built | Partial | · |
| Notebooks, Spark and dbutils | Partial | Missing | Built | Partial | · |
| Unity Catalog | Partial | Missing | Partial | Partial | · |
| Jobs and Lakeflow pipelines | Partial | Partial | Partial | · | · |
| Compute | Partial | Missing | Partial | · | · |
| Asset bundles and deployment | Partial | Missing | Partial | · | · |
| Cost and DBU | Partial | Missing | Partial | · | · |

Notes:

- **Every area, Visual familiarity:** The Databricks-familiar skin (Preview) gives a blue accent and Databricks' page names on the rail; pages keep KratosForge's own layout.
- **Sign-in and workspace discovery, Cloud API integration:** Against fakes of the CLI and APIs; no live run yet. Discovery also answers in the shared connection result (PAR-003), which says who you are, the workspace, what you may do and each problem with its fix.
- **SQL warehouses and the SQL editor, Cloud API integration:** Against fakes of the SQL Statement API; no live run yet.
- **SQL warehouses and the SQL editor, Local execution:** Databricks SQL is translated to DuckDB; docs/databricks-functions.md says for every built-in whether it runs, differs, is refused or fails, checked in CI.
- **Notebooks, Spark and dbutils, Cloud API integration:** Databricks Connect (runtime 16 and later), behind an authorization, and a notebook folder synced with a workspace folder (Preview); against fakes, no live run yet.
- **Notebooks, Spark and dbutils, Local execution:** dbutils and PySpark are simulated on this PC; Databricks Runtime equivalence isn't claimed. Each dbutils call and % magic: docs/databricks-notebook-helpers.md.
- **Unity Catalog, Cloud API integration:** Catalogs, schemas, tables and views (told apart by table_type), volumes with their top-level files and a table's columns are listed read-only from the Unity Catalog and Files APIs (Preview), in Workspaces > Databricks > Catalog, a page at a time up to a cap, and a cut list says so. A workspace name is never taken for this PC's. Against fakes, no live run yet.
- **Unity Catalog, Local execution:** No Unity Catalog on this PC: a notebook's tables are the attached lakehouse's. catalog.schema.table, USE CATALOG, USE SCHEMA and backticked names read or write the table they name there, or are refused by name (another catalog or schema); none resolves to another table. spark.catalog's calls answer about the lakehouse and temp views, or are refused by name.
- **Jobs and Lakeflow pipelines, Workflow compatibility:** The skin names Monitor "Jobs and pipelines" and puts it where Databricks does; inside it, runs are read, not created or started.
- **Jobs and Lakeflow pipelines, Cloud API integration:** Monitor > Databricks (Preview) reads job runs and Lakeflow updates with their tasks and errors. Workspaces > Databricks > Jobs (DBX-003, Preview) validates a job spec on this PC, creates the job paused and starts a run through the Jobs API 2.2, each write behind its own confirm and sent once. The engine can start a Lakeflow pipeline update the same way, with a reset needing the pipeline's name typed (DBX-004, Preview, no screen or RPC yet). Pipelines aren't created here: bundles deploy them. Against fakes, no live run yet.
- **Compute, Cloud API integration:** Clusters and SQL warehouses are listed read-only (Preview) in Workspaces > Databricks > Compute, with state, size, auto-stop, runtime and a Databricks Connect verdict per cluster. Nothing starts, stops or edits compute. Against fakes, no live run yet.
- **Asset bundles and deployment, Cloud API integration:** Source control > Bundles (Preview) validates, plans and deploys through the Databricks CLI; bundle run and destroy aren't offered. Against a fake CLI, no live run yet.
- **Cost and DBU, Cloud API integration:** Optimize > Cost (Preview) reads DBUs from the billing system tables after a confirm; no budgets or alerts. Against fakes, no live run yet.

### Snowflake

| Area | Visual familiarity | Workflow compatibility | Cloud API integration | Local execution | Verified runtime equivalence |
| --- | --- | --- | --- | --- | --- |
| Sign-in, roles and warehouses | Partial | Missing | Partial | · | · |
| SQL worksheets | Partial | Missing | Partial | Partial | · |
| Databases, schemas and object browser | Partial | Missing | Partial | · | · |
| Snowpark | Partial | Missing | · | Partial | · |
| Stages and data loading | Partial | Missing | · | Partial | · |
| Streams, tasks and dynamic tables | Partial | Missing | · | Partial | · |
| Query history, profiling and credits | Partial | Missing | Partial | · | · |

Notes:

- **Every area, Visual familiarity:** The Snowflake-familiar skin (Preview) gives a blue accent and Snowsight's page names on the rail; pages keep KratosForge's own layout.
- **Sign-in, roles and warehouses, Cloud API integration:** Key-pair and programmatic access token sign-in, and a connection check of role, database, schema and warehouse through the SQL API (Preview), without resuming a warehouse. Browser sign-in and Snowflake CLI connections aren't supported yet. The check also answers in the shared connection result (PAR-003). Against fakes, no live run yet.
- **SQL worksheets, Cloud API integration:** The Snowflake SQL warehouse engine (Preview) runs read-only statements (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN) through the SQL API after a confirm, and refuses anything else before it is sent. Not in the notebook's engine picker yet. Against fakes, no live run yet.
- **SQL worksheets, Local execution:** Validation and translation only: Snowflake SQL runs on DuckDB with a label per statement. Not a Snowflake runtime. docs/snowflake-functions.md says for every function whether it runs, differs, is refused or fails.
- **Databases, schemas and object browser, Cloud API integration:** The engine lists databases, schemas, tables and views, and a table's or view's columns, with SHOW as the connection's role and without a warehouse, a capped page at a time (Preview). Workspaces > Snowflake shows them. Against fakes, no live run yet.
- **Snowpark, Local execution:** Compatibility checks only (Preview). The Snowpark engine on this PC executes cells simulated by Snowflake's local testing framework (Snowpark Python 1.58, its own runtime folder, no network, telemetry off); session.sql and calls the framework doesn't implement are refused. The API compatibility check reads a cell's Snowpark calls, methods and keywords against 1.58.0's signatures and flags Cortex, external access, stages and pandas on Snowflake. Tested against a fake of Snowpark; no result has been compared with Snowflake. Not a Snowflake runtime.
- **Stages and data loading, Local execution:** Validation only: CREATE STAGE, CREATE FILE FORMAT and COPY INTO statements are checked on this PC against Snowflake's documented syntax and rules, with stages and file formats resolved across statements and inline keys flagged and hidden (Preview, no screen yet). PUT and GET are named as client commands the SQL API doesn't run. Nothing loads, unloads or is sent to Snowflake.
- **Streams, tasks and dynamic tables, Local execution:** Validation only: CREATE TASK, CREATE STREAM and CREATE DYNAMIC TABLE statements are checked on this PC against Snowflake's documented syntax and rules, with task graphs across statements (Preview, no screen yet). Nothing runs or refreshes here, and nothing is deployed to Snowflake.
- **Query history, profiling and credits, Cloud API integration:** The engine reads your own recent queries (QUERY_HISTORY_BY_USER) with their status, run time, warehouse and rows, and credits used per warehouse per day from ACCOUNT_USAGE's WAREHOUSE_METERING_HISTORY (up to 3 hours behind), each after a confirm, because each runs on a warehouse (Preview). Credits only, never money. Monitor > Snowflake and Optimize > Cost show them. No query profile yet. Against fakes, no live run yet.
<!-- END GENERATED: parity -->

Areas marked · are the parity backlog: each gets assessed against the platform's current
documentation before it is built, and a new status lands with its tests.

## Platform parity in Settings (Preview)

**Settings > Platform parity** shows the tables on this page in the app, one platform at a time:
**Microsoft Fabric**, **Azure Databricks** or **Snowflake**. They come from `parity.py` in the build
you run, so the app and this page always agree, and reading them calls no platform.

- **Levels** shows each area's five levels as plain pills: · (not assessed yet), Missing, Partial,
  Built and Verified. Select a cell to see its evidence under the table: the note, the test files
  that back it, and the recorded live run, if there is one. Verified appears only with a recorded
  live run. Select the cell again to close it.
- **Plan** shows each area's family, priority, where its work runs today (**Runs**), the backlog
  items that move it next and the workstream that owns it. A plan never raises a status.

## What's next, and who owns it

The three-platform parity program ([assessment](product/platform-parity-assessment.md),
[backlog](product/platform-parity-backlog.md)) gives each area a feature family, a priority, the
backlog items that move it and the workstream that owns it. **Runs** says where the area's work runs
in KratosForge today, never more than the cells above show. A plan says what's next, not what's done,
and it never raises a status. This table is generated from `PLANS` in the same module.

<!-- BEGIN GENERATED: parity-plan -->
| Platform | Area | Family | Priority | Runs | Next items | Owner |
| --- | --- | --- | --- | --- | --- | --- |
| Microsoft Fabric | Sign-in and connections | A Authentication and connectivity | P0 | Cloud only | PAR-003 | Platform parity |
| Microsoft Fabric | Workspaces and items | D Data storage and catalog | P1 | Cloud only | FAB-001 | Platform parity |
| Microsoft Fabric | Lakehouse tables and files | D Data storage and catalog | P1 | Local and cloud | FAB-001 | Local engine |
| Microsoft Fabric | Warehouse and SQL analytics endpoint | B SQL development | P1 | Local and cloud | FAB-003 | Warehouse |
| Microsoft Fabric | Notebooks and Spark | C Notebooks and distributed compute | P0 | Local and cloud | PAR-002, FAB-001 | Platform parity |
| Microsoft Fabric | Data Factory pipelines | E Orchestration and transformation | P1 | Simulated or validated on this PC | FAB-002 | unassigned |
| Microsoft Fabric | Dataflows Gen2 | E Orchestration and transformation | P2 | Not built yet | FAB-002 | unassigned |
| Microsoft Fabric | Medallion task flows | E Orchestration and transformation | P3 | Not built yet | · | unassigned |
| Microsoft Fabric | Semantic models, TMDL and Direct Lake | H Semantic engineering | P2 | Local only | FAB-004 | Semantic engineering (OSSIE) |
| Microsoft Fabric | Git integration and deployment | F Source control and deployment | P1 | Cloud only | FAB-007 | unassigned |
| Microsoft Fabric | Monitoring and capacity | G Monitoring, cost and optimization | P1 | Cloud only | FAB-006 | Optimization engine |
| Microsoft Fabric | Security and governance | I Enterprise shared services | P2 | Not built yet | FAB-005 | Governance |
| Azure Databricks | Sign-in and workspace discovery | A Authentication and connectivity | P0 | Cloud only | DBX-001, PAR-003 | Databricks and Snowflake parity |
| Azure Databricks | SQL warehouses and the SQL editor | B SQL development | P0 | Local and cloud | DBX-001, PAR-002 | Databricks and Snowflake parity |
| Azure Databricks | Notebooks, Spark and dbutils | C Notebooks and distributed compute | P1 | Local and cloud | DBX-001 | Databricks and Snowflake parity |
| Azure Databricks | Unity Catalog | D Data storage and catalog | P1 | Local and cloud | DBX-002 | Platform parity |
| Azure Databricks | Jobs and Lakeflow pipelines | E Orchestration and transformation | P1 | Cloud only | DBX-003, DBX-004 | Platform parity |
| Azure Databricks | Compute | C Notebooks and distributed compute | P2 | Cloud only | DBX-005 | Platform parity |
| Azure Databricks | Asset bundles and deployment | F Source control and deployment | P1 | Cloud only | DBX-001 | Databricks and Snowflake parity |
| Azure Databricks | Cost and DBU | G Monitoring, cost and optimization | P1 | Cloud only | DBX-006 | Optimization engine |
| Snowflake | Sign-in, roles and warehouses | A Authentication and connectivity | P0 | Cloud only | SF-001, SF-002, PAR-003 | Platform parity |
| Snowflake | SQL worksheets | B SQL development | P0 | Local and cloud | SF-003, PAR-002 | Platform parity |
| Snowflake | Databases, schemas and object browser | D Data storage and catalog | P1 | Cloud only | SF-004 | Platform parity |
| Snowflake | Snowpark | C Notebooks and distributed compute | P2 | Simulated or validated on this PC | SF-007 | unassigned |
| Snowflake | Stages and data loading | D Data storage and catalog | P2 | Simulated or validated on this PC | SF-009 | unassigned |
| Snowflake | Streams, tasks and dynamic tables | E Orchestration and transformation | P2 | Simulated or validated on this PC | SF-008 | unassigned |
| Snowflake | Query history, profiling and credits | G Monitoring, cost and optimization | P1 | Cloud only | SF-005, SF-006 | Platform parity |
<!-- END GENERATED: parity-plan -->

## Checking cases on this PC

A parity case is a small table, one statement per SQL dialect, and the answer each platform's own
documentation gives for it. The cases live in `sidecar/fabric_desktop/parity_cases.json`. Run them
with

```
fabric-desktop parity-check
fabric-desktop parity-check --case decimal_division --dialect snowflake --out runs
```

Each statement runs on this PC through the engines KratosForge already has. DuckDB runs DuckDB SQL,
and the Spark, Databricks and Snowflake SQL translations that cells use. T-SQL goes through the local
data engine's T-SQL translation. Nothing connects to a platform, and nothing leaves this PC.

Each case and dialect gets one outcome.

| Outcome | Means |
| --- | --- |
| match | This PC gave the documented answer, with the same column names, types and rows. |
| unconfirmed | This PC agrees with the case, but the platform's documentation doesn't state that answer. It is never counted as a match. |
| differs | The schema or the values aren't the documented ones. The record lists each difference with both values. |
| refused | The local engine refused the statement and said why. |
| error | The statement failed on this PC. |

Results are compared with the rules of [comparing two engines](engines.md#comparing-two-engines-answers-engine-only-no-screen-yet) (`verify.py`). Numbers are compared exactly, and
timestamps to the microsecond. A case may name a normalization from a fixed list (`row_order`, `column_name_case`,
`integer_width`, `decimal_scale_display`). Nothing else is ever smoothed over, so a decimal with the
wrong scale or a NULL where a value belongs is reported as differs.

With `--out`, the run records are written to that folder as JSON. Each one carries the platform
(`local`), the engine, the DuckDB, sqlglot and Python versions, the case, the date in UTC, where it
ran (`this_pc`), the expected and actual answers, the outcome and its evidence level. A run on this
PC is local evidence. It can't mark an area Verified. Only a matching run on the platform itself can,
once live runs are part of the harness.

`--on snowflake` or `--on databricks` runs the same cases on that platform's SQL warehouse, through
the Snowflake SQL or Databricks SQL engine, with a connection from Settings > Connections. Like those
engines, this is tested against fakes of their APIs, not yet against a live account.

```
fabric-desktop parity-check --on snowflake --connection profile:work:snowflake --approve --out runs
```

The run is read-only and creates nothing on the platform. Each case's table goes into its statement as
a `WITH` of its typed rows, each value a `CAST` in that platform's SQL. A case that can't be written that
way (more than one statement, a write, `WITH RECURSIVE`) is refused by name and nothing of it is sent.
The Snowflake engine's read-only check still reads every statement.

A run may resume or start a warehouse that bills, so it needs an approval the way the engines do. That
is `--approve` for 60 minutes on the connection's warehouse, or a profile whose execution policy allows
the engine. Without one nothing is sent. Use `--approve` only once the account owner has said to run it.

Each record names the platform and the warehouse it ran on, and the warehouse's Databricks SQL version
when the warehouse reports one. A run against a fake (the tests) is fake evidence, and a run on the
platform with its approval is live evidence. Only a matching live run can mark an area Verified.
