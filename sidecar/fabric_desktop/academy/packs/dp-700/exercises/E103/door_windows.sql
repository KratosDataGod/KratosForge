-- Five-minute tumbling windows per door: how often it opened and the longest opening, for the cold-store alert.
CREATE OR REPLACE TABLE gold_door_windows AS
WITH w AS (
    SELECT ws AS window_start, ws + INTERVAL 5 MINUTE AS window_end
    FROM generate_series(TIMESTAMP '2026-06-01 10:00:00', TIMESTAMP '2026-06-01 10:10:00', INTERVAL 5 MINUTE) AS t(ws)
)
SELECT w.window_start, e.door_id, COUNT(*) AS opens, MAX(e.open_seconds) AS longest_open
FROM w
JOIN door_events e ON e.ingested_at BETWEEN w.window_start AND w.window_end
GROUP BY w.window_start, e.door_id;

SELECT * FROM gold_door_windows ORDER BY window_start, door_id;
