# An event trigger that fires once per real file: filter and de-duplicate OneLake file events

The sales load should start when a supplier drops a Parquet file into Files/landing/sales/. It started twice for one file, once for a Salesforce export, and once for an empty placeholder. You're writing the filter the trigger should apply, and checking it against yesterday's events.

## What you'll do

Decide which file events should start a load: only new files, in exactly one folder, of one file type, that have content, and only once for each file even when its event is delivered twice.

## Background

An event-based trigger runs a pipeline when something happens, such as a file arriving in OneLake, instead of on a schedule. Its filters decide which events count: the event type (created, not deleted), the folder, and the file name's ending.

Write the folder filter with its trailing slash: `Files/landing/sales` without one also matches `Files/landing/salesforce`. Event delivery is at least once, so the same event can arrive twice and the pipeline must not load a file twice. Some tools create an empty file first and write it a moment later, so drop zero-byte events before you de-duplicate, or the empty event can hide the real one.

## Steps

1. Keep FileCreated events under Files/landing/sales/ whose path ends in .parquet and whose size_bytes is more than 0.
2. Keep only the first of those events for each path (by event_time, then event_id).
3. Return event_id and path, ordered by event_time.

## What this run proves

- Your query ran on DuckDB on this PC and returned exactly the reference's events.

## What it doesn't prove

- Setting up the trigger in Fabric: the event types and filter fields there have their own names and options. The lesson maps this query to them.
- Event delivery itself. The events here are sample rows.

## Microsoft Learn

- [Pipeline event triggers in Data Factory](https://learn.microsoft.com/fabric/data-factory/pipeline-storage-event-triggers)
- [Explore OneLake events in Fabric Real-Time hub](https://learn.microsoft.com/fabric/real-time-hub/explore-fabric-onelake-events)
