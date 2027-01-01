-- Event time and half-open, but the redelivered event 5 is counted twice.
CREATE OR REPLACE TABLE gold_door_windows AS
WITH w AS (
    SELECT ws AS window_start, ws + INTERVAL 5 MINUTE AS window_end
    FROM generate_series(TIMESTAMP '2026-06-01 10:00:00', TIMESTAMP '2026-06-01 10:10:00', INTERVAL 5 MINUTE) AS t(ws)
),
once AS (
    SELECT * FROM door_events
    QUALIFY row_number() OVER (PARTITION BY event_id ORDER BY ingested_at) = 1
)
SELECT w.window_start, e.door_id, COUNT(*) AS opens, MAX(e.open_seconds) AS longest_open
FROM w
JOIN door_events e ON e.event_time >= w.window_start AND e.event_time < w.window_end
GROUP BY w.window_start, e.door_id;

SELECT * FROM gold_door_windows ORDER BY window_start, door_id;
