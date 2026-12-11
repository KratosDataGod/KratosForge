# Half-open date ranges that never double-count

A monthly events report counts the first instant of February in both January and February, and loses an event logged half a second before midnight on 31 January.

## What you'll do

Count events per month with half-open ranges on the bare timestamp column (>= start and < next start), so events at midnight and in the last fraction of a second land in exactly one month.

## Background

A half-open range, `ts >= start AND ts < next_start`, covers every instant of a period exactly once, whatever the precision of the timestamp. `BETWEEN start AND next_start` includes the next period's first instant, and ending at '23:59:59' misses anything later in that last second.

Compare the bare column with the bounds. Wrapping the column in a function, such as date_trunc(event_ts), gives the same counts here but stops the engine from skipping data by the column's minimum and maximum.

## Steps

1. Join events to month_ranges with event_ts >= month_start AND event_ts < next_month_start.
2. Count events per month, keeping months with none.
3. Don't wrap event_ts in a function.

## What this run proves

- Your SQL ran on this PC with DuckDB; every event is counted in exactly one month, using a filter on the bare column.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- How much data the engine skips, which depends on how the table's files are laid out.

## Microsoft Learn

- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Statistics in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/statistics)
