# Monitor a transformation: reconcile bronze and silver row counts batch by batch

The silver notebook has reported Succeeded every night, yet finance found sales missing from one week. Each run logs its row counts per layer and the duplicates it dropped; you need the batches that don't add up.

## What you'll do

Check that a bronze-to-silver transformation kept every row it should: compare each batch's row counts across the two layers, allow for the duplicates the notebook says it removed, and list the batches where rows went unexplained.

## Background

A transformation can succeed and still lose rows: a filter that's too strict, a join that drops unmatched keys, a write that never happened. Reconciling counts between layers catches that. Every bronze row should either reach silver or be accounted for, here by the duplicates the notebook logs.

A missing log row is information too. A batch with no silver count wrote nothing, so treat it as 0 rows, and a batch with no dedupe row removed no duplicates, so treat that as 0. An inner join would quietly drop exactly the batches you're looking for. Silver holding more rows than expected is just as wrong as fewer.

## Steps

1. Take each batch's bronze row count and, where it exists, its silver row count and duplicates removed; treat a missing one as 0.
2. Work out unexplained_rows = bronze_rows - duplicates_removed - silver_rows.
3. Return batch_id, bronze_rows, duplicates_removed, silver_rows and unexplained_rows for every batch where it isn't 0, ordered by batch_id.

## What this run proves

- Your query ran on DuckDB on this PC and returned the same batches and numbers as the reference.

## What it doesn't prove

- Reading these numbers from a live Fabric workspace; the run history here is sample rows shaped like an export.
- Where the counts come from in Fabric: a notebook writing its own log table, or the Monitor hub's run details.

## Microsoft Learn

- [Use the Monitor hub](https://learn.microsoft.com/fabric/admin/monitoring-hub)
- [Implement medallion lakehouse architecture in Fabric](https://learn.microsoft.com/fabric/onelake/onelake-medallion-lakehouse-architecture)
