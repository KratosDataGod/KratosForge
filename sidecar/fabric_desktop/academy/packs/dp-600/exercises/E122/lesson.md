# Predict the partitions a refresh policy creates

Northgate Water's meter-reads table gains 12,000 rows a day, and a full refresh now takes hours. The BI team has drafted an incremental refresh policy with a real-time partition. Before publishing, the lead wants the team to predict where a handful of rows will end up on 13 December 2026 at 04:00, how much each refresh reloads, and what would undo the partitions.

## What you'll do

Read an incremental refresh policy and predict what it does to each row: dropped, kept in an archive partition, refreshed each run or read live from the DirectQuery partition, and how its partitions change over time.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- **The filter.** Incremental refresh needs the reserved, case-sensitive Date/Time parameters RangeStart and RangeEnd, and a filter on the date column that uses them: >= RangeStart and < RangeEnd, so each row lands in exactly one partition.
- **Archive period** (*Archive data starting ... before refresh date*). With five years, the service keeps year partitions for whole years and splits the current year into quarter, month or day partitions. Rows outside the period are removed.
- **Refresh period** (*Incrementally refresh data starting ... before refresh date*). Only these days are reloaded each run: three days at 10,000 rows a day is about 30,000 rows.
- **Merging.** Historical partitions become less granular as they're merged together over time.
- **Real time.** *Get the latest data in real time with DirectQuery* adds a DirectQuery partition for rows after the refresh period, queried with every model query. It needs Premium, Premium Per User or Embedded, and turns on *Only refresh complete days*.
- **Republishing** from Desktop replaces the model, removing its partitions and data. Use metadata-only deployment with XMLA tools for later changes on a capacity.

## Common mistakes

- Using >= and <= in the filter: a boundary row lands in two partitions.
- Expecting the archive period to keep rows forever: older rows are removed.
- Assuming a refresh reloads the whole table.
- Republishing a changed model from Desktop over one with years of loaded partitions.

## What this run proves

- Your predictions match the incremental refresh documentation: the RangeStart and RangeEnd filter, year partitions for whole years with the current year split finer, rows outside the archive period removed, the refresh period reloaded each run, today's rows read live from the DirectQuery partition, and merging over time, checked against a model on this PC.

## What it doesn't prove

- That any partition was created or refreshed: nothing connects to a service.
- The exact quarter, month and day partitions of the current year, which the service decides and merges.
- Detect data changes, which E123 covers.

## Sources

- [Incremental refresh and real-time data for semantic models](https://learn.microsoft.com/power-bi/connect-data/incremental-refresh-overview)
- [Configure incremental refresh](https://learn.microsoft.com/power-bi/connect-data/incremental-refresh-configure)
