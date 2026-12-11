# Incremental MERGE with change data feed

The lakehouse keeps a copy of the CRM's customer table. Reloading it all every night is slow, so the team wants an incremental load: read the CRM table's change data feed from the version after the last run, apply the changes and save the new version.

## What you'll do

Read only what changed in a source Delta table since the last run with its change data feed, keep each key's latest change, and apply inserts, updates and deletes to a lakehouse table in one MERGE, remembering where the run stopped.

## Background

Change data feed (CDF) records, for every commit, the rows that were inserted, deleted, and updated (as an update_preimage and an update_postimage). Turn it on with the table property `delta.enableChangeDataFeed`; read it from a version onward with `load_cdf(starting_version=...)` in delta-rs, or `readChangeFeed` in Spark.

An incremental load remembers the last version it applied (a watermark) and reads from the next one. A key can change more than once in that range, so keep only its latest change before you MERGE, or the MERGE meets two source rows for one target row.

One MERGE can delete, update and insert at once: delete when the latest change is a delete, update when the key exists, insert when it doesn't.

## On your own

The given code builds the CRM table, last night's copy and state.json, then makes today's changes. Bring tables/dim_customer up to date with one MERGE using the change data feed from the version after state.json's last_version, save the new last_version, and write out/summary.json with from_version, to_version, inserted, updated and deleted (counted against the copy as it was before the run). Keep the snapshot line at the end.

## What this run proves

- Your script ran on this PC and brought the copy up to date with one MERGE from the change data feed, with the right summary and watermark.

## What it doesn't prove

- Spark's readChangeFeed in a Fabric notebook, or a Fabric lakehouse; delta-rs reads the same change data feed on this PC.
- Running it on a schedule, or what happens when two runs overlap.

## Microsoft Learn

- [Delta Lake table format in Fabric](https://learn.microsoft.com/fabric/fundamentals/delta-lake-interoperability)
- [Lakehouse and Delta tables](https://learn.microsoft.com/fabric/data-engineering/lakehouse-and-delta-tables)
- [Change data feed in Delta Lake](https://learn.microsoft.com/azure/databricks/delta/delta-change-data-feed)
- [Merge into a Delta table](https://learn.microsoft.com/azure/databricks/delta/merge)
