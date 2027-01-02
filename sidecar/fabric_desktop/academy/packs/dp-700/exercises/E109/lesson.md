# Monitor ingestion lag: which hours of streaming data arrived late

The freezer dashboard promises data no more than five minutes old. Operations says it lagged this morning, and the eventhouse's ingestion log is all you have to show when and how badly.

## What you'll do

Measure how far behind a streaming ingestion runs, hour by hour: count the events that landed in each hour, how many arrived more than five minutes after they happened, and the worst lag.

## Background

Every streamed event carries two times: when it happened (event_time) and when it landed in the store (ingested_at). Ingestion lag is the gap between them. Monitoring asks "what arrived in this hour, and how late was it?", so group by the time it landed, not the time it happened. A late event belongs to the hour it showed up in.

An average hides the problem a dashboard promise is about. The worst lag and the count of events over the limit show it. "More than five minutes" means a lag of exactly 300 seconds is still on time.

## Steps

1. Work out each event's lag in whole seconds from event_time to ingested_at.
2. Group by the hour the event was ingested (hour_start).
3. Return hour_start, events, late_events (lag over 300 seconds) and max_lag_seconds, ordered by hour_start.

## What this run proves

- Your query ran on DuckDB on this PC and returned the same hours, counts and worst lags as the reference.

## What it doesn't prove

- Reading these numbers from a live Fabric workspace. The run history here is sample rows shaped like an export.
- KQL: in an eventhouse you'd write this with summarize and bin(). The lesson's SQL shows the same idea.

## Microsoft Learn

- [Use the Monitor hub](https://learn.microsoft.com/fabric/admin/monitoring-hub)
- [Monitor Real-Time Intelligence](https://learn.microsoft.com/fabric/real-time-intelligence/monitor-real-time-intelligence)
