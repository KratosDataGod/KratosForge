# Detect data changes and the real-time partition

Marlow Utilities' billing model already refreshes incrementally, but corrected old bills don't show up and managers want today's readings within minutes. The BI lead is weighing Detect data changes and the real-time partition and wants the team sure of how each behaves before switching them on.

## What you'll do

Choose the column and predict the effect of Detect data changes, and know where the real-time DirectQuery partition sits, when it's read, what it needs and where Direct Lake stops.

## How it runs here

This is a knowledge check. Your answers are scored against the key on this PC; nothing connects to a service.

## Notes

- **Detect data changes** uses a date/time column in the source, typically an audit column such as ModifiedAt. It shouldn't be the column the RangeStart and RangeEnd filter uses. The service checks its maximum value per period and refreshes only the periods where it changed.
- **Soft deletes and corrections** are caught when they update the audit column.
- **Get the latest data in real time with DirectQuery** adds a DirectQuery partition for rows after the refresh period. It's queried with every model query, the source must support date filtering, and it needs Premium, Premium Per User or Power BI Embedded.
- **Only refresh complete days** imports whole days only; it's turned on with the real-time option, so today's incomplete day comes from the DirectQuery partition.
- **Direct Lake** models have no model table partitions or hybrid tables; partition the Delta table instead.

## Common mistakes

- Choosing the partitioning date column for Detect data changes.
- Expecting the real-time partition in a Pro workspace.
- Looking for a refresh policy on a Direct Lake table.

## What this run proves

- KNOWLEDGE ONLY: you can choose the column for Detect data changes, predict what a refresh reloads, and place the real-time partition, its licence needs and Only refresh complete days, with the reason and source page shown afterwards.

## What it doesn't prove

- That you can configure or refresh a policy: nothing connects to a service or runs here.
- Writing the refresh policy itself, which another exercise covers.

## Sources

- [Incremental refresh and real-time data for semantic models](https://learn.microsoft.com/power-bi/connect-data/incremental-refresh-overview)
- [Configure incremental refresh](https://learn.microsoft.com/power-bi/connect-data/incremental-refresh-configure)
- [Direct Lake overview](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview)
