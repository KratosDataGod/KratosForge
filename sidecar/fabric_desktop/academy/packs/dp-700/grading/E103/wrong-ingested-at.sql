-- Half-open and deduplicated, but by arrival time: the late events land in the next window.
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
JOIN once e ON e.ingested_at >= w.window_start AND e.ingested_at < w.window_end
GROUP BY w.window_start, e.door_id;

SELECT * FROM gold_door_windows ORDER BY window_start, door_id;
