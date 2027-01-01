-- Door sensor events from a cold store. event_time is when the door opened; ingested_at is when the event reached
-- the lakehouse. The gateway redelivers an event when it doesn't get an acknowledgement, with the same event_id.
CREATE TABLE door_events AS
SELECT * FROM (VALUES
    (1, 'D1', TIMESTAMP '2026-06-01 10:01:10', TIMESTAMP '2026-06-01 10:01:12', 30),
    (2, 'D1', TIMESTAMP '2026-06-01 10:03:00', TIMESTAMP '2026-06-01 10:03:02', 45),
    (3, 'D2', TIMESTAMP '2026-06-01 10:05:00', TIMESTAMP '2026-06-01 10:05:00', 20),
    (4, 'D1', TIMESTAMP '2026-06-01 10:04:50', TIMESTAMP '2026-06-01 10:06:30', 90),
    (5, 'D2', TIMESTAMP '2026-06-01 10:07:30', TIMESTAMP '2026-06-01 10:07:31', 15),
    (5, 'D2', TIMESTAMP '2026-06-01 10:07:30', TIMESTAMP '2026-06-01 10:07:40', 15),
    (6, 'D1', TIMESTAMP '2026-06-01 10:11:00', TIMESTAMP '2026-06-01 10:11:02', 10),
    (7, 'D2', TIMESTAMP '2026-06-01 10:09:59', TIMESTAMP '2026-06-01 10:10:05', 60)
) AS t(event_id, door_id, event_time, ingested_at, open_seconds);
