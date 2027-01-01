-- E109: one row per hour the data landed: hour_start, events, late_events (more than 5 minutes late)
-- and max_lag_seconds, ordered by hour_start. The log is monitor.ingest_events.
SELECT * FROM monitor.ingest_events;
