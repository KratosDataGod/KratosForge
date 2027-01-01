# Auto Loader with a schema location and arriving files

A draft bronze stream for order events reads JSON with the plain file source, borrows the customers stream's checkpoint and runs on a one-minute trigger all day. Turn it into an Auto Loader stream that infers and tracks the schema, keeps its own state and runs as a nightly job, then predict what three runs process.

## What you'll do

Use Auto Loader with schema enforcement and schema evolution in batch mode to land data into Unity Catalog-governed tables. You turn a plain file stream into an Auto Loader stream with a schema location, its own checkpoint and an availableNow trigger, and predict what three runs process.

## Notes

- Auto Loader is a Structured Streaming source called cloudFiles: spark.readStream.format("cloudFiles").option("cloudFiles.format", "json").
- Setting cloudFiles.schemaLocation to a directory enables schema inference and evolution. Auto Loader keeps the schema there and tracks changes over time.
- For JSON, CSV and XML, Auto Loader infers every column as a string. Set cloudFiles.inferColumnTypes to true to infer types.
- When Auto Loader infers the schema, it adds a rescued data column, _rescued_data.
- Auto Loader stores discovered files in a key-value store in the checkpoint location, so data is processed exactly once. Give each stream its own checkpointLocation.
- trigger(availableNow=True) processes what is available when the run starts, as an incremental batch. For workloads that don't need low latency, the docs suggest a scheduled job with AvailableNow to keep compute cost down.

## What this run proves

- Your stream reads with the cloudFiles source and cloudFiles.format json, keeps its schema in its own schemaLocation and its progress in its own checkpointLocation, infers column types, runs with trigger availableNow, and your prediction processes each file once and includes the rescued data column, as the Auto Loader docs describe, checked against a model on this PC.

## What it doesn't prove

- That the stream runs: no Databricks cluster is used, Auto Loader doesn't run on this PC, and no files are read.
- File discovery: directory listing or file notification mode, and their cost.
- The schema Auto Loader would infer from real files, or what it samples.
