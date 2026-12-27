SELECT event_id, path
FROM events.file_events
WHERE event_type = 'FileCreated' AND path LIKE 'Files/landing/sales/%' AND path LIKE '%.parquet' AND size_bytes > 0
ORDER BY event_time;
