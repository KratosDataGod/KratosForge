# COPY INTO options: format options, mergeSchema, force

A partner sends pipe-separated order files, and from March they carry a new column. The nightly COPY INTO loads amounts as text, loses the new column, and someone set force to true after a failed run. One file also has to be reloaded after the partner corrected it. Set the nightly statement's options and write the one-off reload.

## What you'll do

Use the COPY INTO command to incrementally load files from cloud object storage into Unity Catalog-governed tables. You set the reader options, schema options and copy options for a nightly load, and write a one-off reload of a single corrected file.

## Notes

- FORMAT_OPTIONS are passed to the Spark reader for the format: for CSV, such as header, delimiter and inferSchema.
- inferSchema decides whether to infer data types or to assume every column is a string.
- mergeSchema in FORMAT_OPTIONS: infer the schema across multiple source files and merge each file's schema.
- mergeSchema in COPY_OPTIONS: evolve the target Delta table's schema from the input.
- The docs' example creates a placeholder table with CREATE TABLE IF NOT EXISTS and no columns, then sets mergeSchema in both FORMAT_OPTIONS and COPY_OPTIONS. From Databricks Runtime 11.3 LTS, the table schema is optional for formats that support schema evolution.
- COPY_OPTIONS ('force' = 'true') disables idempotency: files load whether or not they were loaded before.
- FILES lists up to 1000 file names and can't be used with PATTERN.

## What this run proves

- Your nightly COPY INTO reads pipe-separated CSV with a header and inferred types, merges schemas across files and evolves the table's schema, and keeps idempotency on; your reload names the one corrected file with FILES and forces it, as the COPY INTO reference and examples describe, checked against a model on this PC.

## What it doesn't prove

- That the statements run: no Databricks SQL warehouse or cluster is used, and no files are read.
- The schema COPY INTO would infer from real files, or type conflicts between files.
- Access to the storage location: credentials, external locations and Unity Catalog grants.
