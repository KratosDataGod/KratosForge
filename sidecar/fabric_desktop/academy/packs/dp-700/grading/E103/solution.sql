-- Each event once, in the window of when it happened: start <= event_time < end.
CREATE OR REPLACE TABLE gold_door_windows AS
WITH once AS (
    SELECT * FROM door_events
    QUALIFY row_number() OVER (PARTITION BY event_id ORDER BY ingested_at) = 1
)
SELECT time_bucket(INTERVAL 5 MINUTE, event_time) AS window_start, door_id,
       COUNT(*) AS opens, MAX(open_seconds) AS longest_open
FROM once
GROUP BY ALL;

SELECT * FROM gold_door_windows ORDER BY window_start, door_id;
