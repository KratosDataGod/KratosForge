-- E112: which events should start the sales load? Return event_id and path, ordered by event_time.
SELECT * FROM events.file_events ORDER BY event_time;
