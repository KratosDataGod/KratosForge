# COPY INTO three batches; a rerun loads nothing twice

Order files land in s3://kf-landing/orders/ in batches, and a nightly job loads them into main.bronze.orders with COPY INTO. A colleague's draft sets force to true "to make sure everything loads", and last week someone reran the job by hand after a timeout. Finish the statement so each file loads once, then predict what four runs load.

## What you'll do

Use the COPY INTO command to incrementally load files from cloud object storage into Unity Catalog-governed tables. You finish a COPY INTO statement for a landing folder and predict, run by run, which files it loads, including a rerun.

## Notes

- COPY INTO loads files from a location into an existing Delta table. It's a retryable and idempotent operation: files in the source location that were already loaded are skipped.
- FILEFORMAT is one of CSV, JSON, AVRO, ORC, PARQUET, TEXT or BINARYFILE.
- FORMAT_OPTIONS are passed to the Apache Spark reader for the format, such as ('header' = 'true') for CSV.
- PATTERN is a glob that picks files in the source directory. FILES lists file names, up to 1000. You can't use both.
- COPY_OPTIONS ('force' = 'true') disables idempotency: files load whether or not they were loaded before.
- Example: COPY INTO main.bronze.orders FROM 's3://kf-landing/orders/' FILEFORMAT = CSV PATTERN = '*.csv' FORMAT_OPTIONS ('header' = 'true')

## What this run proves

- Your COPY INTO statement reads the CSV files with their header, picks only the order files with PATTERN and keeps idempotency on, and your run-by-run prediction loads each file exactly once, as the COPY INTO reference describes, checked against a model on this PC.

## What it doesn't prove

- That the statement runs: no Databricks SQL warehouse or cluster is used, and no files are read.
- Access to the storage location: credentials, external locations and Unity Catalog grants.
- Schema evolution and other format options; E09 covers those.
