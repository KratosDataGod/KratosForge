# Where this PC and the platforms differ

KratosForge lets you build and test work for Microsoft Fabric, Azure Databricks and Snowflake on this PC, then carry it to the platform, where the same notebook or SQL runs on the platform's own engines. The engines on this PC are different ones, so some answers and behavior differ. This page brings those differences together in one place. For Fabric it covers the Spark API, T-SQL, Delta tables and V-Order. For Databricks it covers Spark SQL and Photon, Unity Catalog and Lakeflow pipelines. For Snowflake it covers the SQL dialect, Snowpark and time travel. Each section links to the page with the full detail.

## How each claim is checked

- **Checked on this PC.** A test in the app's test suite compares this PC's answer with the platform's documented answer, or with what Apache Spark returned for the same input. No Fabric workspace, Databricks workspace or Snowflake account was used. Most claims on this page are of this kind.
- **Checked live.** A recorded run on a test workspace compared this PC's answer with the platform's. Only Fabric has such runs so far. These are listed under [What has been checked live](#what-has-been-checked-live).

This page doesn't say that this PC and a platform give the same answer unless a live run showed it. When something matters for production, check it on the platform before you publish.

## Fabric

### At a glance

| Area | On this PC | In Fabric |
| --- | --- | --- |
| Spark | DuckDB's PySpark-compatible API (`duckdb.experimental.spark`), in the notebook's own process. No JVM and no cluster | Apache Spark on the workspace's capacity |
| T-SQL | Run only in a [local data project](local-data.md#t-sql). It's translated to DuckDB SQL by sqlglot. Procedural T-SQL is refused by name | A Fabric Warehouse or SQL analytics endpoint |
| Delta tables | Written and read with delta-rs (the `deltalake` package) | Written by Fabric Spark's Delta writer |
| V-Order | Never written. Settings that ask for it are kept for Fabric | Written by Fabric Spark when it's turned on, and by Fabric's table maintenance job |

### Spark

- **`spark` is not Apache Spark.** In a notebook on this PC, `spark` is DuckDB's PySpark-compatible API, wired to the attached lakehouse. `spark.version` says 3.5.0. That's the PySpark API it follows, not a Spark engine running here. When the notebook runs in Fabric, the same code runs on Fabric's Spark.
- **One process, no cluster.** There are no executors, partitions, shuffles, adaptive query execution or Spark UI. `repartition`, `coalesce`, `cache`, `persist`, `checkpoint` and `hint` are accepted and do nothing. A time measured here says nothing about how long Spark would take.
- **Settings.** `spark.conf` keeps every key you set. Three of them are applied on this PC: `spark.sql.session.timeZone`, `spark.sql.sources.partitionOverwriteMode` and `spark.app.name`. The rest are kept and take effect in Fabric, for example `spark.sql.shuffle.partitions`, `spark.sql.parquet.vorder.default` and `spark.microsoft.delta.optimizeWrite.enabled`. `spark.conf.explain()` shows which is which.
- **ANSI mode is off, as in Fabric Runtime 1.3 and 2.0 by default.** With it off, a `CAST` that fails or a division by zero gives NULL. If a notebook turns ANSI mode on, the setting is kept for Fabric, but this PC still answers with it off and prints a note ([ANSI mode on this PC](sql-compatibility.md#ansi-mode-on-this-pc)).
- **Decimals.** `spark.sql` and the DataFrame API on this PC give Spark's decimal types and values. That is checked against Spark's published rules, but it hasn't been run in Fabric. A local data project's Spark SQL still keeps DuckDB's types, so the same division gives a double there ([Decimal results on this PC](sql-compatibility.md#decimal-results-on-this-pc-loc-005)).
- **What runs only in Fabric.** RDDs, Java UDFs, UDTFs, grouped-aggregate pandas UDFs, pandas-on-Spark, Scala and R. Also continuous streams and Kafka or Event Hubs sources: streaming on this PC runs as `availableNow`. **Runs on** marks a notebook that uses any of these as Fabric only before you run it ([Not on this PC](notebook-spark-on-this-pc.md#not-on-this-pc)).
- **How much of the API works.** 98 of PySpark's 102 DataFrame methods and 15 of SparkSession's 17 work here. That count includes the methods that are accepted and do nothing. The tables are generated from the code ([Spark on this PC](notebook-spark-on-this-pc.md)).
- **Memory.** A query bigger than the session's memory limit spills to this PC's temp folder. `toPandas()`, `collect()` and pandas UDFs keep their whole result in memory and don't spill.

More: [Spark on this PC](notebook-spark-on-this-pc.md), [Spark DataFrame API](spark-dataframe-api.md), [Spark functions](spark-functions.md), [Spark read options](spark-read-options.md).

### T-SQL

- **Where T-SQL runs here.** A local data project with `dialect = "tsql"` runs T-SQL by translating it to DuckDB SQL. The SQL page and Spark SQL cells check T-SQL against Fabric's rules, but they don't run it on this PC ([T-SQL contract cases](live-testing.md#t-sql-contract-cases)).
- **Where the two engines disagree, it follows T-SQL.** For example, `7 / 2` on integers is 3, `LEN` doesn't count trailing spaces, and `CAST(3.7 AS INT)` is 3. The full list is in [Local data: T-SQL](local-data.md#t-sql).
- **Function status.** Of 178 T-SQL functions, operators and statements, 145 give T-SQL's answer in every value check and 22 are refused by name. 11 run but have no value check yet. None gives another answer and none fails with DuckDB's own error. The page is generated, and CI runs every check again ([T-SQL functions on this PC](tsql-functions.md)). These checks compare with T-SQL's documented answers. A smaller set was compared with a test warehouse (below).
- **Procedural T-SQL is refused, never half-run.** Variables (`DECLARE`, `@x`), `IF`, `WHILE`, `BEGIN ... END`, `THROW`, cursors, transactions, creating or calling procedures and functions, dynamic SQL (`EXEC ('...')`, `sp_executesql`), triggers, `GRANT` and other security statements, and `COPY INTO`, `BULK INSERT` and `OPENROWSET` each stop with a message naming them. Run these in a Fabric Warehouse.
- **Differences that stay.** `GROUP BY`, `DISTINCT` and `UNION` keep `'a'` and `'a '` apart, where T-SQL treats them as one value. `SUM` over an integer column widens instead of failing on overflow. Text compares by code point, as a warehouse's default `Latin1_General_100_BIN2_UTF8` collation does, not case-insensitively as a Fabric SQL database does. `CREATE TABLE` and `SELECT ... INTO` make a DuckDB table, not a Delta table.
- **What Fabric would say.** Every T-SQL result carries `translation.fabric_check`, the [SQL compatibility check](sql-compatibility.md) of the same SQL against a Fabric Warehouse. A query that runs here can still be one a warehouse refuses.
- **Contract cases aren't verified in Fabric yet.** Every T-SQL contract case is `local_pinned`. The weekly job that would run them against a warehouse is built, but it isn't set up ([The live job](live-testing.md#the-live-job)). One smoke run did compare 31 local T-SQL cases with a test warehouse (see [What has been checked live](#what-has-been-checked-live)).

### Delta tables

- **A different writer.** This PC writes Delta with delta-rs, not with Fabric Spark's Delta writer.
- **Tables made here use plain Delta.** They're reader version 1 and writer version 2, with no table features, so every Fabric reader can read them. delta-rs never writes deletion vectors: a `DELETE` rewrites files instead.
- **Writes to existing tables are checked first.** A write to a table that Fabric made is checked against a Delta profile before anything is committed. The default profile allows deletion vectors and column mapping by name. Both profiles refuse column mapping by ID, V2 checkpoints, identity columns and any other table feature, and the refusal names the reader that couldn't read the table ([The profiles](delta-reader-matrix.md#the-profiles)).
- **Column-mapped tables.** delta-rs can't add or drop columns on a column-mapped table, and it can't compact one. Change the columns in Fabric Spark, and let Fabric's table maintenance compact the table.
- **What runs only in Fabric.** `MERGE ... WITH SCHEMA EVOLUTION`. A subquery inside a `MERGE`, `UPDATE` or `DELETE` condition. `UPDATE ... FROM` and `DELETE ... USING` on a Delta table. `INSERT ... PARTITION` and `INSERT ... REPLACE WHERE`. Change data feed reads of a column-mapped table, or with time travel in the same read. Streams from a table with deletion vectors or column mapping ([Local data: Delta tables](local-data.md#delta-tables), [Notebooks](notebooks.md)).
- **Types.** A local data project stores `TIMESTAMP` columns as UTC timestamps, because a `timestamp_ntz` column needs reader version 3. Unsigned integers widen to the next signed type. `TIME`, `INTERVAL` and decimals over 38 digits are refused, each with the type to cast to.
- **Maintenance.** `OPTIMIZE` (with `ZORDER BY`), `VACUUM` and `RESTORE` run on this PC with delta-rs. `VACUUM` keeps at least 7 days of history.
- **Reading.** Tables with deletion vectors or column mapping are read correctly through delta-rs's DataFusion reader. Outside a local data project, that reader loads the whole table into memory, so a table over 2 GB of data files is refused with the reason.
- **How it's checked.** The tests read tables that Apache Spark 3.5.5 with Delta Lake 3.3.2 wrote, and check the rows Spark read back. That's Apache Spark, not a Fabric run.

More: [Delta reader matrix](delta-reader-matrix.md), [Local data: Delta tables](local-data.md#delta-tables).

### V-Order

- **Nothing written from this PC is V-Ordered.** V-Order is a Parquet layout that Fabric Spark applies when it writes, and delta-rs has no V-Order writer. Microsoft says Direct Lake and the SQL analytics endpoint read V-Ordered tables fastest ([Delta Lake table optimization and V-Order](https://learn.microsoft.com/en-us/fabric/data-engineering/delta-optimization-and-v-order)).
- **Settings are kept for Fabric.** `spark.sql.parquet.vorder.default` and `spark.sql.parquet.vorder.enabled` are kept, but they have no effect on this PC.
- **`OPTIMIZE ... VORDER` is refused here.** A notebook's `spark.sql("OPTIMIZE t VORDER")` stops with the forms this PC takes, and nothing changes. A plain `OPTIMIZE` compacts the table on this PC without V-Order.
- **Three ways to V-Order a table, each run by Fabric:**
  - The [Fabric step](notebook-fabric-step.md) runs a notebook's last cell on Fabric Spark, where `OPTIMIZE ... VORDER` goes. Its check reads Fabric's V-Order mark from the Parquet footers of the newest 200 files. That check came from a live test on a test workspace.
  - A publish or job with `v_order = true` queues Fabric's table maintenance job after the write, once the capacity check passes. It hasn't been run against a live tenant yet ([Publish and jobs](agent.md)).
  - **Optimize** in X-ray and Data mesh **Table health** run Fabric's table maintenance job with V-Order ([metadata guide](metadata-guide.md)).

## Databricks

### At a glance

| Area | On this PC | On Databricks |
| --- | --- | --- |
| Databricks SQL and Spark SQL | Translated by sqlglot and run on DuckDB | A SQL warehouse or Databricks Runtime, with Photon where it's on |
| PySpark and `dbutils` | DuckDB's PySpark-compatible API. `dbutils` is answered on this PC | Databricks Runtime |
| Unity Catalog | None. A local session catalog named `main`, and managed volumes as folders on this PC | Unity Catalog |
| Lakeflow pipelines | Source files are read, and nothing runs | A Lakeflow pipeline |

### Spark SQL and Photon

- **ANSI mode.** A Databricks SQL cell on the DuckDB engine runs with ANSI mode on, as a SQL warehouse and Databricks Runtime 17.0 and later do. Spark SQL in a notebook on this PC runs with it off. A notebook meant for Runtime 17.0 or later still gets NULL here where Databricks stops, and the first use of `dbutils` in a session prints a note saying so ([ANSI mode on this PC](sql-compatibility.md#ansi-mode-on-this-pc)).
- **Function status.** Of 589 Databricks SQL built-ins, 490 give Databricks' value for their example, 1 gives another value and 98 are refused by name. None fails with DuckDB's own error. The page is generated, and CI runs every check again ([Databricks SQL functions on this PC](databricks-functions.md)). No Databricks workspace was used: each check compares with the value Spark's or Databricks' reference documents.
- **Functions that name the session.** `current_user()`, `user()`, `session_user()` and `version()` are refused, because DuckDB would name itself.
- **Errors.** When more than one row would stop a query, it stops here too. The error named can differ, because DuckDB checks a batch of rows at a time.
- **Tables.** A table a Databricks SQL cell makes on this PC is a DuckDB table, not a Delta table. Commands that only a Delta table can run are refused by name, for example `OPTIMIZE`, `VACUUM`, `CACHE TABLE`, `TBLPROPERTIES`, `LOCATION`, `INSERT OVERWRITE`, `REPLACE WHERE`, `MERGE WITH SCHEMA EVOLUTION` and session variables. `PARTITIONED BY` and `CLUSTER BY` are left out, since they don't change what a query reads. Identity columns here never skip numbers, where Databricks' may ([Databricks SQL table statements on this PC](engines.md#databricks-sql-table-statements-on-this-pc)).
- **No Photon here.** This PC has no Photon, no SQL warehouse and no Databricks Runtime. **Plan** shows DuckDB's plan. A time measured here says nothing about Photon or a warehouse. A pass in the Databricks Academy says it ran on this PC, not on Databricks Runtime or Photon ([verification](academy/databricks/verification.md)).
- **Running on Databricks.** The Databricks SQL warehouse engine and Databricks Connect run cells on your workspace (Preview). They're tested against fakes of Databricks' APIs, and no live run is recorded yet ([Platform experience parity](parity.md)).

More: [Databricks SQL functions](databricks-functions.md), [Databricks notebook helpers](databricks-notebook-helpers.md), [Engines](engines.md#databricks-sql-warehouse-preview).

### Unity Catalog

- **There is no Unity Catalog on this PC.** In a notebook, tables are the attached lakehouse's. `catalog.schema.table`, `USE CATALOG`, `USE SCHEMA` and backticked names read or write the table they name there, or are refused by name. None resolves to another table ([Platform experience parity](parity.md)).
- **Databricks SQL on the DuckDB engine.** The local session is the catalog `main` (`workspace`, `hive_metastore` and `spark_catalog` name it too), with the schema `default`. A name in any other catalog is refused by name.
- **Volumes.** Managed volumes are folders in the app's data folder on this PC. Nothing in them is uploaded to Databricks ([Unity Catalog volumes on this PC](engines.md#unity-catalog-volumes-on-this-pc-preview)).
- **Not listed.** Unity Catalog, AI, geospatial, file, stream and secret functions aren't on the functions page, because they need Databricks' own services.

### Lakeflow pipelines

- **Nothing runs on this PC.** An imported notebook keeps `import dlt`, `@dlt.` decorators, `CREATE STREAMING TABLE`, `CREATE OR REFRESH`, `APPLY CHANGES INTO` and `EXPECT` constraints, but only a Databricks pipeline runs them ([Notebook import and export](notebook-import-export.md)).
- **Source files are read.** A bundle check finds the datasets and flows a pipeline's source files define, and what they read. It parses Python and scans SQL, and runs or sends nothing (`engines/databricks_pipeline_sources.py`).
- **On Databricks.** Monitor reads job runs and pipeline updates with GET requests only. The engine can start a pipeline update behind a confirm, but no screen offers that yet. Both are tested against fakes ([Databricks jobs and Lakeflow in Monitor](engines.md#databricks-jobs-and-lakeflow-in-monitor-preview)).

## Snowflake

### At a glance

| Area | On this PC | In Snowflake |
| --- | --- | --- |
| Snowflake SQL | Translated by sqlglot and run on DuckDB, with a label on each statement | A Snowflake warehouse |
| Snowpark | Snowflake's own local testing framework (Snowpark Python 1.58), in a separate process with no network | Snowpark on Snowflake |
| Time travel and clones | Refused by name | `AT`, `BEFORE`, `UNDROP` and zero-copy `CLONE` |

### SQL dialect

- **DuckDB is not Snowflake.** Nothing here has been compared with a Snowflake account. Every statement gets a label: **Translated** (no known difference applies), **Runs, with a difference** (the note says what differs) or **Runs only in Snowflake**. If any statement in a cell runs only in Snowflake, nothing in the cell runs ([Snowflake SQL on this PC](engines.md#snowflake-sql-on-this-pc-preview)).
- **Function status.** Of 509 Snowflake functions, operators and statements, 415 give the value Snowflake documents, 5 run with a known difference, 88 are refused by name and 1 runs with no value check. None fails with DuckDB's own error. The page is generated, and CI runs every check again ([Snowflake functions on this PC](snowflake-functions.md)).
- **Known differences.** Of 737 value checks on commonly used functions, 720 answer as Snowflake documents. The others include `APPROX_PERCENTILE` and `DATASKETCHES_HLL` estimates, the last digits of `SKEW` and `STDDEV_POP`, and the offset a `TIMESTAMP_TZ` value keeps.
- **Runs only in Snowflake.** Streams, tasks, dynamic tables, Snowflake Scripting and stages. `CREATE TASK`, `CREATE STREAM`, `CREATE DYNAMIC TABLE`, `CREATE STAGE`, `CREATE FILE FORMAT` and `COPY INTO` are checked against Snowflake's documented syntax, but nothing runs, loads or refreshes here ([Engines](engines.md#snowflake-tasks-streams-and-dynamic-tables-preview)).
- **Plan** shows DuckDB's plan for the translated SQL, not Snowflake's.

### Snowpark

- **Snowflake's local testing framework, not Snowflake.** Python cells that use Snowpark run in `snowflake-snowpark-python[localtest]` 1.58. It's installed from a hash-pinned lock file into its own folder and runs as a separate process. The process refuses every network connection, and Snowpark's telemetry is off. Tables live in the session's memory, and no result has been compared with Snowflake ([Snowpark on this PC](engines.md#snowpark-on-this-pc-preview)).
- **Refused.** `session.sql` is refused, because the local testing framework can't run SQL. Any call that the framework doesn't implement comes back as **Refused**, and nothing is sent to Snowflake.
- **Before you run it.** The [Snowpark API compatibility check](engines.md#snowpark-api-compatibility-check-preview) reads a cell's calls against Snowpark 1.58's signatures. It flags Cortex, external access, stages and pandas on Snowflake.

### Time travel and clones

- **Refused by name.** `AT` and `BEFORE` read an earlier version that Snowflake keeps, `UNDROP` uses Snowflake's Time Travel, and a zero-copy `CLONE` exists only in Snowflake. Each stops with a message, and nothing in the cell runs ([Snowflake functions on this PC](snowflake-functions.md)).
- **Delta time travel is different.** `VERSION AS OF` and `TIMESTAMP AS OF` on a Delta table do run on this PC ([Local data: Delta tables](local-data.md#delta-tables)). That's Delta's own history, not Snowflake's.

## What has been checked live

These are the only comparisons on this page that were made against a platform itself. All of them are Fabric. No Databricks or Snowflake result on this page has been compared live yet.

- **Ten Spark SQL queries, run twice**, on this PC and in a Fabric Spark session. On 2026-10-29, 8 of 10 matched: `date_trunc` on a timestamp was a local bug, since fixed. On 2026-11-03, 9 of 10 matched. Decimal division still differed: Fabric Spark gave 0.333333 and DuckDB gave 0.333333333. That run used the translated SQL on DuckDB directly. The local `spark.sql` now gives Spark's decimal type, which hasn't been run live ([Live runs](platforms.md#live-runs)).
- **31 local T-SQL cases against a test warehouse** (smoke run of 2026-11-17, flow 17). 25 gave the documented answer or the documented difference, and 2 matched the warehouse. 2 differed, and local now gives the warehouse's answer for both. The other 2 were problems in how the check asked, not in the answers ([results](product/smoke-test/results-2026-11-17.md)).
- **The Fabric step's V-Order check** reads Parquet footers because a live test showed that Fabric's Delta log alone can't tell.
- **Direct Lake reads the zstd-compressed tables this PC writes.**

Everything else on this page has been checked on this PC only. To compare a whole notebook's results on this PC and in Fabric, use [Side by side](side-by-side.md).
