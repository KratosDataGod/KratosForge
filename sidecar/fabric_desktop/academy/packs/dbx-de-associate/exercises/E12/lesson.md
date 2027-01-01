# Broken: an Auto Loader stream stops after a new column arrives

The bronze orders stream has failed every night since the vendor added coupon_code four days ago, and nothing has loaded since. The team wants new fields to arrive as new columns without anyone editing code. Find out why the stream stops, fix it and the job that runs it, and leave the stream's state and target alone.

## What you'll do

Use Auto Loader with schema enforcement and schema evolution in batch mode to land data into Unity Catalog-governed tables. You read the incident, find why the stream keeps failing, and fix the stream and its job so new columns arrive on their own, changing nothing that wasn't broken.

## Notes

- failOnNewColumns: the stream fails and doesn't restart unless you update the provided schema or remove the offending data file.
- addNewColumns: the stream fails with UnknownFieldException after Auto Loader adds the new columns; restarting resumes with the updated schema.
- addNewColumns is the default when you don't provide a schema; none is the default when you do.
- cloudFiles.schemaHints sets the types of the columns you name, such as "amount DECIMAL(18,2)"; hints are used only when you don't provide a schema.
- Databricks recommends running Auto Loader streams in a Lakeflow job so they restart automatically after a schema change.
- The checkpoint records the files the stream has discovered, so each file is processed exactly once. Starting a new checkpoint would process the folder again.
- A troubleshooting fix changes what was broken and nothing else.

## What this run proves

- Your fix lets Auto Loader infer the schema with addNewColumns and keeps the two types with schema hints, gives the job retries so the restart after a schema change happens on its own, keeps the stream's checkpoint, schema location, trigger and table as they were, and names the cause, as the Auto Loader schema docs describe, checked against a model on this PC.

## What it doesn't prove

- That the stream runs, fails or restarts: no Databricks cluster or job is used, Auto Loader doesn't run on this PC, and no files are read.
- Loading the four days of files that were missed; with the checkpoint kept, the next run picks them up.
- How the Delta table accepts the new column on the write side, and the job's real retry settings and alerts.
