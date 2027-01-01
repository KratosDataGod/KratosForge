-- SELECT DISTINCT * can't remove the redelivery: its ingested_at is different.
CREATE OR REPLACE TABLE gold_door_windows AS
SELECT time_bucket(INTERVAL 5 MINUTE, event_time) AS window_start, door_id,
       COUNT(*) AS opens, MAX(open_seconds) AS longest_open
FROM (SELECT DISTINCT * FROM door_events) AS d
GROUP BY ALL;

SELECT * FROM gold_door_windows ORDER BY window_start, door_id;
