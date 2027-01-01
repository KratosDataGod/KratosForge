WITH candidates AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY path ORDER BY event_time, event_id) AS n
    FROM events.file_events
    WHERE event_type = 'FileCreated' AND path LIKE 'Files/landing/sales/%' AND path LIKE '%.parquet' AND size_bytes > 0
)
SELECT event_id, path
FROM candidates
WHERE n = 1
ORDER BY event_time;
