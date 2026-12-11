# Data quality suite reconciled with the source

Silver sales passed last night's only check: the row count matched the source. But finance's total is $25 short. The source system sends a control file with its row count and total, and the full extract.

## What you'll do

Write a data quality suite that reconciles a loaded table with its source: row count and amount against the source's control totals, duplicate keys, missing keys and empty customers, and an overall pass that fails when any check fails.

## Background

Reconciliation compares a loaded table with what the source says it sent. Row count alone is weak: a duplicate and a missing row cancel out. Compare totals of a measure too, find keys that are missing or repeated, and check required columns.

A suite passes only when every check passes; report each result so the person on call can see which one failed.

## Steps

1. Compare silver's row count and amount total with control.json.
2. List duplicate sale_ids, sale_ids in the source but not in silver, and sale_ids with an empty customer.
3. Set passed to true only if every check is clean, and write out/dq_report.json.

## What this run proves

- Your script ran on this PC and reconciled silver with the source: each check's result is right and the suite fails.

## What it doesn't prove

- Scheduling the suite or alerting on a failure, which a pipeline or Data Activator would do.
- Checks that need the live source system; this exercise uses its control file and extract.

## Microsoft Learn

- [Using the data profiling tools](https://learn.microsoft.com/power-query/data-profiling-tools)
