# Runtime compatibility matrix

## Statuses

| Status | Means |
| --- | --- |
| **verified** | The block's own tests ran green on this runtime, and the run is recorded in `verification.json` with the engine version and date. Local claims are re-run by the test suite on every change. |
| **partial** | Runs, with a stated difference (for example a time zone setting). The note says what. |
| **unverified** | Expected to run, not yet run there. This is the default for every cloud runtime. |
| **unsupported** | Known not to work there, with the reason. |

`fabric-desktop blocks list` and `fabric-desktop blocks show <id>` print the current status per engine and
runtime; the notebook panel will show the same data (WR-852).

## Runtimes

| Runtime | Engine | What it is | How it gets verified |
| --- | --- | --- | --- |
| This PC: Polars | polars | The engine's Polars (2.0 pinned; tests also pass on 2.2) | CI, every change |
| This PC: DuckDB | duckdb | The engine's DuckDB (1.5.6 and 2.0, both in CI) | CI, every change |
| This PC: Apache Spark 4.1 | pyspark | Real PySpark with Java, when installed | Recorded run (`blocks verify --record`); re-run where PySpark is installed |
| Fabric Python notebook | polars, duckdb | Fabric's single-node Python experience | Live run on `kf_tenant_test` (WR-861) |
| Fabric Spark (Runtime 2.0) | pyspark | Spark 4.1, Delta 4.2, Python 3.13 | Live run on `kf_tenant_test` (WR-861) |
| Databricks (classic or serverless) | pyspark | Databricks Runtime | Live run on a Databricks workspace (WR-862) |
| KratosForge local `spark` | pyspark | DuckDB's PySpark-compatible API in KratosForge notebooks | Planned (WR-876) |

## Current matrix (engine slice, 2026-12-09)

| Block | Polars (PC) | DuckDB (PC) | Apache Spark 4.1 (PC) | Fabric Python | Fabric Spark | Databricks |
| --- | --- | --- | --- | --- | --- | --- |
| quality.required_fields | verified | verified | verified | unverified | unverified | unverified |
| quality.accepted_values | verified | verified | verified | unverified | unverified | unverified |
| quality.unique_key | verified | verified | verified | unverified | unverified | unverified |
| cleansing.deduplicate | verified | verified | verified | unverified | unverified | unverified |
| cleansing.standardize_text | verified | verified | verified | unverified | unverified | unverified |
| keys.hash_key | verified | verified | verified | unverified | unverified | unverified |
| incremental.watermark_filter | verified | verified | verified | unverified | partial | partial |
| operations.row_count_reconcile | verified | verified | verified | unverified | unverified | unverified |

The watermark filter is *partial* on cloud Spark because a timestamp watermark is compared in the Spark
session time zone; the block's note says to set `spark.sql.session.timeZone` to the zone the watermark
was saved in.

## Engine differences the blocks handle

| Difference | Where it bites | What the blocks do |
| --- | --- | --- |
| Which characters `trim` removes (Polars: all Unicode whitespace; Spark and DuckDB: spaces) | Keys, blanks, accepted values | One rule everywhere: space, tab, CR, LF, written explicitly per engine. |
| How a number, date or timestamp becomes text | Hash keys, accepted values | Hash keys accept text, whole numbers and dates only (same text on all three, tested); floats, decimals and timestamps are refused with a message. |
| Hash functions | Hash keys | SHA-256 of UTF-8 text on every engine (`hashlib`, `sha256()`, `sha2(..., 256)`), lowercase hex, proven equal by shared expected values including non-ASCII text and escaped separators. Engine-native `hash()` is never used. |
| Null ordering | Deduplicate | Rows with no order value never win, written as `NULLS LAST` / `desc_nulls_last` / `nulls_last=True`. |
| Ties in a window | Deduplicate | Detected and, by default, stop the run, because engines break ties differently. |
| Null keys in grouping | Unique key, deduplicate | All three group nulls together; tested. |
| Column names with dots, spaces, quotes | Every block | Quoted per engine: `"a""b"` (DuckDB), `` `a``b` `` (Spark), `pl.col("...")` (Polars). |
| Time zones | Watermarks | Naive timestamps compared as given; cloud Spark marked partial with the setting to use. |
| Relations versus frames (DuckDB) | Every DuckDB block | Outputs are DuckDB relations, read by name in later `duckdb.sql` calls; `fetchall()` instead of the removed `fetchone()`. |
| Engine API changes (Polars 2 `is_in`, DuckDB 2 relations) | Polars, DuckDB blocks | Forms that mean the same on both majors; CI runs both DuckDB lines. |

## Notebook formats and deployment

| Target | Formats it imports | How KratosForge gets there |
| --- | --- | --- |
| Fabric | `.ipynb`, and `notebook-content.py` (FabricGitSource) through Git or the Items API ([notebook definition](https://learn.microsoft.com/rest/api/fabric/articles/item-management/definitions/notebook-definition)) | `notebook_formats.to_fabric_py`, existing Fabric publish and Git paths |
| Databricks | `.ipynb`, source (`# Databricks notebook source`), `.dbc`, HTML ([import and export](https://docs.databricks.com/aws/en/notebooks/notebook-export-import)) | `notebook_formats.to_databricks_py` with export notes |
| Local | `.ipynb`, `.py` percent format | the notebook editor |

A portability assessment (WR-860) reads the provenance line of each block cell
(`# kratosforge:block id=... engine=...`) and the block's compatibility to show, before deployment, which
cells are verified on the target, which need a setting, and which must be rewritten (for example a
Polars block deployed to a Spark-only job).
