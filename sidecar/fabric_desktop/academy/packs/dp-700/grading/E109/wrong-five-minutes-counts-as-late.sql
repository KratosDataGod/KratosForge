WITH lagged AS (
    SELECT date_trunc('hour', ingested_at) AS hour_start,
           date_diff('second', event_time, ingested_at) AS lag_seconds
    FROM monitor.ingest_events
)
SELECT hour_start,
       COUNT(*) AS events,
       COUNT(*) FILTER (WHERE lag_seconds >= 300) AS late_events,
       MAX(lag_seconds) AS max_lag_seconds
FROM lagged
GROUP BY hour_start
ORDER BY hour_start;
