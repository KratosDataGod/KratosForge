# Eventhouse OneLake availability: what lands and what it blocks

Northgale Water keeps pipe pressure readings and valve events in an eventhouse. The analytics team wants them in OneLake for a lakehouse; a first attempt turned availability on for one table only, history never appeared, and next week operations plan to rename a table that has availability on.

## What you'll do

Set the availability level and backfill, a rename plan and seven predictions about how the OneLake copy behaves.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- OneLake availability is turned on for a KQL database or a table. At the database level all new tables and their data are made available; Apply to existing tables adds the existing ones with a historic backfill. At the table level only that table is (Eventhouse OneLake availability).
- The data lands as Delta Lake, readable by other Fabric engines, through a OneLake shortcut from a lakehouse or warehouse, or by Power BI in Direct Lake mode. There's no extra storage cost.
- How quickly data reaches OneLake, and how the Delta table is compacted, changed in late 2026; check the current page rather than relying on older batching figures. This lab doesn't grade it.
- While it's on you can't rename tables, alter a column type, apply row-level security to tables, or delete, truncate or purge data; adding or deleting a column is fine. Turn it off, do the task, turn it on. Turning it off soft deletes the OneLake data; turned on again, all data returns, history included. The database's retention policy applies in OneLake too.

## Common mistakes

- Turning it on table by table and forgetting tables created later: database level covers new tables.
- Leaving out Apply to existing tables, so only new data lands and the history is missing.
- Renaming or purging with availability on: turn it off first, then back on.
- Expecting the OneLake copy to cost extra storage, or to keep data after retention removes it from the database.

## What this run proves

- Your availability level, backfill, change plan and predictions about retention and cost match the Eventhouse OneLake availability page, checked against a model on this PC.

## What it doesn't prove

- That any data reaches OneLake or how long it actually takes: nothing runs here.
- How quickly data reaches OneLake or how the Delta table is compacted: Microsoft changed that behaviour in late 2026, so this lab doesn't grade it.
- The Kusto commands that set the mirroring policy or partition the Delta tables.
- Semantic model OneLake integration, the other half of objective 2.1.5.

## Sources

- [Eventhouse OneLake availability](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/event-house-onelake-availability)
